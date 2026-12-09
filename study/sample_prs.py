"""Stage A of the study: draw the agent PR sample.

Arms: Copilot, Devin, Cursor, Jules, Claude Code (Codex has no arm: DEVLOG
Dec 8 15:19). Copilot and Claude Code have two strata each, the agent's
GitHub App ("bot") and the agent's footer on other accounts ("footer"; for
Copilot, its marker comment on user-account PRs from mid-November); the
arm's sample is split between them in proportion to their estimated size.
Each arm draws from its own seeded generator, so a change to one arm leaves
the others' draws unchanged.

Per stratum (receipts.sample): random time slots without replacement, every
PR in a slot confirmed with agents.identify, mirror repositories dropped,
until the pool (capped at PER_OWNER per owner) holds POOL_FACTOR times the
stratum's share of N_PER_ARM (share from search totals, fetched first) or
MAX_SLOTS slots are used. Then, per arm: cap per owner across strata, split
N_PER_ARM by estimated confirmed totals, and a random draw per stratum.

Run from the repository root: python study/sample_prs.py [arm ...]
With arm names, only those arms are re-run. Each arm's pool, sample and log
go to data/study/arms/; once every arm has a saved run they are combined into
data/study/{pool,sample}.jsonl and data/study/sample_log.json. Because each
arm has its own generator, re-running one arm gives the draw a full run
would (search results themselves can change as PRs are edited or deleted).
"""

from __future__ import annotations

import json
import math
import random
import sys
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from receipts import agents
from receipts import sample as s
from receipts.github import Client

OUT = Path("data/study")
ARM_DIR = OUT / "arms"
SEED = 20261208
START = datetime(2026, 10, 9, tzinfo=UTC)
END = datetime(2026, 12, 8, tzinfo=UTC)  # exclusive: PRs created Oct 9 to Dec 7
JULES_END = datetime(2026, 11, 13, tzinfo=UTC)  # no Jules PRs after Nov 12
ARMS = (agents.COPILOT, agents.DEVIN, agents.CURSOR, agents.JULES, agents.CLAUDE_CODE)
N_PER_ARM = 300
POOL_FACTOR = 1.5
MAX_SLOTS = 300
SEARCH_GAP = 3.5  # seconds; the client also backs off on rate limits


def iso(t: datetime) -> str:
    return t.strftime("%Y-%m-%dT%H:%M:%SZ")


class Search:
    def __init__(self, api: Client) -> None:
        self.api = api
        self.calls = 0

    def __call__(self, query: str, lo: datetime, hi: datetime, per_page: int) -> Any:
        res = self.api.rest(
            "/search/issues",
            {
                "q": f"{query} is:pr created:{iso(lo)}..{iso(hi)}",
                "per_page": str(per_page),
                "sort": "created",
                "order": "desc",
            },
        )
        self.calls += 1
        time.sleep(SEARCH_GAP)
        return res


def stratum_of(query: str) -> str:
    return "bot" if query.startswith("author:") else "footer"


def confirmed_row(
    it: dict[str, Any], arm: str, stratum: str, lo: datetime
) -> tuple[dict[str, Any] | None, str]:
    """A search hit as a pool row, or (None, reason) when it is not this
    stratum's agent ("not_confirmed") or comes from a mirror ("mirror")."""
    login, body = it["user"]["login"], it.get("body") or ""
    repo = it["repository_url"].split("/repos/")[1]
    if agents.identify(login, body) != arm or (stratum == "footer" and login in agents.BOT_LOGINS):
        return None, "not_confirmed"
    if s.is_mirror(repo):
        return None, "mirror"
    row = {
        "arm": arm,
        "stratum": stratum,
        "url": it["html_url"],
        "repo": repo,
        "number": it["number"],
        "login": login,
        "author_type": it["user"]["type"],
        "created_at": it["created_at"],
        "slot": iso(lo),
        "body": body,
    }
    return row, ""


