"""How many feasibility repos have pre-2025 human PRs with TESTS_PASS claims?
Search per repo, PRs created 2023-01-01..2024-12-31 (first 100 hits).

PILOT. Produced DEVLOG 2026-12-08 12:33 (pre-2025 baseline).
Limits: GitHub search returns the first 100 hits per repository by
relevance, not a random sample; template filter is "same first claim line
in >= 3 PRs of a repository".
Run from the repository root: python pilot/pre2025_probe.py
"""
import json, re, sys, time
from collections import Counter
sys.path[:0] = [".", "pilot"]  # run from the repository root
from receipts.github import Client, GitHubError
from feasibility import claim_spans

api = Client()
UNTICKED = re.compile(r"^\s*[-*]\s*\[ \]")
repos = []
for a in ("copilot", "devin"):
    for l in open(f"data/feasibility/{a}.jsonl", encoding="utf-8"):
        repos.append(json.loads(l)["repo"])
c = Counter(); out = []
for i, repo in enumerate(repos):
    time.sleep(2.5)
    try:
        res = api.rest("/search/issues", {"q": f"repo:{repo} is:pr created:2023-01-01..2024-12-31", "per_page": "100"})
    except GitHubError as e:
        c["failed"] += 1; print("fail", repo, e, flush=True); continue
    total = res.get("total_count", 0)
    human = [p for p in res.get("items", []) if p["user"]["type"] == "User" and not p["user"]["login"].endswith("[bot]")]
    claims = []
    for p in human:
        real = [s for s in claim_spans(p.get("body") or "") if not UNTICKED.match(s)]
        if real: claims.append({"url": p["html_url"], "spans": real})
    # template filter: same first line in >=3 PRs of this repo
    first = Counter(x["spans"][0][:60] for x in claims)
    kept = [x for x in claims if first[x["spans"][0][:60]] < 3]
    out.append({"repo": repo, "pre2025_prs": total, "human_sampled": len(human), "claims": len(claims), "kept": len(kept), "items": kept})
    c["repos_with_pre2025_prs"] += total > 0
    c["repos_with_kept_claim"] += len(kept) > 0
    c["kept_cap5"] += min(len(kept), 5)
    c["kept"] += len(kept); c["claims"] += len(claims); c["human_sampled"] += len(human)
    if i % 25 == 0: print(i, dict(c), flush=True)
json.dump(out, open("data/feasibility/pre2025_claims.json", "w", encoding="utf-8"))
print("FINAL", dict(c))
