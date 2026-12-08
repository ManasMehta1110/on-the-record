"""Real run: pin each feasibility claim to its commit; re-read CI there.

PILOT, FROZEN. Produced DEVLOG 2026-12-08 00:33 (real run of fix 1).
Known issues: inherits feasibility.verdict() (running check counted as
passed) and reads one page of check runs; pins on the first matched sentence
even when it is an unticked box. Corrected by pilot/recheck.py.
Run from the repository root: python pilot/pin_run.py
"""
import json, sys
from collections import Counter
sys.path[:0] = [".", "pilot"]  # run from the repository root
from receipts.github import Client, GitHubError
from receipts.timing import fetch_history, claim_commit, PINNED
import feasibility as f  # reuses verdict() only

api = Client()

def ci_on(owner, repo, sha):
    runs = api.rest(f"/repos/{owner}/{repo}/commits/{sha}/check-runs", {"per_page": "100"}).get("check_runs", [])
    status = api.rest(f"/repos/{owner}/{repo}/commits/{sha}/status")
    return {"checks": [{"name": c["name"], "app": (c.get("app") or {}).get("slug"), "status": c["status"],
                        "conclusion": c["conclusion"], "completed_at": c.get("completed_at")} for c in runs],
            "statuses": [{"context": x["context"], "state": x["state"]} for x in status.get("statuses", [])]}
out = open("data/feasibility/pinned.jsonl", "w", encoding="utf-8")
reasons, moved, verdicts = Counter(), Counter(), Counter()
for agent in ("copilot", "devin"):
    for line in open(f"data/feasibility/{agent}.jsonl", encoding="utf-8"):
        r = json.loads(line)
        owner, repo = r["repo"].split("/")
        num = int(r["url"].rsplit("/", 1)[1])
        try:
            h = fetch_history(api, owner, repo, num)
        except (GitHubError, LookupError) as e:
            print("skip", r["url"], e, flush=True); reasons["fetch_failed"] += 1; continue
        cc = claim_commit(h, r["claims"][0])
        reasons[cc.reason] += 1
        row = {"url": r["url"], "agent": agent, "old_verdict": r["verdict"], "head": r["head_sha"],
               "reason": cc.reason, "claim_commit": cc.oid,
               "claim_time": cc.claim_time.isoformat() if cc.claim_time else None,
               "n_versions": len(h.versions), "n_commits": len(h.commits)}
        if cc.reason == PINNED:
            same = cc.oid == r["head_sha"]
            moved["same_as_head" if same else "earlier_commit"] += 1
            try:
                ci = r["ci"] if same else ci_on(owner, repo, cc.oid)
                row["verdict"] = f.verdict(ci); row["ci"] = ci
            except GitHubError as e:
                print("ci fetch failed", r["url"], e, flush=True); row["verdict"] = "ci_fetch_failed"
            verdicts[(r["verdict"], row["verdict"])] += 1
        out.write(json.dumps(row) + "\n"); out.flush()
print("reasons", dict(reasons)); print("pinned", dict(moved))
for k, n in sorted(verdicts.items()): print("  ", k, n)
