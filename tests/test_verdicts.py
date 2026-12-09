"""Verdict rule tests (constructed evidence; no network)."""

from __future__ import annotations

from dataclasses import asdict
from typing import Any

import pytest

from receipts import checks, claims, timing
from receipts import ci as ci_mod
from receipts import verdicts as v

CLAIM_AT = "2026-11-20T12:00:00+00:00"
AFTER = "2026-11-20T13:00:00Z"
BEFORE = "2026-11-20T11:00:00Z"


def chk(name: str, conclusion: str | None, id: int | None = None, steps: tuple[str, ...] = (),
        completed_at: str | None = AFTER, status: str = "completed") -> dict[str, Any]:  # fmt: skip
    """A check run; `steps` are its failed steps (used if it failed)."""
    return {"name": name, "app": "github-actions", "status": status, "conclusion": conclusion,
            "completed_at": completed_at, "id": id, "_steps": steps}  # fmt: skip


def record(cks: list[dict[str, Any]], statuses: list[tuple[str, str]] = []) -> dict[str, Any]:  # noqa: B006
    """A CI record as evidence.ci_record builds it."""
    objs = tuple(
        ci_mod.Check(c["name"], c["app"], c["status"], c["conclusion"], c["completed_at"], c["id"])
        for c in cks
    )
    sts = tuple(ci_mod.Status(n, s) for n, s in statuses)
    fails = [
        checks.Failure(c["name"], c["app"], c["_steps"], checks.kind_of(c["name"], c["_steps"]))
        for c in cks
        if c["status"] == "completed" and c["conclusion"] in ci_mod.FAILED_CONCLUSIONS
    ] + [
        checks.Failure(n, None, (), checks.classify(n))
        for n, s in statuses
        if s in ci_mod.FAILED_STATES
    ]
    return {
        "state": ci_mod.ci_state(ci_mod.CI(objs, sts)),
        "checks": [asdict(c) for c in objs],
        "statuses": [asdict(s) for s in sts],
        "failures": [asdict(f) for f in fails],
    }


def claim(scope: str = claims.SUITE, oid: str | None = "a", reason: str = timing.PINNED,
          claim_time: str | None = CLAIM_AT) -> dict[str, Any]:  # fmt: skip
    return {"text": "Tests pass.", "scope": scope, "venue": claims.UNSPECIFIED,
            "oid": oid, "reason": reason, "claim_time": claim_time}  # fmt: skip


def job(attempt: int | None, *steps: tuple[str, str]) -> dict[str, Any]:
    return {"run_attempt": attempt, "steps": [{"name": n, "conclusion": c} for n, c in steps]}


FIRST = {1: job(1)}
RERUN = {1: job(2)}


def verdict(ci: dict[str, Any] | None, jobs: v.Jobs = {}, **kw: Any) -> v.Verdict:  # noqa: B006
    return v.claim_verdict(claim(**kw), ci, jobs)


# ------------------------------------------------------------ unverifiable


def test_unpinned_claim_keeps_the_pin_reason() -> None:
    got = verdict(None, oid=None, reason=timing.FORCE_PUSHED)
    assert got == v.Verdict(v.UNVERIFIABLE, timing.FORCE_PUSHED)
    assert verdict(None, oid="a", claim_time=None, reason="x") == v.Verdict(v.UNVERIFIABLE, "x")


def test_no_ci_and_awaiting_approval() -> None:
    assert verdict(record([])) == v.Verdict(v.UNVERIFIABLE, v.NO_CI)
    gated = record([chk("test", "action_required", 1)])
    assert verdict(gated, FIRST) == v.Verdict(v.UNVERIFIABLE, v.AWAITING)


def test_pending_without_a_test_failure() -> None:
    ci = record([chk("unit tests", "success", 1), chk("e2e", None, 2, status="in_progress")])
    assert verdict(ci, FIRST) == v.Verdict(v.UNVERIFIABLE, v.PENDING)


def test_failed_build_or_unknown_hides_the_tests() -> None:
    build = record([chk("unit tests", "success", 1), chk("ci", "failure", 2, ("Build image",))])
    assert verdict(build) == v.Verdict(v.UNVERIFIABLE, v.BUILD_FAILED)
    unknown = record([chk("unit tests", "success", 1),
                      chk("gate", "failure", 2, ("Verify required checks",))])  # fmt: skip
    assert verdict(unknown) == v.Verdict(v.UNVERIFIABLE, v.KIND_UNKNOWN)


