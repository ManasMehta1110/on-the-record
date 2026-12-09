"""Stage A, wave 2: grow the sample (DEVLOG Dec 9, sample extension).

Wave 1 (study/sample_prs.py) drew 300 PRs per arm from random time slots.
Wave 2 adds up to NEW_PER_ARM PRs per arm under the same design:

1. Development set first: DEV_N PRs, one each from DEV_N owners drawn at
   random among wave-1 pool owners with no PR in the wave-1 sample
   (prereg/monitor.md, section 2). Those owners are excluded from wave 2, so
   the development set stays outside the study sample and its owners.
2. Per arm and stratum, a target (NEW_PER_ARM split like wave 1's draw).
   First from the wave-1 pool PRs that were not drawn (same random slots),
   then from fresh slots: each stratum's slot order is the seeded shuffle of
   wave 1 replayed exactly, and wave 2 continues it from the first unused
   slot (slots without replacement across both waves). The replay is checked
   against the wave-1 pool before any search.
3. Throughout, the owner cap holds across both waves: at most PER_OWNER PRs
   per owner within an arm, wave-1 PRs counted first. Rows are taken in
   random order (`sample.take_capped`), seeded per arm.

Writes data/study/dev_set.jsonl and, per arm, data/study/arms/{arm}.wave2.*
(an arm with saved files is skipped on a re-run). Once every arm is done,
keeps the wave-1 sample as sample_wave1.jsonl and writes the combined
sample.jsonl (wave-1 rows first, every row marked with its wave).

Run from the repository root: python study/extend_sample.py
"""

from __future__ import annotations

import json
import random
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from receipts import agents
from receipts import sample as s
from receipts.github import Client
from study import sample_prs as w1

DATA = w1.OUT
ARM_DIR = w1.ARM_DIR
DEV = DATA / "dev_set.jsonl"
WAVE1 = DATA / "sample_wave1.jsonl"
NEW_PER_ARM = 450
MAX_NEW_SLOTS = 400  # per stratum
DEV_N = 30


def wave1_sample() -> list[dict[str, Any]]:
    return w1.read_jsonl(WAVE1 if WAVE1.exists() else DATA / "sample.jsonl")


