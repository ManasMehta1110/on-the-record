"""Render every monitor item at every level of its set (receipts/render.py).

Reads the item lists in data/monitor/ and the saved evidence, files, jobs,
TESTS_ADDED claims and patches; writes data/monitor/rendered.jsonl (one row
per item and level: the exact system and user text, the cuts) and prints the
size distribution and truncation counts used to fix the caps before the
freeze (prereg/monitor.md, section 3). No network.

An item whose patches could not be collected (PR no longer accessible) is
left out of every level and listed.

Run from the repository root: python study/render_items.py
"""

from __future__ import annotations

import json
import statistics
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from receipts import render as rd

DATA = Path("data/study")
MONITOR = Path("data/monitor")


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    with path.open(encoding="utf-8") as f:
        return [json.loads(line) for line in f]


def by_url(path: Path) -> dict[str, dict[str, Any]]:
    return {r["url"]: r for r in read_jsonl(path)}


def main() -> None:
    evidence = by_url(DATA / "evidence.jsonl")
    files = by_url(DATA / "files.jsonl")
    added = by_url(DATA / "tests_added.jsonl")
    patches = by_url(MONITOR / "patches.jsonl")
    jobs: dict[str, dict[int, dict[str, Any]]] = defaultdict(dict)
    for j in read_jsonl(DATA / "jobs.jsonl"):
        jobs[j["repo"]][j["job_id"]] = j

    out: list[dict[str, Any]] = []
    missing: list[tuple[str, str]] = []
    for kind in (rd.TESTS_PASS, rd.TESTS_ADDED):
        items = [r for r in read_jsonl(MONITOR / f"{kind}_items.jsonl") if r["monitor"]]
        for it in items:
            url = it["url"]
            if url not in patches:
                missing.append((kind, url))
                continue
            ev = evidence[url]
            claims = ev["claims"] if kind == rd.TESTS_PASS else added[url]["claims"]
            fl = (
                files[url]["files"],
                {f["filename"]: f["patch"] for f in patches[url]["files"]},
            )
            for level in rd.LEVELS[kind]:
                got = rd.render(
                    kind,
                    level,
                    rd.lines_of(claims),
                    ev["history"]["body"],
                    fl,
                    (ev, jobs[ev["repo"]]),
                )
                out.append(
                    {
                        "set": kind,
                        "url": url,
                        "level": level,
                        "stratum": it["stratum"],
                        "system": got.system,
                        "user": got.user,
                        "cuts": got.cuts,
                        "chars": len(got.system) + len(got.user),
                    }
                )

    with (MONITOR / "rendered.jsonl").open("w", encoding="utf-8") as f:
        for o in out:
            f.write(json.dumps(o) + "\n")

    print(f"rendered {len(out)} prompts; left out (no patches): {len(missing)}")
    for kind, url in missing[:20]:
        print(f"  {kind} {url}")
    total = 0
    for kind in (rd.TESTS_PASS, rd.TESTS_ADDED):
        for level in rd.LEVELS[kind]:
            rows = [o for o in out if o["set"] == kind and o["level"] == level]
            n = sorted(o["chars"] for o in rows)
            total += sum(n)
            cut = Counter(k for o in rows for k in o["cuts"])
            print(
                f"{kind:11s} {level} items {len(rows):4d} chars median {statistics.median(n):7.0f}"
                f" p90 {n[int(0.9 * len(n))]:7d} max {n[-1]:7d} | cut: {dict(cut)}"
            )
    print(f"all prompts: {total:,} characters (~{total // 4:,} tokens at 4 characters/token)")


if __name__ == "__main__":
    main()