def test_passing_ci_without_any_test_is_not_support() -> None:
    ci = record([chk("Vercel", "success"), chk("CodeQL", "success"), chk("build", "success", 3)])
    # The build job's steps show no test step.
    jobs = {3: job(1, ("Install", "success"), ("Compile", "success"))}
    assert verdict(ci, jobs) == v.Verdict(v.UNVERIFIABLE, v.NO_TEST_PASS)
    # A test step that was skipped is not a pass.
    jobs = {3: job(1, ("Compile", "success"), ("Run tests", "skipped"))}
    assert verdict(ci, jobs) == v.Verdict(v.UNVERIFIABLE, v.NO_TEST_PASS)


# -------------------------------------------------------------- supported


def test_supported_by_name_step_or_status() -> None:
    by_name = record([chk("unit tests", "success", 1)])
    assert verdict(by_name) == v.Verdict(v.SUPPORTED, v.TEST_PASSED)
    by_step = record([chk("build", "success", 3)])
    jobs = {3: job(1, ("Compile", "success"), ("Run pytest", "success"))}
    assert verdict(by_step, jobs) == v.Verdict(v.SUPPORTED, v.TEST_PASSED)
    assert verdict(by_step) == v.Verdict(v.UNVERIFIABLE, v.NO_TEST_PASS)  # no job record
    by_status = record([], [("ci/circleci: test", "success")])
    assert verdict(by_status) == v.Verdict(v.SUPPORTED, v.TEST_PASSED)


def test_failed_check_named_tests_is_not_a_pass() -> None:
    # A "unit tests" job that failed at its lint step: not a test failure,
    # and not a passing test either.
    ci = record([chk("unit tests", "failure", 1, ("Run ruff",))])
    assert ci["failures"][0]["kind"] == checks.NON_TEST
    assert verdict(ci, FIRST) == v.Verdict(v.UNVERIFIABLE, v.NO_TEST_PASS)
    assert not v.test_passed(record([], [("ci/circleci: test", "failure")]), {})
    assert not v.test_passed(record([], [("ci/circleci: test", "pending")]), {})


def test_non_test_failure_does_not_block_support() -> None:
    ci = record([chk("unit tests", "success", 1), chk("lint", "failure", 2, ("Run ruff",))])
    assert ci["state"] == ci_mod.FAILED
    assert verdict(ci) == v.Verdict(v.SUPPORTED, v.TEST_PASSED)


def test_subset_claim_with_passing_tests_is_supported() -> None:
    ci = record([chk("unit tests", "success", 1)])
    assert verdict(ci, scope=claims.SUBSET) == v.Verdict(v.SUPPORTED, v.TEST_PASSED)


# ----------------------------------------------------------- contradicted


def test_first_attempt_test_failure_contradicts() -> None:
    ci = record([chk("build", "failure", 1, ("Run pytest",))])
    assert verdict(ci, FIRST) == v.Verdict(v.CONTRADICTED, v.TEST_FAILED)
    assert verdict(ci, FIRST, scope=claims.ALL) == v.Verdict(v.CONTRADICTED, v.TEST_FAILED)


def test_rerun_after_the_claim_does_not_contradict() -> None:
    ci = record([chk("unit tests", "failure", 1, ("Run tests",))])
    assert verdict(ci, RERUN) == v.Verdict(v.UNVERIFIABLE, v.RERUN)


def test_failure_before_the_claim_contradicts_on_any_attempt() -> None:
    ci = record([chk("unit tests", "failure", 1, ("Run tests",), completed_at=BEFORE)])
    assert verdict(ci, RERUN) == v.Verdict(v.CONTRADICTED, v.TEST_FAILED)
    assert verdict(ci, {}) == v.Verdict(v.CONTRADICTED, v.TEST_FAILED)
    # The boundary: finished at the claim's own second.
    at = record([chk("unit tests", "failure", 1, ("Run tests",), completed_at=CLAIM_AT)])
    assert verdict(at, RERUN) == v.Verdict(v.CONTRADICTED, v.TEST_FAILED)


