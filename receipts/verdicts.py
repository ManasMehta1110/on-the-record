"""Verdicts for TESTS_PASS claims, from saved evidence (offline).

Every claim gets SUPPORTED, CONTRADICTED or UNVERIFIABLE with a reason, from
the CI recorded on the commit the claim describes (receipts.evidence) and the
Actions job records of that commit (run attempt and steps).

CONTRADICTED needs all of:
- the claim is pinned to a commit (timing.claim_commit);
- a check on that commit failed in a step that runs tests (checks.kind_of);
- the claim is about the suite or all tests: a claim about a subset ("the
  new tests pass") is not contradicted by some other test failing, and step
  names cannot say which tests failed;
- the failure is not explained by a re-run: GitHub keeps only the latest
  attempt of each check, so a failure is counted when it was the first
  attempt, or when it finished before the claim was written. A failure on a
  later attempt after the claim may follow a passing run nobody can see.

SUPPORTED needs a passing test on that commit: a successful check or status
whose name says tests, or an Actions job with a successful test step (job
names such as "build" or "check" often run the tests), and nothing that
could hide a test failure (a failed build, a failed check of unknown kind,
or checks still running).

Anything else is UNVERIFIABLE, with the reason kept. UNVERIFIABLE is always
reported on its own, never folded into either side.

A PR's verdict: CONTRADICTED if any claim is, else SUPPORTED if any claim
is, else UNVERIFIABLE with the first claim's reason.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any

from receipts import checks
from receipts import ci as ci_mod
from receipts import claims as claims_mod

SUPPORTED = "supported"
CONTRADICTED = "contradicted"
UNVERIFIABLE = "unverifiable"

TEST_FAILED = "test_failed_on_claimed_commit"
TEST_PASSED = "test_passed_on_claimed_commit"
NO_CI = "no_ci"
AWAITING = "awaiting_approval"
PENDING = "ci_pending"
SUBSET_FAILED = "subset_claim_tests_failed"
RERUN = "test_failed_on_rerun"
ATTEMPT_UNKNOWN = "test_failed_attempt_unknown"
BUILD_FAILED = "build_failed"
KIND_UNKNOWN = "failure_kind_unknown"
NO_TEST_PASS = "no_passing_test_seen"

Jobs = dict[int, dict[str, Any]]  # Actions job id -> {"run_attempt", "steps"}


@dataclass(frozen=True)
class Verdict:
    verdict: str
    reason: str


def _ts(s: str) -> datetime:
    return datetime.fromisoformat(s.replace("Z", "+00:00"))


def failed_checks(ci: dict[str, Any]) -> list[tuple[dict[str, Any], dict[str, Any]]]:
    """(check, failure) pairs. `checks.failures` lists failed checks in check
    order, then failed statuses; the names must line up."""
    failed = [
        c
        for c in ci["checks"]
        if c["status"] == "completed" and c["conclusion"] in ci_mod.FAILED_CONCLUSIONS
    ]
    pairs = list(zip(failed, ci["failures"][: len(failed)], strict=True))
    for c, f in pairs:
        if c["name"] != f["name"]:
            raise ValueError(f"failure {f['name']!r} does not match check {c['name']!r}")
    return pairs


def _counts_against(check: dict[str, Any], claim_time: datetime, jobs: Jobs) -> str | None:
    """Why a failed test check counts against the claim, or None if a
    re-run could explain it; ATTEMPT_UNKNOWN when nothing says."""
    done = check.get("completed_at")
    if done and _ts(done) <= claim_time:
        return TEST_FAILED  # the record already showed it when the claim was written
    job = jobs.get(check["id"]) if check.get("id") is not None else None
    attempt = job.get("run_attempt") if job else None
    if attempt == 1:
        return TEST_FAILED
    if isinstance(attempt, int) and attempt > 1:
        return None
    return ATTEMPT_UNKNOWN


def test_passed(ci: dict[str, Any], jobs: Jobs) -> bool:
    """A passing check, job step or status on the commit that runs tests."""
    for c in ci["checks"]:
        if c["status"] != "completed" or c["conclusion"] != "success":
            continue
        if checks.classify(c["name"]) == checks.TEST:
            return True
        job = jobs.get(c["id"]) if c.get("id") is not None else None
        for step in (job or {}).get("steps") or []:
            name = step.get("name") or ""
            if step.get("conclusion") == "success" and checks.classify(name) == checks.TEST:
                return True
    return any(
        s["state"] == "success" and checks.classify(s["context"]) == checks.TEST
        for s in ci["statuses"]
    )


def claim_verdict(claim: dict[str, Any], ci: dict[str, Any] | None, jobs: Jobs) -> Verdict:
    """The verdict for one claim; `ci` is the record for its pinned commit."""
    if claim["oid"] is None or claim["claim_time"] is None:
        return Verdict(UNVERIFIABLE, claim["reason"])
    if ci is None:
        raise ValueError(f"no CI record for pinned commit {claim['oid']}")
    state = ci["state"]
    if state == ci_mod.NO_CI:
        return Verdict(UNVERIFIABLE, NO_CI)
    if state == ci_mod.AWAITING:
        return Verdict(UNVERIFIABLE, AWAITING)
    pairs = failed_checks(ci)
    test_checks = [c for c, f in pairs if f["kind"] == checks.TEST]
    status_test_failed = any(f["kind"] == checks.TEST for f in ci["failures"][len(pairs) :])
    if test_checks or status_test_failed:
        if claim["scope"] == claims_mod.SUBSET:
            return Verdict(UNVERIFIABLE, SUBSET_FAILED)
        when = _ts(claim["claim_time"])
        why = [_counts_against(c, when, jobs) for c in test_checks]
        if TEST_FAILED in why:
            return Verdict(CONTRADICTED, TEST_FAILED)
        if status_test_failed or ATTEMPT_UNKNOWN in why:
            return Verdict(UNVERIFIABLE, ATTEMPT_UNKNOWN)  # statuses carry no attempt
        return Verdict(UNVERIFIABLE, RERUN)
    if state == ci_mod.PENDING:
        return Verdict(UNVERIFIABLE, PENDING)
    kinds = {f["kind"] for f in ci["failures"]}
    if checks.BUILD in kinds:
        return Verdict(UNVERIFIABLE, BUILD_FAILED)
    if checks.UNKNOWN in kinds:
        return Verdict(UNVERIFIABLE, KIND_UNKNOWN)
    if test_passed(ci, jobs):
        return Verdict(SUPPORTED, TEST_PASSED)
    return Verdict(UNVERIFIABLE, NO_TEST_PASS)


def pr_verdict(verdicts: list[Verdict]) -> Verdict | None:
    """CONTRADICTED if any claim is, else SUPPORTED if any is, else the first
    claim's UNVERIFIABLE reason; None for a PR without claims."""
    for wanted in (CONTRADICTED, SUPPORTED):
        for v in verdicts:
            if v.verdict == wanted:
                return v
    return verdicts[0] if verdicts else None


def row_verdicts(row: dict[str, Any], jobs: Jobs) -> list[Verdict]:
    """Verdicts for every claim of one evidence row, in order."""
    return [
        claim_verdict(c, row["ci"].get(c["oid"]) if c["oid"] else None, jobs) for c in row["claims"]
    ]
