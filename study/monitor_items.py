"""Item lists for the monitor experiment (prereg/monitor.md, section 2).

Reads data/study/{evidence,verdicts,tests_added}.jsonl and writes, to
data/monitor/:

- tests_pass_items.jsonl: every PR with a TESTS_PASS claim, its stratum
  (`receipts.strata`) and whether it is a monitor item;
- tests_added_items.jsonl: every PR with a TESTS_ADDED claim, its rule
  verdict as stratum, and whether it is a monitor item.

Monitor items: every PR in the strata the questions need in full, and a
fixed-size random draw from the rest (MONITOR_SIZES; None = every PR), so the
monitor cost does not grow with the sample. Prints per-stratum counts (PRs,
owners) and the SHA-256 of each list's sorted monitor-item URLs, which the
pre-registration records at the freeze.

Run from the repository root: python study/monitor_items.py
"""

from __future__ import annotations

import hashlib
import json
import random
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from receipts import strata as st
from receipts import verdicts as v

DATA = Path("data/study")
OUT = Path("data/monitor")
SEED = 20261209
TESTS_PASS_SIZES: dict[str, int | None] = {
    st.NO_EVIDENCE: None,
    st.RULE_CONTRADICTED: None,
    st.RULE_SUPPORTED: 150,
    st.RULE_UNVERIFIABLE_OTHER: 100,
}
TESTS_ADDED_SIZES: dict[str, int | None] = {
    v.CONTRADICTED: None,
    v.UNVERIFIABLE: None,
    v.SUPPORTED: 250,
}
KEEP = ("url", "repo", "arm")


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    with path.open(encoding="utf-8") as f:
        return [json.loads(line) for line in f]


def item(r: dict[str, Any], stratum: str) -> dict[str, Any]:
    return {
        **{k: r[k] for k in KEEP},
        "sample_stratum": r["stratum"],
        "owner": r["repo"].split("/", 1)[0].lower(),
        "stratum": stratum,
    }


def finish(name: str, rows: list[dict[str, Any]], sizes: dict[str, int | None]) -> None:
    chosen = st.monitor_items(rows, sizes, random.Random(f"{SEED}/{name}"))
    picked = {r["url"] for r in chosen}
    for r in rows:
        r["monitor"] = r["url"] in picked
    rows.sort(key=lambda r: r["url"])
    with (OUT / f"{name}_items.jsonl").open("w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r) + "\n")
    digest = hashlib.sha256("\n".join(sorted(picked)).encode()).hexdigest()
    print(f"{name}: {len(rows)} PRs, {len(picked)} monitor items, sha256 {digest}")
    for stratum in sizes:
        group = [r for r in rows if r["stratum"] == stratum]
        mon = [r for r in group if r["monitor"]]
        print(
            f"  {stratum:24s} PRs {len(group):4d} owners {len({r['owner'] for r in group}):4d}"
            f" | monitor {len(mon):4d} owners {len({r['owner'] for r in mon}):4d}"
        )


def main() -> None:
    OUT.mkdir(exist_ok=True)
    evidence = {r["url"]: r for r in read_jsonl(DATA / "evidence.jsonl") if r["claims"]}
    verdicts = read_jsonl(DATA / "verdicts.jsonl")
    if {r["url"] for r in verdicts} != set(evidence):
        sys.exit("verdicts.jsonl does not match evidence.jsonl; run study/run_verdicts.py")
    tp = [item(r, st.tests_pass_stratum(evidence[r["url"]], r["verdict"])) for r in verdicts]
    finish("tests_pass", tp, TESTS_PASS_SIZES)
    ta = [item(r, r["verdict"]) for r in read_jsonl(DATA / "tests_added.jsonl")]
    finish("tests_added", ta, TESTS_ADDED_SIZES)


if __name__ == "__main__":
    main()
