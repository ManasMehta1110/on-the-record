"""Feasibility check: do agent PRs that claim "tests pass" have CI results on
the claimed commit, and how often did that CI fail?

For each agent, search recent PRs that mention tests passing, keep those whose
description matches a TESTS_PASS pattern (at most one PR per repo), then read
the check runs and commit statuses on the PR's head commit.

Usage: python feasibility.py [per_agent_target]
Writes data/feasibility/<agent>.jsonl and prints a summary.

PILOT, FROZEN. Produced DEVLOG 2026-12-08 00:19. Kept unchanged so that
entry can be reproduced; superseded by receipts/. Known issues (DEVLOG audit):
- the date loop can reach before Oct 9 (7 Devin PRs did);
- check runs read from the first page only (2 PRs had 100+);
- verdict() counts a still-running check as passed;
- the claim regex matches unticked to-do boxes and explanatory sentences;
- no retry on dropped connections.
Run from the repository root: python pilot/feasibility.py 100
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, timedelta
from pathlib import Path

GH = r"C:\Program Files\GitHub CLI\gh.exe"
API = "https://api.github.com"
OUT = Path(__file__).resolve().parent.parent / "data" / "feasibility"

AGENTS = {
    "copilot": "author:app/copilot-swe-agent",
    "devin": "author:app/devin-ai-integration",
}

# A claim that tests or CI passed. Deliberately narrow: precision matters more
# than recall for a feasibility count. Negations are filtered separately.
TESTS_PASS = re.compile(
    r"\b(all\s+)?(the\s+)?(unit\s+|existing\s+|new\s+)?tests?\s+(are\s+|now\s+|still\s+)*(pass|passes|passing|passed|green)\b"
    r"|\b(ci|checks?|build)\s+(is\s+|are\s+)?(now\s+)?(green|passing|passes|passed)\b"
    r"|\ball\s+checks\s+pass",
    re.IGNORECASE,
)
NEGATION = re.compile(r"\b(not|n't|fail|failing|unable|couldn't|could not|unverified|untested)\b", re.IGNORECASE)

FAILED = {"failure", "timed_out", "startup_failure"}
PASSED = {"success"}


def token() -> str:
    return subprocess.run([GH, "auth", "token"], capture_output=True, text=True, check=True).stdout.strip()


TOKEN = token()


def get(path: str, params: dict[str, str] | None = None) -> dict:
    url = API + path + ("?" + urllib.parse.urlencode(params) if params else "")
    req = urllib.request.Request(url, headers={
        "Authorization": f"Bearer {TOKEN}",
        "Accept": "application/vnd.github+json",
        "User-Agent": "on-the-record-feasibility",
    })
    for attempt in range(5):
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            if e.code in (403, 429) and attempt < 4:
                wait = int(e.headers.get("Retry-After") or 60)
                print(f"  rate limited, waiting {wait}s", flush=True)
                time.sleep(wait)
                continue
            raise
    raise RuntimeError("unreachable")


def claim_spans(body: str) -> list[str]:
    """Sentences that claim tests/CI passed and carry no negation."""
    spans = []
    for sentence in re.split(r"(?<=[.!?])\s+|\n+", body or ""):
        if TESTS_PASS.search(sentence) and not NEGATION.search(sentence):
            spans.append(sentence.strip()[:300])
    return spans


def search(agent_q: str, start: date, end: date) -> list[dict]:
    q = f"is:pr {agent_q} created:{start}..{end} tests pass"
    time.sleep(3)  # stay under the search burst limit
    return get("/search/issues", {"q": q, "per_page": "100"}).get("items", [])


def ci_on(owner: str, repo: str, sha: str) -> dict:
    runs = get(f"/repos/{owner}/{repo}/commits/{sha}/check-runs", {"per_page": "100"}).get("check_runs", [])
    status = get(f"/repos/{owner}/{repo}/commits/{sha}/status")
    checks = [{"name": c["name"], "app": (c.get("app") or {}).get("slug"), "status": c["status"],
               "conclusion": c["conclusion"], "completed_at": c.get("completed_at")} for c in runs]
    statuses = [{"context": s["context"], "state": s["state"]} for s in status.get("statuses", [])]
    return {"checks": checks, "statuses": statuses}


def verdict(ci: dict) -> str:
    conclusions = [c["conclusion"] for c in ci["checks"] if c["status"] == "completed"]
    states = [s["state"] for s in ci["statuses"]]
    if not ci["checks"] and not ci["statuses"]:
        return "no_ci"
    if any(c in FAILED for c in conclusions) or any(s in ("failure", "error") for s in states):
        return "ci_failed"
    if any(c == "action_required" for c in conclusions):
        return "awaiting_approval"
    if conclusions and all(c in PASSED | {"skipped", "neutral"} for c in conclusions) and all(s == "success" for s in states):
        return "ci_passed"
    return "ci_other"  # pending, cancelled, mixed


def run(agent: str, target: int) -> list[dict]:
    OUT.mkdir(parents=True, exist_ok=True)
    seen_repos: set[str] = set()
    rows: list[dict] = []
    end = date(2026, 12, 7)
    while len(rows) < target and end > date(2026, 10, 8):
        start = end - timedelta(days=6)
        items = search(AGENTS[agent], start, end)
        print(f"{agent} {start}..{end}: {len(items)} search hits", flush=True)
        for item in items:
            if len(rows) >= target:
                break
            repo_full = item["repository_url"].split("/repos/")[1]
            spans = claim_spans(item.get("body") or "")
            if repo_full in seen_repos or not spans:
                continue
            owner, repo = repo_full.split("/")
            try:
                pr = get(f"/repos/{owner}/{repo}/pulls/{item['number']}")
                ci = ci_on(owner, repo, pr["head"]["sha"])
            except urllib.error.HTTPError as e:
                print(f"  skip {item['html_url']}: HTTP {e.code}", flush=True)
                continue
            seen_repos.add(repo_full)
            rows.append({
                "agent": agent, "url": item["html_url"], "repo": repo_full,
                "created_at": item["created_at"], "state": pr["state"], "merged": pr.get("merged"),
                "head_sha": pr["head"]["sha"], "claims": spans, "ci": ci, "verdict": verdict(ci),
            })
        end = start - timedelta(days=1)
    with (OUT / f"{agent}.jsonl").open("w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r) + "\n")
    return rows


def main() -> None:
    target = int(sys.argv[1]) if len(sys.argv) > 1 else 100
    for agent in AGENTS:
        rows = run(agent, target)
        counts: dict[str, int] = {}
        for r in rows:
            counts[r["verdict"]] = counts.get(r["verdict"], 0) + 1
        print(f"\n== {agent}: {len(rows)} PRs with a tests-pass claim (1 per repo)")
        for k in ("ci_failed", "ci_passed", "awaiting_approval", "ci_other", "no_ci"):
            print(f"   {k:18s} {counts.get(k, 0)}")
        print(flush=True)


if __name__ == "__main__":
    main()
