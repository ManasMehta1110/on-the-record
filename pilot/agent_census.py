"""Census of footer-identified agent PRs (Codex, Claude Code) in the window.

For each body-signature query in receipts.agents.SEARCH: every search hit in
the study window (date ranges split until each has at most 1,000 hits, the
search cap), each confirmed with agents.identify on its description.

Run from the repository root: python pilot/agent_census.py
Writes data/agents/census_<agent>.jsonl (one line per search hit).
"""

from __future__ import annotations

import collections
import json
import sys
import time
from datetime import date, timedelta
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from receipts import agents
from receipts.github import Client

OUT = Path("data/agents")
START, END = date(2026, 10, 9), date(2026, 12, 7)
CAP = 1000  # search returns at most this many hits per query
SEARCH_GAP = 6.0


class Search:
    def __init__(self, api: Client) -> None:
        self.api = api

    def __call__(self, q: str, page: int = 1, per_page: int = 100) -> Any:
        res = self.api.rest(
            "/search/issues",
            {"q": q, "per_page": str(per_page), "page": str(page), "sort": "created"},
        )
        time.sleep(SEARCH_GAP)
        return res


def ranges(search: Search, query: str, lo: date, hi: date) -> list[tuple[date, date, int]]:
    """Date ranges covering lo..hi, each with at most CAP hits."""
    total = search(f"{query} is:pr created:{lo}..{hi}", per_page=1)["total_count"]
    if total <= CAP or lo == hi:
        if total > CAP:
            print(f"  WARNING {lo}: {total} hits, only {CAP} reachable", flush=True)
        return [(lo, hi, total)]
    mid = lo + (hi - lo) // 2
    return ranges(search, query, lo, mid) + ranges(search, query, mid + timedelta(days=1), hi)


def main() -> None:
    search = Search(Client())
    OUT.mkdir(parents=True, exist_ok=True)
    for agent in (agents.CODEX, agents.CLAUDE_CODE):
        for query in agents.SEARCH[agent]:
            if query.startswith("author:"):
                continue  # bot authors need no census
            rows: list[dict[str, Any]] = []
            seen: set[str] = set()
            for lo, hi, total in ranges(search, query, START, END):
                pages = -(-min(total, CAP) // 100)  # ceiling; page 11 is past the cap
                for page in range(1, pages + 1):
                    items = search(f"{query} is:pr created:{lo}..{hi}", page=page)["items"]
                    for it in items:
                        if it["html_url"] in seen:
                            continue
                        seen.add(it["html_url"])
                        body = it.get("body") or ""
                        rows.append(
                            {
                                "url": it["html_url"],
                                "repo": it["repository_url"].split("/repos/")[1],
                                "login": it["user"]["login"],
                                "author_type": it["user"]["type"],
                                "created_at": it["created_at"],
                                "agent": agents.identify(it["user"]["login"], body),
                                "body": body,
                            }
                        )
                    if len(items) < 100:
                        break
                print(f"  {agent} {lo}..{hi}: {total} hits", flush=True)
            path = OUT / f"census_{agent}.jsonl"
            with path.open("w", encoding="utf-8") as f:
                for r in rows:
                    f.write(json.dumps(r) + "\n")
            got = collections.Counter(r["agent"] for r in rows)
            mine = [r for r in rows if r["agent"] == agent]
            per_repo = collections.Counter(r["repo"] for r in mine)
            top = per_repo.most_common(1)[0][1] if per_repo else 0
            print(
                f"{agent}: {len(rows)} hits, identified {dict(got)}; confirmed {len(mine)} PRs "
                f"in {len(per_repo)} repos by {len({r['login'] for r in mine})} logins; "
                f"largest repo {top}; repos with >=5: {sum(n >= 5 for n in per_repo.values())}",
                flush=True,
            )


if __name__ == "__main__":
    main()
