"""Corrected re-check of the 197 feasibility PRs (DEVLOG audit, Dec 8).

Fixes the pilot issues found in the audit:
- PRs created before 2026-10-09 are dropped (outside the 60-day window);
- unticked task-list items are not claims; PRs with no other claim are
  dropped, and pinning uses the first real claim;
- CI is read with receipts.ci: every page of check runs, and a running check
  is "pending", never "passed";
- CI is re-read now on both the head and the pinned commit, so the two
  columns are compared at the same moment.

Run from the repository root: python pilot/recheck.py
Writes data/feasibility/recheck.jsonl and prints the summary.
"""

from __future__ import annotations

import json
import re
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from receipts.ci import ci_state, fetch_ci
from receipts.github import Client, GitHubError
from receipts.timing import PINNED, claim_commit, fetch_history

DATA = Path("data/feasibility")
START = "2026-10-09"
UNTICKED = re.compile(r"^\s*[-*]\s*\[ \]")


def main() -> None:
    api = Client()
    tally: Counter[str] = Counter()
    moves: Counter[tuple[str, str]] = Counter()
    with (DATA / "recheck.jsonl").open("w", encoding="utf-8") as out:
        for agent in ("copilot", "devin"):
            for line in (DATA / f"{agent}.jsonl").open(encoding="utf-8"):
                r = json.loads(line)
                if r["created_at"] < START:
                    tally["dropped_before_window"] += 1
                    continue
                claims = [c for c in r["claims"] if not UNTICKED.match(c)]
                if not claims:
                    tally["dropped_unticked_only"] += 1
                    continue
                owner, repo = r["repo"].split("/")
                number = int(r["url"].rsplit("/", 1)[1])
                row = {"agent": agent, "url": r["url"], "claim": claims[0]}
                try:
                    pin = claim_commit(fetch_history(api, owner, repo, number), claims[0])
                    row["reason"] = pin.reason
                    row["head"] = r["head_sha"]
                    row["head_state"] = ci_state(fetch_ci(api, r["repo"], r["head_sha"]))
                    if pin.reason == PINNED and pin.oid is not None:
                        row["pinned"] = pin.oid
                        same = pin.oid == r["head_sha"]
                        row["pinned_state"] = (
                            row["head_state"]
                            if same
                            else ci_state(fetch_ci(api, r["repo"], pin.oid))
                        )
                        tally["pinned_same_as_head" if same else "pinned_earlier"] += 1
                        moves[(row["head_state"], row["pinned_state"])] += 1
                except (GitHubError, LookupError) as e:
                    row["reason"] = f"error: {e}"
                    tally["error"] += 1
                tally["kept"] += 1
                tally["reason:" + row["reason"].split(":")[0]] += 1
                out.write(json.dumps(row) + "\n")
                out.flush()
    print(json.dumps(dict(tally), indent=1))
    print("head_state -> pinned_state")
    for (a, b), n in sorted(moves.items()):
        print(f"  {a:18s} -> {b:18s} {n}")


if __name__ == "__main__":
    main()
