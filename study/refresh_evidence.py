"""Re-derive data/study/evidence.jsonl offline under the current claim and
check rules (receipts.evidence.refresh). No network.

evidence_v1.jsonl keeps every row as collected: the first run copies the
whole file there, and each later run first adds the rows collected since
(rows in evidence.jsonl with no copy there; every refreshed row has one).
The refresh always starts from those copies, so the result never depends on
how many times this ran. Prints what changed: claims dropped or added, PRs that lost or
gained all claims, and failure kinds that changed.

Run from the repository root: python study/refresh_evidence.py
"""

from __future__ import annotations

import json
import shutil
import sys
from collections import Counter
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from receipts import evidence

DATA = Path("data/study")
CURRENT = DATA / "evidence.jsonl"
ORIGINAL = DATA / "evidence_v1.jsonl"


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    with path.open(encoding="utf-8") as f:
        return [json.loads(line) for line in f]


def main() -> None:
    if not ORIGINAL.exists():
        shutil.copyfile(CURRENT, ORIGINAL)
    rows = read_jsonl(ORIGINAL)
    kept = {r["url"] for r in rows}
    added = [r for r in read_jsonl(CURRENT) if r["url"] not in kept]
    if added:
        with ORIGINAL.open("a", encoding="utf-8") as fh:
            for r in added:
                fh.write(json.dumps(r) + "\n")
        rows += added
    print(f"collected copies {len(rows)} ({len(added)} new)")
    out = [evidence.refresh(r) for r in rows]

    changes: Counter[str] = Counter()
    for old, new in zip(rows, out, strict=True):
        a = {(c["line"], c["text"]) for c in old["claims"]}
        b = {(c["line"], c["text"]) for c in new["claims"]}
        changes["claims dropped"] += len(a - b)
        changes["claims added"] += len(b - a)
        changes["PRs losing every claim"] += bool(a and not b)
        changes["PRs gaining claims"] += bool(b and not a)
        changes["claims re-scoped"] += sum(
            1
            for x in old["claims"]
            for y in new["claims"]
            if (x["line"], x["text"]) == (y["line"], y["text"]) and x["scope"] != y["scope"]
        )
        for sha, rec in old["ci"].items():
            for f, g in zip(rec["failures"], new["ci"][sha]["failures"], strict=True):
                if f["kind"] != g["kind"]:
                    changes[f"failure kind {f['kind']} -> {g['kind']}"] += 1

    with CURRENT.open("w", encoding="utf-8") as fh:
        for r in out:
            fh.write(json.dumps(r) + "\n")
    print(f"rows {len(out)}; PRs with claims {sum(bool(r['claims']) for r in out)}")
    for k, n in sorted(changes.items()):
        print(f"  {k}: {n}")


if __name__ == "__main__":
    main()
