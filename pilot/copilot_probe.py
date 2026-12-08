"""Probe Copilot coding agent PRs opened under the user's own account.

From mid-November 2026 the `author:app/copilot-swe-agent` count falls from
~14,000 a week to ~150 while Copilot's description marker
("<!-- START COPILOT CODING AGENT SUFFIX -->") stays at ~3,300-3,900 a week
(DEVLOG Dec 8, stage A). For four date slices: the weekly count of each
query, then up to 100 marker hits, recording the author, whether the literal
marker is in the raw body, and every Copilot HTML-comment marker seen.

Run from the repository root: python pilot/copilot_probe.py
Writes data/agents/copilot_probe.json.
"""

from __future__ import annotations

import json
import re
import sys
import time
from collections import Counter
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from receipts.github import Client

OUT = Path("data/agents/copilot_probe.json")
WEEKS = [
    "2026-10-09..2026-10-15",
    "2026-11-06..2026-11-12",
    "2026-11-20..2026-11-26",
    "2026-12-01..2026-12-07",
]
QUERIES = ["author:app/copilot-swe-agent", '"COPILOT CODING AGENT SUFFIX"']
SEARCH_GAP = 6.0  # seconds between searches (the burst limit trips at ~4 fast ones)
MARKER = "<!-- START COPILOT CODING AGENT SUFFIX -->"
ANY_MARKER = re.compile(r"<!--\s*(?:START|END)?\s*COPILOT[^>]*-->", re.I)


def main() -> None:
    api = Client()

    def search(q: str, week: str, per_page: int) -> Any:
        res = api.rest(
            "/search/issues", {"q": f"{q} is:pr created:{week}", "per_page": str(per_page)}
        )
        time.sleep(SEARCH_GAP)
        return res

    out: dict[str, Any] = {"weeks": {}}
    for week in WEEKS:
        counts = {q: search(q, week, 1)["total_count"] for q in QUERIES}
        items = search(QUERIES[1], week, 100)["items"]
        rows = []
        for it in items:
            body = it.get("body") or ""
            rows.append(
                {
                    "url": it["html_url"],
                    "login": it["user"]["login"],
                    "type": it["user"]["type"],
                    "literal_marker": MARKER in body,
                    "markers": sorted({m.group(0) for m in ANY_MARKER.finditer(body)}),
                    "tail": body[-400:],
                }
            )
        out["weeks"][week] = {
            "counts": counts,
            "seen": len(rows),
            "by_author": Counter("Copilot" if r["login"] == "Copilot" else r["type"] for r in rows),
            "literal_marker": sum(r["literal_marker"] for r in rows),
            "marker_forms": Counter(m for r in rows for m in r["markers"]),
            "rows": rows,
        }
        w = out["weeks"][week]
        print(week, counts, "seen", w["seen"], dict(w["by_author"]), "literal", w["literal_marker"])
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(out, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
