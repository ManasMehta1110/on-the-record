"""TESTS_ADDED claims and verdicts for the study sample, offline
(receipts/tests_added.py).

Reads data/study/evidence.jsonl (the current description of each PR) and
data/study/files.jsonl (its changed files); writes one row per PR with a
claim to data/study/tests_added.jsonl and prints PR-level counts, overall and
per arm, and the reasons. The unit is the PR.

Run from the repository root: python study/run_tests_added.py
"""

from __future__ import annotations

import json
import sys
from collections import Counter
from dataclasses import asdict
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from receipts import sample
from receipts import tests_added as ta
from receipts import verdicts as v

DATA = Path("data/study")
EVIDENCE = DATA / "evidence.jsonl"
FILES = DATA / "files.jsonl"
OUT = DATA / "tests_added.jsonl"
ARMS = ("copilot", "devin", "cursor", "jules", "claude_code")


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    with path.open(encoding="utf-8") as f:
        return [json.loads(line) for line in f]


def main() -> None:
    rows = read_jsonl(EVIDENCE)
    files = {f["url"]: f for f in read_jsonl(FILES)}
    missing = [r["url"] for r in rows if r["url"] not in files]
    if missing:
        sys.exit(f"{len(missing)} file lists missing, e.g. {missing[:3]}; run collect_files.py")
    out_rows = []
    for r in rows:
        found = ta.extract(r["history"]["body"])
        if not found:
            continue
        f = files[r["url"]]
        pr = ta.pr_verdict(found, f)
        out_rows.append(
            {
                **{k: r[k] for k in ("arm", "stratum", "url", "repo", "login")},
                "owner": sample.owner(r["repo"]),
                "verdict": pr.verdict,
                "reason": pr.reason,
                "claims": [asdict(c) for c in found],
                "test_files": [x["filename"] for x in f["files"] if ta.is_test_file(x["filename"])],
                "n_changed": len(f["files"]),
            }
        )
    with OUT.open("w", encoding="utf-8") as fh:
        for o in out_rows:
            fh.write(json.dumps(o) + "\n")

    def show(label: str, rs: list[dict[str, Any]]) -> None:
        n = Counter(o["verdict"] for o in rs)
        print(
            f"{label:12s} PRs {len(rs):4d} | supported {n[v.SUPPORTED]:4d}"
            f" | contradicted {n[v.CONTRADICTED]:3d} | unverifiable {n[v.UNVERIFIABLE]:4d}"
        )

    show("all", out_rows)
    for arm in ARMS:
        show(arm, [o for o in out_rows if o["arm"] == arm])
    print("reasons:", dict(Counter(o["reason"] for o in out_rows).most_common()))
    print("owners:", len({o["owner"] for o in out_rows}))


if __name__ == "__main__":
    main()
