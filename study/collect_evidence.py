"""Stage B of the study: collect evidence for every sampled PR.

For each PR in data/study/sample.jsonl, `receipts.evidence.collect`: the
description history, every TESTS_PASS claim in the current description
pinned to the commit it describes, and CI on those commits and the head.
No verdicts here (see receipts/evidence.py).

Resumable: PRs already in evidence.jsonl are skipped. A PR that fails
(deleted repository, PR not found, more than 250 commits, API errors after
retries) is logged to evidence_errors.jsonl and not retried, so a later run
(such as one for the wave-2 sample) leaves earlier results unchanged; delete
its line there to retry it.
Any other exception stops the run, so unexpected API shapes get fixed, not
skipped.

Run from the repository root: python study/collect_evidence.py [--limit N]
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
SAMPLE = DATA / "sample.jsonl"
OUT = DATA / "evidence.jsonl"
ERRORS = DATA / "evidence_errors.jsonl"
KEEP = ("arm", "stratum", "url", "repo", "number", "login", "author_type", "created_at")


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    with path.open(encoding="utf-8") as f:
        return [json.loads(line) for line in f]


def parse_limit(argv: list[str]) -> int | None:
    if not argv:
        return None
    if len(argv) == 2 and argv[0] == "--limit" and argv[1].isdigit():
        return int(argv[1])
    sys.exit("usage: python study/collect_evidence.py [--limit N]")


def main(argv: list[str]) -> None:
    limit = parse_limit(argv)
    done = {r["url"] for r in read_jsonl(OUT)}
    failed = {r["url"] for r in read_jsonl(ERRORS)} - done
    skip = done | failed
    todo = [r for r in read_jsonl(SAMPLE) if r["url"] not in skip][:limit]
    print(f"already done {len(done)}, failed before {len(failed)}, to do {len(todo)}", flush=True)
    api = Client()
    tally: Counter[str] = Counter()
    with OUT.open("a", encoding="utf-8") as out, ERRORS.open("a", encoding="utf-8") as err:
        for i, r in enumerate(todo, 1):
            base = {k: r[k] for k in KEEP}
            at = datetime.now(UTC).isoformat()
            try:
                ev = evidence.collect(api, r["repo"], r["number"])
            except (GitHubError, LookupError) as e:
                err.write(json.dumps({**base, "at": at, "error": str(e)[:500]}) + "\n")
                err.flush()
                tally["error"] += 1
            else:
                out.write(json.dumps({**base, "collected_at": at, **ev}) + "\n")
                out.flush()
                tally["ok"] += 1
                tally["with_claim"] += bool(ev["claims"])
                tally["claims"] += len(ev["claims"])
            if i % 25 == 0 or i == len(todo):
                print(f"{i}/{len(todo)} {dict(tally)}", flush=True)


if __name__ == "__main__":
    main(sys.argv[1:])