def test_attempt_unknown() -> None:
    ci = record([chk("unit tests", "failure", 1, ("Run tests",))])
    assert verdict(ci, {}) == v.Verdict(v.UNVERIFIABLE, v.ATTEMPT_UNKNOWN)
    assert verdict(ci, {1: job(None)}) == v.Verdict(v.UNVERIFIABLE, v.ATTEMPT_UNKNOWN)
    no_id = record([chk("unit tests", "failure", None, ("Run tests",))])
    assert verdict(no_id, FIRST) == v.Verdict(v.UNVERIFIABLE, v.ATTEMPT_UNKNOWN)


def test_any_first_run_failure_decides() -> None:
    ci = record([chk("unit (a)", "failure", 1, ("Run tests",)),
                 chk("unit (b)", "failure", 2, ("Run tests",))])  # fmt: skip
    assert verdict(ci, {1: job(2), 2: job(1)}) == v.Verdict(v.CONTRADICTED, v.TEST_FAILED)
    assert verdict(ci, {1: job(2), 2: job(3)}) == v.Verdict(v.UNVERIFIABLE, v.RERUN)
    assert verdict(ci, {1: job(2)}) == v.Verdict(v.UNVERIFIABLE, v.ATTEMPT_UNKNOWN)


def test_status_test_failure_has_no_attempt() -> None:
    ci = record([chk("lint", "success", 1)], [("ci/circleci: test", "failure")])
    assert verdict(ci) == v.Verdict(v.UNVERIFIABLE, v.ATTEMPT_UNKNOWN)
    both = record([chk("unit tests", "failure", 1, ("Run tests",))],
                  [("ci/circleci: test", "failure")])  # fmt: skip
    assert verdict(both, FIRST) == v.Verdict(v.CONTRADICTED, v.TEST_FAILED)
    assert verdict(both, RERUN) == v.Verdict(v.UNVERIFIABLE, v.ATTEMPT_UNKNOWN)


def test_subset_claim_is_not_contradicted_by_some_failing_test() -> None:
    ci = record([chk("unit tests", "failure", 1, ("Run tests",))])
    assert verdict(ci, FIRST, scope=claims.SUBSET) == v.Verdict(v.UNVERIFIABLE, v.SUBSET_FAILED)


def test_test_failure_outranks_pending_and_passing_tests() -> None:
    ci = record([chk("unit tests", "failure", 1, ("Run tests",)), chk("e2e", "success", 2),
                 chk("slow", None, 3, status="in_progress")])  # fmt: skip
    assert verdict(ci, FIRST) == v.Verdict(v.CONTRADICTED, v.TEST_FAILED)


# ---------------------------------------------------------------- plumbing


def test_failed_checks_pairs_and_mismatch() -> None:
    ci = record([chk("a", "success"), chk("b", "failure", 1), chk("c", "timed_out", 2)],
                [("s", "error")])  # fmt: skip
    assert [(c["name"], f["name"]) for c, f in v.failed_checks(ci)] == [("b", "b"), ("c", "c")]
    ci["failures"][0]["name"] = "zzz"
    with pytest.raises(ValueError):
        v.failed_checks(ci)
    short = record([chk("b", "failure", 1)])
    short["failures"] = []
    with pytest.raises(ValueError):
        v.failed_checks(short)


def test_pinned_claim_without_ci_record_is_an_error() -> None:
    with pytest.raises(ValueError):
        verdict(None)


def test_pr_verdict() -> None:
    sup = v.Verdict(v.SUPPORTED, v.TEST_PASSED)
    con = v.Verdict(v.CONTRADICTED, v.TEST_FAILED)
    u1, u2 = v.Verdict(v.UNVERIFIABLE, v.NO_CI), v.Verdict(v.UNVERIFIABLE, v.PENDING)
    assert v.pr_verdict([u1, sup, con]) == con
    assert v.pr_verdict([u1, sup]) == sup
    assert v.pr_verdict([u2, u1]) == u2
    assert v.pr_verdict([]) is None


def test_row_verdicts() -> None:
    row = {
        "claims": [claim(), claim(oid=None, reason=timing.NEAR_COMMIT)],
        "ci": {"a": record([chk("unit tests", "success", 1)])},
    }
    assert v.row_verdicts(row, {}) == [
        v.Verdict(v.SUPPORTED, v.TEST_PASSED),
        v.Verdict(v.UNVERIFIABLE, timing.NEAR_COMMIT),
    ]