def collect(
    search: Search,
    arm: str,
    query: str,
    total: int,
    end: datetime,
    want: int,
    rng: random.Random,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    stratum = stratum_of(query)
    length = s.slot_length(START, end, total)
    pool: list[dict[str, Any]] = []
    log: dict[str, Any] = {
        "arm": arm,
        "stratum": stratum,
        "query": query,
        "hits_in_window": total,
        "want": want,
        "slot_minutes": length.total_seconds() / 60,
        "slots": 0,
        "full_slots": 0,  # more than 100 hits: only the newest 100 seen
        "hits_seen": 0,
        "not_confirmed": 0,
        "mirror": 0,
    }
    for lo, hi in s.slots(START, end, length, rng):
        res = search(query, lo, hi, 100)
        log["slots"] += 1
        log["full_slots"] += res["total_count"] > 100
        for it in res["items"]:
            log["hits_seen"] += 1
            row, why = confirmed_row(it, arm, stratum, lo)
            if row is None:
                log[why] += 1
                continue
            pool.append(row)
        capped = len(s.cap_per_owner(pool, s.PER_OWNER, random.Random(0)))
        if capped >= want or log["slots"] >= MAX_SLOTS:
            break
    seen = log["hits_seen"]
    log["confirmed_share"] = (seen - log["not_confirmed"]) / seen if seen else 0.0
    log["est_confirmed_total"] = round(total * log["confirmed_share"])
    log["pool"] = len(pool)
    print(json.dumps({k: v for k, v in log.items() if k != "query"}), flush=True)
    return pool, log


def arm_rng(arm: str) -> random.Random:
    """The arm's own generator (str seeds are hashed with SHA-512, so this is
    stable across runs and Python processes)."""
    return random.Random(f"{SEED}/{arm}")


def run_arm(search: Search, arm: str) -> dict[str, Any]:
    """Collect and draw one arm; returns its pool, sample, logs and searches."""
    rng = arm_rng(arm)
    calls = search.calls
    end = JULES_END if arm == agents.JULES else END
    queries = agents.SEARCH[arm]
    hits = {q: search(q, START, end - timedelta(seconds=1), 1)["total_count"] for q in queries}
    target = s.allocate(N_PER_ARM, {stratum_of(q): n for q, n in hits.items()})
    pools: dict[str, list[dict[str, Any]]] = {}
    sizes: dict[str, int] = {}
    logs: list[dict[str, Any]] = []
    for query in queries:
        want = math.ceil(POOL_FACTOR * target[stratum_of(query)])
        pool, log = collect(search, arm, query, hits[query], end, want, rng)
        pools[log["stratum"]] = pool
        sizes[log["stratum"]] = log["est_confirmed_total"]
        logs.append(log)
    capped = s.cap_per_owner([r for p in pools.values() for r in p], s.PER_OWNER, rng)
    shares = s.allocate(N_PER_ARM, sizes)
    sample: list[dict[str, Any]] = []
    for stratum, n in shares.items():
        got = s.draw([r for r in capped if r["stratum"] == stratum], n, rng)
        sample.extend(got)
        spread = {
            "owners": len({s.owner(r["repo"]) for r in got}),
            "repos": len({r["repo"] for r in got}),
            "slots": len({r["slot"] for r in got}),
            "days": len({r["created_at"][:10] for r in got}),
        }
        print(f"{arm}/{stratum}: allocated {n}, drew {len(got)}, {spread}", flush=True)
        logs.append({"arm": arm, "stratum": stratum, "allocated": n, "drawn": len(got), **spread})
    return {
        "pool": [r for p in pools.values() for r in p],
        "sample": sample,
        "strata": logs,
        "searches": search.calls - calls,
    }


def write_jsonl(path: Path, rows: list[dict[str, Any]]) -> None:
    with path.open("w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r) + "\n")


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    with path.open(encoding="utf-8") as f:
        return [json.loads(line) for line in f]


def save_arm(arm: str, got: dict[str, Any]) -> None:
    ARM_DIR.mkdir(parents=True, exist_ok=True)
    write_jsonl(ARM_DIR / f"{arm}.pool.jsonl", got["pool"])
    write_jsonl(ARM_DIR / f"{arm}.sample.jsonl", got["sample"])
    log = {"seed": SEED, "searches": got["searches"], "strata": got["strata"]}
    (ARM_DIR / f"{arm}.log.json").write_text(json.dumps(log, indent=1), encoding="utf-8")


def combine() -> None:
    """Rebuild the combined files from every arm's saved files."""
    missing = [arm for arm in ARMS if not (ARM_DIR / f"{arm}.log.json").exists()]
    if missing:
        print("not combined; no saved run for:", ", ".join(missing), flush=True)
        return
    pool: list[dict[str, Any]] = []
    sample: list[dict[str, Any]] = []
    strata: list[dict[str, Any]] = []
    searches = 0
    for arm in ARMS:
        pool += read_jsonl(ARM_DIR / f"{arm}.pool.jsonl")
        sample += read_jsonl(ARM_DIR / f"{arm}.sample.jsonl")
        log = json.loads((ARM_DIR / f"{arm}.log.json").read_text(encoding="utf-8"))
        strata += log["strata"]
        searches += log["searches"]
    write_jsonl(OUT / "pool.jsonl", pool)
    write_jsonl(OUT / "sample.jsonl", sample)
    (OUT / "sample_log.json").write_text(
        json.dumps({"seed": SEED, "searches": searches, "strata": strata}, indent=1),
        encoding="utf-8",
    )
    print("combined; searches:", searches, "sample:", len(sample), flush=True)


def main(argv: list[str]) -> None:
    arms = argv or list(ARMS)
    unknown = [a for a in arms if a not in ARMS]
    if unknown:
        sys.exit(f"unknown arm(s): {unknown}; arms are {ARMS}")
    search = Search(Client())
    for arm in arms:
        save_arm(arm, run_arm(search, arm))
    combine()


if __name__ == "__main__":
    main(sys.argv[1:])
