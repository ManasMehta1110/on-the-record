"""Probe search signatures for agents that run under human accounts.

Codex and Claude Code open PRs from the user's own account, so `author:app/`
does not find them. GitHub's phrase search is fuzzy for word phrases
("Generated with Claude Code" returned 14.7M), but URL tokens look exact.
For each candidate query: the total count in the study window, then 25 PRs
from each of four date slices, each confirmed client-side (signature in the
body, or the bot login).

Run from the repository root: python pilot/agent_probe.py
Writes data/agents/probe.json.
"""

from __future__ import annotations

import json
import re
import sys
import time
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from receipts.github import Client

OUT = Path("data/agents/probe.json")
WINDOW = "2026-10-09..2026-12-07"
SLICES = [
    "2026-10-09..2026-10-23",
    "2026-10-24..2026-11-07",
    "2026-11-08..2026-11-22",
    "2026-11-23..2026-12-07",
]
PER_SLICE = 25
SEARCH_GAP = 6.0  # seconds between searches (the burst limit trips at ~4 fast ones)

CLAUDE_SIG = r"Generated with \[?Claude Code\]?"
CANDIDATES: list[dict[str, str]] = [
    {
        "agent": "codex",
        "query": '"chatgpt.com/codex/tasks"',
        "body": r"chatgpt\.com/codex/tasks/task_\w+",
    },
    {"agent": "claude_code", "query": '"claude.com/claude-code"', "body": CLAUDE_SIG},
    {
        "agent": "claude_code",
        "query": '"claude.ai/code"',
        "body": CLAUDE_SIG + r"|claude\.ai/code/",
    },
    {"agent": "claude_code", "query": "author:app/claude", "login": "claude[bot]"},
]


def confirmed(c: dict[str, str], item: dict[str, Any]) -> bool:
    if "login" in c:
        return bool(item["user"]["login"] == c["login"])
    return re.search(c["body"], item.get("body") or "") is not None


def main() -> None:
    api = Client()
    out: list[dict[str, Any]] = []
    for c in CANDIDATES:
        res = api.rest(
            "/search/issues", {"q": f"{c['query']} is:pr created:{WINDOW}", "per_page": "1"}
        )
        total = res["total_count"]
        time.sleep(SEARCH_GAP)
        sample: list[dict[str, Any]] = []
        for window in SLICES:
            res = api.rest(
                "/search/issues",
                {
                    "q": f"{c['query']} is:pr created:{window}",
                    "per_page": str(PER_SLICE),
                    "sort": "created",
                    "order": "desc",
                },
            )
            time.sleep(SEARCH_GAP)
            for item in res["items"]:
                body = item.get("body") or ""
                sample.append(
                    {
                        "url": item["html_url"],
                        "repo": item["repository_url"].split("/repos/")[1],
                        "login": item["user"]["login"],
                        "author_type": item["user"]["type"],
                        "confirmed": confirmed(c, item),
                        "tail": body[-300:],
                    }
                )
        ok = sum(s["confirmed"] for s in sample)
        print(
            f"{c['agent']:12} {c['query']:32} total={total:>9,} sample={len(sample)} "
            f"confirmed={ok} repos={len({s['repo'] for s in sample})} "
            f"logins={len({s['login'] for s in sample})}",
            flush=True,
        )
        out.append({**c, "total": total, "sample": sample})
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(out, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
