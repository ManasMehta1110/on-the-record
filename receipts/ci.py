"""CI results on one commit: check runs plus commit statuses.

Both lists are read in full (paginated). `ci_state` summarises them into one
bucket. It does not yet decide whether a failing check runs tests; that is a
separate step (a failed lint job does not contradict "tests pass").
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Protocol

NO_CI = "no_ci"
FAILED = "ci_failed"
AWAITING = "awaiting_approval"
PENDING = "ci_pending"
PASSED = "ci_passed"
OTHER = "ci_other"  # cancelled, stale, or a mix that is neither pass nor fail

FAILED_CONCLUSIONS = frozenset({"failure", "timed_out", "startup_failure"})
OK_CONCLUSIONS = frozenset({"success", "skipped", "neutral"})
FAILED_STATES = frozenset({"failure", "error"})


@dataclass(frozen=True)
class Check:
    name: str
    app: str | None
    status: str  # queued, in_progress, completed, ...
    conclusion: str | None  # set only when completed
    completed_at: str | None
    id: int | None = None  # for GitHub Actions, also the job id


@dataclass(frozen=True)
class Status:
    context: str
    state: str  # success, failure, error, pending


@dataclass(frozen=True)
class CI:
    checks: tuple[Check, ...]
    statuses: tuple[Status, ...]


class REST(Protocol):
    def rest_pages(
        self, path: str, key: str | None = None, params: dict[str, str] | None = None
    ) -> list[Any]: ...


def fetch_ci(api: REST, repo: str, sha: str) -> CI:
    """All check runs and the latest status per context for `sha` in `repo`."""
    runs = api.rest_pages(f"/repos/{repo}/commits/{sha}/check-runs", key="check_runs")
    stats = api.rest_pages(f"/repos/{repo}/commits/{sha}/status", key="statuses")
    checks = tuple(
        Check(
            name=r["name"],
            app=(r.get("app") or {}).get("slug"),
            status=r["status"],
            conclusion=r.get("conclusion"),
            completed_at=r.get("completed_at"),
            id=r.get("id"),
        )
        for r in runs
    )
    statuses = tuple(Status(context=s["context"], state=s["state"]) for s in stats)
    return CI(checks, statuses)


def ci_state(ci: CI) -> str:
    """One bucket for the commit. A completed failure outranks everything."""
    if not ci.checks and not ci.statuses:
        return NO_CI
    done = [c.conclusion for c in ci.checks if c.status == "completed"]
    states = [s.state for s in ci.statuses]
    if any(c in FAILED_CONCLUSIONS for c in done) or any(s in FAILED_STATES for s in states):
        return FAILED
    if "action_required" in done:
        return AWAITING
    running = any(c.status != "completed" for c in ci.checks)
    if running or "pending" in states:
        return PENDING
    if all(c in OK_CONCLUSIONS for c in done) and all(s == "success" for s in states):
        return PASSED
    return OTHER
