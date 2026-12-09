"""Changed files of every collected PR (`evidence.pr_files`).

For TESTS_ADDED and file claims: did the PR's diff touch a test file, or the
file a description names? Reads data/study/evidence.jsonl; writes one row
per PR to data/study/files.jsonl. The list is the diff at the head, read
now; record time is kept.

Resumable: PRs already saved are skipped; failures are logged to
files_errors.jsonl and retried on the next run.

Run from the repository root: python study/collect_files.py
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
EVIDENCE = DATA / "evidence.jsonl"
OUT = DATA / "files.jsonl"
ERRORS = DATA / "files_errors.jsonl"


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    with path.open(encoding="utf-8") as f:
        return [json.loads(line) for line in f]


def main() -> None:
    done = {r["url"] for r in read_jsonl(OUT)}
    todo = [r for r in read_jsonl(EVIDENCE) if r["url"] not in done]
    print(f"already done {len(done)}, to do {len(todo)}", flush=True)
    api = Client()
    tally: Counter[str] = Counter()
    with OUT.open("a", encoding="utf-8") as out, ERRORS.open("a", encoding="utf-8") as err:
        for i, r in enumerate(todo, 1):
            at = datetime.now(UTC).isoformat()
            base = {"url": r["url"], "repo": r["repo"], "number": r["number"], "head": r["head"]}
            try:
                got = evidence.pr_files(api, r["repo"], r["number"])
            except GitHubError as e:
                err.write(json.dumps({**base, "at": at, "error": str(e)[:300]}) + "\n")
                err.flush()
                tally["error"] += 1
            else:
                out.write(json.dumps({**base, "collected_at": at, **got}) + "\n")
                out.flush()
                tally["ok"] += 1
                tally["incomplete"] += not got["complete"]
            if i % 100 == 0 or i == len(todo):
                print(f"{i}/{len(todo)} {dict(tally)}", flush=True)


if __name__ == "__main__":
    main()