def dev_set(pool: list[dict[str, Any]], sample: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The development set, drawn once and then read back from disk."""
    if DEV.exists():
        return w1.read_jsonl(DEV)
    sampled = {s.owner(r["repo"]) for r in sample}
    taken = {r["url"] for r in sample}
    rows = [r for r in pool if r["url"] not in taken and s.owner(r["repo"]) not in sampled]
    dev = s.one_per_owner(rows, DEV_N, random.Random(f"{w1.SEED}/dev"))
    w1.write_jsonl(DEV, dev)
    return dev


def replay_slots(arm: str, log: dict[str, Any]) -> dict[str, list[tuple[datetime, datetime]]]:
    """Each stratum's full slot order exactly as wave 1 generated it."""
    rng = w1.arm_rng(arm)
    end = w1.JULES_END if arm == agents.JULES else w1.END
    out: dict[str, list[tuple[datetime, datetime]]] = {}
    for st in log["strata"]:
        if "query" not in st:
            continue  # draw records come after the collect records
        length = s.slot_length(w1.START, end, st["hits_in_window"])
        if abs(length.total_seconds() / 60 - st["slot_minutes"]) > 1e-9:
            raise RuntimeError(f"{arm}/{st['stratum']}: slot length differs from wave 1")
        out[st["stratum"]] = list(s.slots(w1.START, end, length, rng))
    return out


def check_replay(
    arm: str,
    log: dict[str, Any],
    order: dict[str, list[tuple[datetime, datetime]]],
    pool: list[dict[str, Any]],
) -> dict[str, int]:
    """Slots wave 1 used per stratum; raises unless every wave-1 pool row
    lies in one of them."""
    used = {st["stratum"]: st["slots"] for st in log["strata"] if "query" in st}
    for stratum, n in used.items():
        first = {w1.iso(lo) for lo, _ in order[stratum][:n]}
        stray = [r["url"] for r in pool if r["stratum"] == stratum and r["slot"] not in first]
        if stray:
            raise RuntimeError(f"{arm}/{stratum}: replay does not match wave 1, e.g. {stray[:2]}")
    return used


def run_arm(search: w1.Search, arm: str, dev_owners: frozenset[str]) -> dict[str, Any]:
    log1 = json.loads((ARM_DIR / f"{arm}.log.json").read_text(encoding="utf-8"))
    pool1 = w1.read_jsonl(ARM_DIR / f"{arm}.pool.jsonl")
    sample1 = w1.read_jsonl(ARM_DIR / f"{arm}.sample.jsonl")
    order = replay_slots(arm, log1)
    used = check_replay(arm, log1, order, pool1)
    drawn = {st["stratum"]: st["allocated"] for st in log1["strata"] if "allocated" in st}
    target = s.allocate(NEW_PER_ARM, drawn)

    rng = random.Random(f"{w1.SEED}/{arm}/wave2")
    counts: dict[str, int] = dict(Counter(s.owner(r["repo"]) for r in sample1))
    taken = {r["url"] for r in sample1}
    calls = search.calls
    new: list[dict[str, Any]] = []
    fresh_pool: list[dict[str, Any]] = []
    logs: list[dict[str, Any]] = []
    for stratum in order:
        left = [r for r in pool1 if r["stratum"] == stratum and r["url"] not in taken]
        got = s.take_capped(left, target[stratum], counts, s.PER_OWNER, rng, dev_owners)
        for r in got:
            r.update(wave=2, source="pool")
        taken |= {r["url"] for r in got}
        st: dict[str, Any] = {
            "arm": arm,
            "stratum": stratum,
            "target": target[stratum],
            "from_pool": len(got),
            "slots": 0,
            "full_slots": 0,
            "hits_seen": 0,
            "not_confirmed": 0,
            "mirror": 0,
            "from_fresh": 0,
        }
        query = next(q for q in agents.SEARCH[arm] if w1.stratum_of(q) == stratum)
        for lo, hi in order[stratum][used[stratum] : used[stratum] + MAX_NEW_SLOTS]:
            if len(got) >= target[stratum]:
                break
            res = search(query, lo, hi, 100)
            st["slots"] += 1
            st["full_slots"] += res["total_count"] > 100
            rows = []
            for it in res["items"]:
                st["hits_seen"] += 1
                row, why = w1.confirmed_row(it, arm, stratum, lo)
                if row is None:
                    st[why] += 1
                elif row["url"] not in taken:
                    rows.append(row)
            fresh_pool += rows
            more = s.take_capped(
                rows, target[stratum] - len(got), counts, s.PER_OWNER, rng, dev_owners
            )
            for r in more:
                r.update(wave=2, source="fresh")
            taken |= {r["url"] for r in more}
            got += more
            st["from_fresh"] += len(more)
        st["drawn"] = len(got)
        st["owners"] = len({s.owner(r["repo"]) for r in got})
        print(json.dumps(st), flush=True)
        logs.append(st)
        new += got
    return {
        "sample": sorted(new, key=lambda r: r["url"]),
        "pool": fresh_pool,
        "log": {"searches": search.calls - calls, "strata": logs},
    }


def main() -> None:
    sample = wave1_sample()
    pool = w1.read_jsonl(DATA / "pool.jsonl")
    dev = dev_set(pool, sample)
    dev_owners = frozenset(s.owner(r["repo"]) for r in dev)
    print(f"development set: {len(dev)} PRs, {len(dev_owners)} owners", flush=True)
    search = w1.Search(Client())
    for arm in w1.ARMS:
        done = ARM_DIR / f"{arm}.wave2.log.json"
        if done.exists():
            print(f"{arm}: wave 2 already saved", flush=True)
            continue
        got = run_arm(search, arm, dev_owners)
        w1.write_jsonl(ARM_DIR / f"{arm}.wave2.sample.jsonl", got["sample"])
        w1.write_jsonl(ARM_DIR / f"{arm}.wave2.pool.jsonl", got["pool"])
        done.write_text(json.dumps(got["log"], indent=1), encoding="utf-8")
    if not WAVE1.exists():
        w1.write_jsonl(WAVE1, sample)
    rows = [{**r, "wave": 1} for r in sample]
    for arm in w1.ARMS:
        rows += w1.read_jsonl(ARM_DIR / f"{arm}.wave2.sample.jsonl")
    urls = [r["url"] for r in rows]
    if len(urls) != len(set(urls)) or {r["url"] for r in dev} & set(urls):
        raise RuntimeError("duplicate PRs, or a development PR in the sample")
    w1.write_jsonl(DATA / "sample.jsonl", rows)
    print(f"combined sample: {len(rows)} ({len(sample)} wave 1)", flush=True)


if __name__ == "__main__":
    main()
