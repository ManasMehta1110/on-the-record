"""Stage B, part 2: job records for the Actions jobs on pinned commits.

For every row of data/study/evidence.jsonl, `evidence.jobs_wanted` lists the
Actions jobs that ran on a pinned commit; each job's record (run attempt and
steps) is saved once to data/study/jobs.jsonl. The verdict step needs the
attempt to tell a first run from a re-run, and the passing steps to see
whether a passing job ran tests.

Resumable: jobs already saved are skipped; failures are logged to
jobs_errors.jsonl and retried on the next run.

Run from the repository root: python study/collect_jobs.py
"""

from __future__ import annotations

import json
import sys
from collections import Counter
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from receipts import evidence
from receipts.github import Client, GitHubError

DATA = Path("data/study")
EVIDENCE = DATA / "evidence.jsonl"
OUT = DATA / "jobs.jsonl"
ERRORS = DATA / "jobs_errors.jsonl"


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    with path.open(encoding="utf-8") as f:
        return [json.loads(line) for line in f]


def main() -> None:
    done = {(r["repo"], r["job_id"]) for r in read_jsonl(OUT)}
    wanted: list[tuple[str, int]] = []
    seen = set(done)
    for row in read_jsonl(EVIDENCE):
        for job_id in evidence.jobs_wanted(row):
            key = (row["repo"], job_id)
            if key not in seen:
                seen.add(key)
                wanted.append(key)
    print(f"already done {len(done)}, to do {len(wanted)}", flush=True)
    api = Client()
    tally: Counter[str] = Counter()
    with OUT.open("a", encoding="utf-8") as out, ERRORS.open("a", encoding="utf-8") as err:
        for i, (repo, job_id) in enumerate(wanted, 1):
            try:
                rec = evidence.job_record(api, repo, job_id)
            except (GitHubError, LookupError) as e:
                err.write(
                    json.dumps({"repo": repo, "job_id": job_id, "error": str(e)[:300]}) + "\n"
                )
                err.flush()
                tally["error"] += 1
            else:
                out.write(json.dumps({"repo": repo, "job_id": job_id, **rec}) + "\n")
                out.flush()
                tally["ok"] += 1
            if i % 200 == 0 or i == len(wanted):
                print(f"{i}/{len(wanted)} {dict(tally)}", flush=True)


if __name__ == "__main__":
    main()
