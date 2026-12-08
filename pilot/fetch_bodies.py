"""Collect PR descriptions for building and testing the claim extractor.

40 repositories drawn at random (fixed seed) from the feasibility set; for
each, the 100 most recent PRs (one page of the pulls list, which includes
descriptions), kept if created in the study window. Repositories are split
20/20 into a development half (rules are written against it) and a held-out
half (precision and recall are measured on it once, at the end).

Run from the repository root: python pilot/fetch_bodies.py
Writes data/claims_dev/{dev,heldout}.jsonl.
"""

from __future__ import annotations

import json
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from receipts.github import Client, GitHubError

SRC = Path("data/feasibility")
OUT = Path("data/claims_dev")
START, END = "2026-10-09", "2026-12-07"
SEED = 20261208
N_REPOS = 40


def main() -> None:
    repos = sorted(
        {
            json.loads(line)["repo"]
            for agent in ("copilot", "devin")
            for line in (SRC / f"{agent}.jsonl").open(encoding="utf-8")
        }
    )
    rng = random.Random(SEED)
    picked = rng.sample(repos, N_REPOS)
    halves = {"dev": picked[: N_REPOS // 2], "heldout": picked[N_REPOS // 2 :]}
    api = Client()
    OUT.mkdir(parents=True, exist_ok=True)
    for half, names in halves.items():
        n = 0
        with (OUT / f"{half}.jsonl").open("w", encoding="utf-8") as out:
            for repo in names:
                try:
                    prs = api.rest(
                        f"/repos/{repo}/pulls",
                        {"state": "all", "per_page": "100", "sort": "created", "direction": "desc"},
                    )
                except GitHubError as e:
                    print("skip", repo, e, flush=True)
                    continue
                for p in prs:
                    if not START <= p["created_at"][:10] <= END:
                        continue
                    user = p["user"]
                    out.write(
                        json.dumps(
                            {
                                "repo": repo,
                                "url": p["html_url"],
                                "created_at": p["created_at"],
                                "author_type": user["type"],
                                "login": user["login"],
                                "body": p.get("body") or "",
                            }
                        )
                        + "\n"
                    )
                    n += 1
        print(half, len(names), "repos,", n, "PRs", flush=True)


if __name__ == "__main__":
    main()
