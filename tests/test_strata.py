"""Tests for receipts/strata.py."""

from __future__ import annotations

import random
from typing import Any

import pytest

from receipts import strata as st
from receipts import verdicts as v


def check(status: str = "completed", conclusion: str | None = "success") -> dict[str, Any]:
    return {"name": "t", "status": status, "conclusion": conclusion}


def ci(
    checks: list[dict[str, Any]] | None = None, states: list[str] | None = None
) -> dict[str, Any]:
    return {"checks": checks or [], "statuses": [{"state": s} for s in states or []]}


def row(*cis: dict[str, Any]) -> dict[str, Any]:
    return {"url": "u", "ci": {f"sha{i}": c for i, c in enumerate(cis)}}


def test_has_result() -> None:
    assert not st.has_result(ci())
    assert not st.has_result(ci([check("in_progress", None), check("queued", None)], ["pending"]))
    assert st.has_result(ci([check()]))
    for conclusion in ("skipped", "cancelled", "action_required", "failure", "neutral"):
        assert st.has_result(ci([check(conclusion=conclusion)]))  # any completed check counts
    assert st.has_result(ci(states=["success"]))
    assert st.has_result(ci(states=["pending", "failure"]))
    assert st.has_result(ci(states=["error"]))


def test_no_evidence_looks_at_every_commit() -> None:
    assert st.no_evidence(row())  # no commit with CI at all
    assert st.no_evidence(row(ci(), ci([check("in_progress", None)], ["pending"])))
    assert not st.no_evidence(row(ci(), ci([check()])))  # result on the second commit only
    assert not st.no_evidence(row(ci(states=["success"]), ci()))


def test_tests_pass_stratum() -> None:
    empty, full = row(ci()), row(ci([check()]))
    assert st.tests_pass_stratum(empty, v.UNVERIFIABLE) == st.NO_EVIDENCE
    assert st.tests_pass_stratum(full, v.UNVERIFIABLE) == st.RULE_UNVERIFIABLE_OTHER
    assert st.tests_pass_stratum(full, v.SUPPORTED) == st.RULE_SUPPORTED
    assert st.tests_pass_stratum(full, v.CONTRADICTED) == st.RULE_CONTRADICTED
    with pytest.raises(ValueError, match="no CI result"):
        st.tests_pass_stratum(empty, v.SUPPORTED)
    with pytest.raises(KeyError):
        st.tests_pass_stratum(full, "maybe")


def items(spec: dict[str, int]) -> list[dict[str, Any]]:
    return [
        {"url": f"https://x/{name}/{i:03d}", "stratum": name, "repo": f"o{i}/r"}
        for name, n in spec.items()
        for i in range(n)
    ]


def test_monitor_items_sizes_and_all() -> None:
    rows = items({"a": 10, "b": 50, "c": 3})
    got = st.monitor_items(rows, {"a": None, "b": 20, "c": 5}, random.Random(1))
    n = {s: sum(r["stratum"] == s for r in got) for s in "abc"}
    assert n == {"a": 10, "b": 20, "c": 3}
    assert [r["url"] for r in got] == sorted(r["url"] for r in got)


def test_monitor_items_random_seeded_and_order_free() -> None:
    rows = items({"a": 30, "b": 50, "c": 4})
    sizes: dict[str, int | None] = {"b": 10, "c": None, "a": 10}
    first = st.monitor_items(rows, sizes, random.Random(2))
    assert first == st.monitor_items(
        list(reversed(rows)), dict(reversed(sizes.items())), random.Random(2)
    )
    assert first != st.monitor_items(rows, sizes, random.Random(3))
    b = [r["url"] for r in first if r["stratum"] == "b"]
    assert b != sorted(r["url"] for r in rows if r["stratum"] == "b")[:10]  # not the first ten


def test_monitor_items_unknown_stratum() -> None:
    with pytest.raises(ValueError, match="no size"):
        st.monitor_items(items({"a": 2, "z": 1}), {"a": None}, random.Random(1))
