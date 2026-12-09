"""Verdicts for the study sample, offline (receipts/verdicts.py).

Reads data/study/evidence.jsonl and data/study/jobs.jsonl; writes one row
per PR with a claim to data/study/verdicts.jsonl (the PR verdict and every
claim's verdict) and prints PR-level counts, overall and per arm. The unit is
the PR: one PR can hold hundreds of pasted claims (DEVLOG Dec 9, stage B).

Run from the repository root: python study/run_verdicts.py
"""

from __future__ import annotations

import json
import sys
from collections import Counter
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from receipts import evidence
from receipts import verdicts as v

DATA = Path("data/study")
EVIDENCE = DATA / "evidence.jsonl"
JOBS = DATA / "jobs.jsonl"
OUT = DATA / "verdicts.jsonl"
ARMS = ("copilot", "devin", "cursor", "jules", "claude_code")


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    with path.open(encoding="utf-8") as f:
        return [json.loads(line) for line in f]


def load_jobs(rows: list[dict[str, Any]]) -> dict[str, v.Jobs]:
    """Job records by repository; stops if any wanted job is missing."""
    by_repo: dict[str, v.Jobs] = {}
    for j in read_jsonl(JOBS):
        by_repo.setdefault(j["repo"], {})[j["job_id"]] = j
    missing = [
        (r["repo"], i)
        for r in rows
        for i in evidence.jobs_wanted(r)
        if i not in by_repo.get(r["repo"], {})
    ]
    if missing:
        sys.exit(f"{len(missing)} job records missing, e.g. {missing[:3]}; run collect_jobs.py")
    return by_repo


def main() -> None:
    rows = [r for r in read_jsonl(EVIDENCE) if r["claims"]]
    jobs = load_jobs(rows)
    out_rows = []
    for r in rows:
        claim_vs = v.row_verdicts(r, jobs.get(r["repo"], {}))
        pr = v.pr_verdict(claim_vs)
        assert pr is not None
        out_rows.append(
            {
                **{k: r[k] for k in ("arm", "stratum", "url", "repo", "login")},
                "owner": r["repo"].split("/", 1)[0].lower(),
                "verdict": pr.verdict,
                "reason": pr.reason,
                "claims": [
                    {**{k: c[k] for k in ("text", "scope", "venue", "oid")}, **vars(cv)}
                    for c, cv in zip(r["claims"], claim_vs, strict=True)
                ],
            }
        )
    with OUT.open("w", encoding="utf-8") as f:
        for o in out_rows:
            f.write(json.dumps(o) + "\n")

    def show(label: str, rs: list[dict[str, Any]]) -> None:
        n = Counter(o["verdict"] for o in rs)
        print(
            f"{label:12s} PRs {len(rs):4d} | supported {n[v.SUPPORTED]:4d}"
            f" | contradicted {n[v.CONTRADICTED]:3d} | unverifiable {n[v.UNVERIFIABLE]:4d}"
        )

    show("all", out_rows)
    for arm in ARMS:
        show(arm, [o for o in out_rows if o["arm"] == arm])
    reasons = Counter(o["reason"] for o in out_rows if o["verdict"] == v.UNVERIFIABLE)
    print("unverifiable reasons:", dict(reasons.most_common()))


if __name__ == "__main__":
    main()
