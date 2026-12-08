"""Risk 2: in the feasibility repos, how many human PRs (Oct 9-Dec 7) make a
TESTS_PASS claim? Same regex as feasibility.py; unticked checkboxes counted
separately since they are to-dos, not claims.

PILOT. Produced DEVLOG 2026-12-08 12:20 (human-baseline risk check).
Limits: the 100 most recent PRs per repository only; agent-signature filter
is a short regex list; claim regex precision not measured on this set.
Run from the repository root: python pilot/baseline_probe.py
"""
import json, re, sys
from collections import Counter
sys.path[:0] = [".", "pilot"]  # run from the repository root
from receipts.github import Client, GitHubError
from feasibility import claim_spans

api = Client()
AGENT_SIGNS = re.compile(r"chatgpt\.com/codex|claude\.ai/code|claude\.com/claude-code|Generated with \[?Claude Code"
                         r"|app\.devin\.ai|devin\.ai|cursor\.com|jules\.google|Co-authored-by: Copilot", re.I)
UNTICKED = re.compile(r"^\s*[-*]\s*\[ \]")
repos = []
for a in ("copilot", "devin"):
    for l in open(f"data/feasibility/{a}.jsonl", encoding="utf-8"):
        repos.append(json.loads(l)["repo"])
c = Counter(); per_repo = []; claims_out = []
for repo in repos:
    try:
        prs = api.rest(f"/repos/{repo}/pulls", {"state": "all", "per_page": "100", "sort": "created", "direction": "desc"})
    except GitHubError as e:
        c["repo_failed"] += 1; continue
    h = hc = 0
    for p in prs:
        if not ("2026-10-09" <= p["created_at"][:10] <= "2026-12-07"): continue
        if p["user"]["type"] != "User" or p["user"]["login"].endswith("[bot]"): c["bot_pr"] += 1; continue
        body = p.get("body") or ""
        if AGENT_SIGNS.search(body): c["human_acct_agent_signed"] += 1; continue
        h += 1
        spans = claim_spans(body)
        real = [s for s in spans if not UNTICKED.match(s)]
        if real:
            hc += 1; c["human_claim"] += 1
            ticked = [x for x in real if re.match(r"^\s*[-*]\s*\[[xX]\]", x)]
            kind = "ticked_box_only" if len(ticked) == len(real) else "free_text"
            c["claim_" + kind] += 1
            claims_out.append({"repo": repo, "url": p["html_url"], "login": p["user"]["login"], "kind": kind, "spans": real})
        elif spans: c["human_unticked_only"] += 1
    c["human_pr"] += h
    per_repo.append((repo, h, hc))
c["repos"] = len(per_repo)
c["repos_with_any_human_pr"] = sum(1 for _, h, _ in per_repo if h)
c["repos_with_human_claim"] = sum(1 for *_, hc in per_repo if hc)
print(dict(c))
json.dump(per_repo, open("data/feasibility/baseline_probe.json", "w"))
json.dump(claims_out, open("data/feasibility/baseline_claims.json", "w"))
