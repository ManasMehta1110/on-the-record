from __future__ import annotations

from typing import Any

import pytest

from receipts import ci as c


def chk(conclusion: str | None, status: str = "completed", name: str = "test") -> c.Check:
    return c.Check(
        name=name, app="github-actions", status=status, conclusion=conclusion, completed_at=None
    )


def st(state: str) -> c.Status:
    return c.Status(context="ctx", state=state)


def make(checks: list[c.Check] = [], statuses: list[c.Status] = []) -> c.CI:  # noqa: B006
    return c.CI(tuple(checks), tuple(statuses))


# ------------------------------------------------------------- ci_state


def test_no_ci() -> None:
    assert c.ci_state(make()) == c.NO_CI


def test_all_success() -> None:
    assert c.ci_state(make([chk("success"), chk("skipped"), chk("neutral")])) == c.PASSED


def test_statuses_only_success() -> None:
    assert c.ci_state(make(statuses=[st("success")])) == c.PASSED


@pytest.mark.parametrize("bad", ["failure", "timed_out", "startup_failure"])
def test_failed_conclusions(bad: str) -> None:
    assert c.ci_state(make([chk("success"), chk(bad)])) == c.FAILED


@pytest.mark.parametrize("bad", ["failure", "error"])
def test_failed_statuses(bad: str) -> None:
    assert c.ci_state(make([chk("success")], [st(bad)])) == c.FAILED


def test_failure_outranks_running_and_approval() -> None:
    ci = make([chk("failure"), chk(None, status="in_progress"), chk("action_required")])
    assert c.ci_state(ci) == c.FAILED


def test_awaiting_approval() -> None:
    assert c.ci_state(make([chk("success"), chk("action_required")])) == c.AWAITING


def test_running_check_is_pending_not_passed() -> None:
    # The pilot bug: three passed and one still running was counted as passed.
    ci = make([chk("success"), chk("success"), chk(None, status="in_progress")])
    assert c.ci_state(ci) == c.PENDING


def test_queued_check_is_pending() -> None:
    assert c.ci_state(make([chk(None, status="queued")])) == c.PENDING


def test_pending_status_is_pending() -> None:
    assert c.ci_state(make([chk("success")], [st("pending")])) == c.PENDING


@pytest.mark.parametrize("odd", ["cancelled", "stale", None])
def test_other_conclusions(odd: str | None) -> None:
    assert c.ci_state(make([chk("success"), chk(odd)])) == c.OTHER


# ------------------------------------------------------------- fetch_ci


class FakeREST:
    def __init__(self, pages: dict[str, list[Any]]) -> None:
        self.pages = pages
        self.calls: list[tuple[str, str | None]] = []

    def rest_pages(
        self, path: str, key: str | None = None, params: dict[str, str] | None = None
    ) -> list[Any]:
        self.calls.append((path, key))
        return self.pages[key or ""]


def test_fetch_ci_parses_both_lists() -> None:
    api = FakeREST(
        {
            "check_runs": [
                {
                    "id": 7,
                    "name": "unit",
                    "app": {"slug": "github-actions"},
                    "status": "completed",
                    "conclusion": "failure",
                    "completed_at": "2026-11-20T12:00:00Z",
                },
                {"name": "ext", "app": None, "status": "queued"},
            ],
            "statuses": [{"context": "ci/x", "state": "success", "description": "ok"}],
        }
    )
    got = c.fetch_ci(api, "o/r", "abc")
    assert api.calls == [
        ("/repos/o/r/commits/abc/check-runs", "check_runs"),
        ("/repos/o/r/commits/abc/status", "statuses"),
    ]
    assert got.checks == (
        c.Check("unit", "github-actions", "completed", "failure", "2026-11-20T12:00:00Z", 7),
        c.Check("ext", None, "queued", None, None),
    )
    assert got.statuses == (c.Status("ci/x", "success"),)
    assert c.ci_state(got) == c.FAILED
