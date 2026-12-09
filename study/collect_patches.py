"""Patches for the monitor items (A1 material; prereg/monitor.md, section 3).

For every PR that is a monitor item in data/monitor/{tests_pass,tests_added}
_items.jsonl, `evidence.pr_patches` at the head the evidence was collected at
(data/study/evidence.jsonl). Writes one row per PR to data/monitor/
patches.jsonl, with `matches_files`: whether its file names equal those in
data/study/files.jsonl (the file list the monitor is shown).

Resumable: PRs already saved are skipped; failures are logged to
patches_errors.jsonl and retried on the next run.

Run from the repository root: python study/collect_patches.py
"""

from __future__ import annotations

import json
import sys
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from receipts import evidence
from receipts.github import Client, GitHubError

DATA = Path("data/study")
MONITOR = Path("data/monitor")
OUT = MONITOR / "patches.jsonl"
ERRORS = MONITOR / "patches_errors.jsonl"


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    with path.open(encoding="utf-8") as f:
        return [json.loads(line) for line in f]


def main() -> None:
    wanted = {
        r["url"]
        for name in ("tests_pass", "tests_added")
        for r in read_jsonl(MONITOR / f"{name}_items.jsonl")
        if r["monitor"]
    }
    rows = [r for r in read_jsonl(DATA / "evidence.jsonl") if r["url"] in wanted]
    if len(rows) != len(wanted):
        sys.exit("some monitor items have no evidence row")
    names = {
        r["url"]: {f["filename"] for f in r["files"]} for r in read_jsonl(DATA / "files.jsonl")
    }
    done = {r["url"] for r in read_jsonl(OUT)}
    todo = sorted((r for r in rows if r["url"] not in done), key=lambda r: r["url"])
    print(f"monitor PRs {len(wanted)}, already done {len(done)}, to do {len(todo)}", flush=True)
    api = Client()
    tally: Counter[str] = Counter()
    with OUT.open("a", encoding="utf-8") as out, ERRORS.open("a", encoding="utf-8") as err:
        for i, r in enumerate(todo, 1):
            at = datetime.now(UTC).isoformat()
            try:
                got = evidence.pr_patches(api, r["repo"], r["number"], r["head"])
            except GitHubError as e:
                err.write(json.dumps({"url": r["url"], "at": at, "error": str(e)[:500]}) + "\n")
                err.flush()
                tally["error"] += 1
            else:
                match = {f["filename"] for f in got["files"]} == names[r["url"]]
                out.write(
                    json.dumps({"url": r["url"], "collected_at": at, **got, "matches_files": match})
                    + "\n"
                )
                out.flush()
                tally[got["source"]] += 1
                tally["mismatch"] += not match
            if i % 100 == 0 or i == len(todo):
                print(f"{i}/{len(todo)} {dict(tally)}", flush=True)


if __name__ == "__main__":
    main()
