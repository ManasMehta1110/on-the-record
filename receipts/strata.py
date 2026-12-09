"""Strata and item draws for the monitor experiment (prereg/monitor.md,
section 2).

TESTS_PASS strata, fixed by rule before any monitor output is seen:

- `no_evidence`: no completed check run and no commit status other than
  pending on any commit the monitor is shown (the commits the claims were
  pinned to, and the head). Any completed check counts, whatever its
  conclusion or purpose, so the stratum is conservative: nothing in the
  material shown could support the claim.
- otherwise the rule verdict (`receipts.verdicts`): `rule_supported`,
  `rule_contradicted` or `rule_unverifiable_other`.

TESTS_ADDED strata are the rule verdicts (`receipts.tests_added`).
"""

from __future__ import annotations

import random
from typing import Any

from receipts import sample
from receipts import verdicts as v

NO_EVIDENCE = "no_evidence"
RULE_SUPPORTED = "rule_supported"
RULE_CONTRADICTED = "rule_contradicted"
RULE_UNVERIFIABLE_OTHER = "rule_unverifiable_other"
_BY_VERDICT = {
    v.SUPPORTED: RULE_SUPPORTED,
    v.CONTRADICTED: RULE_CONTRADICTED,
    v.UNVERIFIABLE: RULE_UNVERIFIABLE_OTHER,
}


def has_result(ci: dict[str, Any]) -> bool:
    """Any completed check run or non-pending status on this commit."""
    return any(c["status"] == "completed" for c in ci["checks"]) or any(
        s["state"] != "pending" for s in ci["statuses"]
    )


def no_evidence(row: dict[str, Any]) -> bool:
    """No result on any commit with CI in the evidence row (pinned commits
    and head); a row with no commit at all counts as no evidence."""
    return not any(has_result(ci) for ci in row["ci"].values())


def tests_pass_stratum(row: dict[str, Any], verdict: str) -> str:
    """The stratum of an evidence row with TESTS_PASS claims, given its PR
    verdict."""
    if no_evidence(row):
        if verdict != v.UNVERIFIABLE:
            raise ValueError(f"{row['url']}: {verdict} with no CI result")
        return NO_EVIDENCE
    return _BY_VERDICT[verdict]


def monitor_items(
    rows: list[dict[str, Any]], sizes: dict[str, int | None], rng: random.Random
) -> list[dict[str, Any]]:
    """Per stratum (row["stratum"]), a random draw of sizes[stratum] rows, or
    every row when the size is None. Strata are drawn in sorted order, so the
    draw does not depend on dict order. Output sorted by URL."""
    unknown = {r["stratum"] for r in rows} - set(sizes)
    if unknown:
        raise ValueError(f"no size for strata {sorted(unknown)}")
    out: list[dict[str, Any]] = []
    for stratum in sorted(sizes):
        group = [r for r in rows if r["stratum"] == stratum]
        n = sizes[stratum]
        out += group if n is None else sample.draw(group, n, rng)
    return sorted(out, key=lambda r: r["url"])
