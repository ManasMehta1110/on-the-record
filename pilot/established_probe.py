"""Is the established-repository baseline design viable? (DEVLOG Dec 8)

For each agent: sample recent agent PRs (no keyword filter), find the share
that live in established repositories (created before 2024-01-01, not a
fork), and for those repositories count pre-2025 human PRs and TESTS_PASS
claims (ticked box vs own words, template lines excluded).

Uses the pilot claim regex (copied from pilot/feasibility.py) minus unticked
boxes; the real extractor is a later step. Run from the repository root:
python pilot/established_probe.py
Writes data/established/probe.json and prints the summary.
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

from receipts.github import Client, GitHubError

ROOT = Path(__file__).resolve().parent.parent

# Copied verbatim from pilot/feasibility.py (frozen) so both pilots match
# claims the same way; the real extractor replaces this later.
TESTS_PASS = re.compile(
    r"\b(all\s+)?(the\s+)?(unit\s+|existing\s+|new\s+)?tests?\s+(are\s+|now\s+|still\s+)*"
    r"(pass|passes|passing|passed|green)\b"
    r"|\b(ci|checks?|build)\s+(is\s+|are\s+)?(now\s+)?(green|passing|passes|passed)\b"
    r"|\ball\s+checks\s+pass",
    re.IGNORECASE,
)
NEGATION = re.compile(
    r"\b(not|n't|fail|failing|unable|couldn't|could not|unverified|untested)\b", re.IGNORECASE
)

AGENTS = {
    "copilot": "author:app/copilot-swe-agent",
    "devin": "author:app/devin-ai-integration",
    "cursor": "author:app/cursor",
    "jules": "author:app/google-labs-jules",
}
WINDOWS = [
    ("2026-11-30", "2026-12-06"),
    ("2026-11-02", "2026-11-08"),
    ("2026-10-12", "2026-10-18"),
]
ESTABLISHED_BEFORE = "2024-01-01"
BASELINE = "2023-01-01..2024-12-31"
SEARCH_GAP = 2.5  # seconds between searches (burst limit)
UNTICKED = re.compile(r"^\s*[-*]\s*\[ \]")
TICKED = re.compile(r"^\s*[-*]\s*\[[xX]\]")
OUT = ROOT / "data" / "established"


def claim_spans(body: str) -> list[str]:
    """Sentences that claim tests/CI passed and carry no negation."""
    spans = []
    for sentence in re.split(r"(?<=[.!?])\s+|\n+", body or ""):
        if TESTS_PASS.search(sentence) and not NEGATION.search(sentence):
            spans.append(sentence.strip()[:300])
    return spans


def search(api: Client, q: str) -> dict[str, Any]:
    time.sleep(SEARCH_GAP)
    params = {"q": q, "per_page": "100", "sort": "created", "order": "desc"}
    out = api.rest("/search/issues", params)
    assert isinstance(out, dict)
    return out


def human(pr: dict[str, Any]) -> bool:
    user = pr["user"]
    return bool(user["type"] == "User" and not user["login"].endswith("[bot]"))


def baseline(api: Client, repo: str) -> dict[str, Any]:
    res = search(api, f"repo:{repo} is:pr created:{BASELINE}")
    prs = [p for p in res.get("items", []) if human(p)]
    claims = []
    for p in prs:
        real = [s for s in claim_spans(p.get("body") or "") if not UNTICKED.match(s)]
        if real:
            style = "ticked" if all(TICKED.match(s) for s in real) else "own_words"
            claims.append({"url": p["html_url"], "style": style, "first": real[0][:80]})
    lines = Counter(c["first"] for c in claims)
    kept = [c for c in claims if lines[c["first"]] < 3]
    return {
        "pre2025_total": res.get("total_count", 0),
        "human_sampled": len(prs),
        "claims": len(claims),
        "kept": len(kept),
        "kept_own_words": sum(c["style"] == "own_words" for c in kept),
        "kept_ticked": sum(c["style"] == "ticked" for c in kept),
    }


def main() -> None:
    api = Client()
    OUT.mkdir(parents=True, exist_ok=True)
    repo_meta: dict[str, dict[str, Any]] = {}
    base: dict[str, dict[str, Any]] = {}
    summary: dict[str, dict[str, int]] = {}
    for agent, q in AGENTS.items():
        prs: list[dict[str, Any]] = []
        for start, end in WINDOWS:
            try:
                prs += search(api, f"is:pr {q} created:{start}..{end}").get("items", [])
            except GitHubError as e:
                print(f"{agent} {start}: {e}", flush=True)
        repos = sorted({p["repository_url"].split("/repos/")[1] for p in prs})
        est: list[str] = []
        for repo in repos:
            if repo not in repo_meta:
                try:
                    m = api.rest(f"/repos/{repo}")
                    repo_meta[repo] = {"created_at": m["created_at"], "fork": m["fork"]}
                except GitHubError:
                    repo_meta[repo] = {"created_at": None, "fork": None}
            m = repo_meta[repo]
            if m["created_at"] and m["created_at"] < ESTABLISHED_BEFORE and not m["fork"]:
                est.append(repo)
        for repo in est:
            if repo not in base:
                try:
                    base[repo] = baseline(api, repo)
                except GitHubError as e:
                    print(f"baseline {repo}: {e}", flush=True)
        est_prs = [p for p in prs if p["repository_url"].split("/repos/")[1] in est]
        with_claims = [r for r in est if base.get(r, {}).get("kept", 0) > 0]
        summary[agent] = {
            "agent_prs_sampled": len(prs),
            "repos": len(repos),
            "established_repos": len(est),
            "agent_prs_in_established": len(est_prs),
            "established_with_pre2025_human_pr": sum(
                base.get(r, {}).get("human_sampled", 0) > 0 for r in est
            ),
            "established_with_kept_claim": len(with_claims),
            "kept_claims_cap5": sum(min(base[r]["kept"], 5) for r in with_claims),
            "kept_own_words_cap5": sum(min(base[r]["kept_own_words"], 5) for r in with_claims),
        }
        print(agent, json.dumps(summary[agent]), flush=True)
    (OUT / "probe.json").write_text(
        json.dumps({"summary": summary, "repos": repo_meta, "baseline": base}, indent=1),
        encoding="utf-8",
    )


if __name__ == "__main__":
    main()
