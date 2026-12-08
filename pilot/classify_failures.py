"""Real run of receipts.checks on the corrected pilot (DEVLOG Dec 8).

For every PR in data/feasibility/recheck.jsonl whose pinned commit failed
CI, re-read CI on that commit, classify every failure (reading failed steps
of GitHub Actions jobs) and record whether any test step failed.

Run from the repository root: python pilot/classify_failures.py
Writes data/feasibility/failures.jsonl and prints the summary.
"""

from __future__ import annotations

import json
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from receipts.checks import failures, tests_failed
from receipts.ci import FAILED, ci_state, fetch_ci
from receipts.github import Client, GitHubError

DATA = Path("data/feasibility")


def main() -> None:
    api = Client()
    kinds: Counter[str] = Counter()
    prs: Counter[str] = Counter()
    with (DATA / "failures.jsonl").open("w", encoding="utf-8") as out:
        for line in (DATA / "recheck.jsonl").open(encoding="utf-8"):
            r = json.loads(line)
            if r.get("pinned_state") != FAILED:
                continue
            repo = "/".join(r["url"].split("/")[3:5])
            try:
                ci = fetch_ci(api, repo, r["pinned"])
                fails = failures(api, repo, ci)
            except GitHubError as e:
                prs["error"] += 1
                print("error", r["url"], e, flush=True)
                continue
            state = ci_state(ci)
            if state != FAILED:  # re-run since the re-check
                prs[f"now_{state}"] += 1
            kinds.update(f.kind for f in fails)
            hit = tests_failed(fails)
            prs["test_failed" if hit else "only_non_test_failures"] += 1
            out.write(
                json.dumps(
                    {
                        "url": r["url"],
                        "agent": r["agent"],
                        "claim": r["claim"],
                        "head_state": r["head_state"],
                        "tests_failed": hit,
                        "failures": [
                            {"name": f.name, "app": f.app, "steps": f.steps, "kind": f.kind}
                            for f in fails
                        ],
                    }
                )
                + "\n"
            )
    print("failures by kind:", dict(kinds))
    print("PRs:", dict(prs))


if __name__ == "__main__":
    main()
