from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

import pytest

from receipts import timing as t

T0 = datetime(2026, 11, 20, 12, 0, tzinfo=UTC)
CLAIM = "All tests pass."


def at(minutes: float) -> datetime:
    return T0 + timedelta(minutes=minutes)


def v(minutes: float, text: str | None) -> t.BodyVersion:
    return t.BodyVersion(at(minutes), text)


def c(oid: str, minutes: float) -> t.Commit:
    return t.Commit(oid, at(minutes))


def hist(
    versions: list[t.BodyVersion],
    commits: list[t.Commit],
    pushes: list[float] = (),  # type: ignore[assignment]
    body: str = CLAIM,
) -> t.History:
    return t.History(
        created_at=T0,
        body=body,
        versions=tuple(versions),
        commits=tuple(commits),
        force_pushes=tuple(t.ForcePush(at(m)) for m in pushes),
    )


# ------------------------------------------------------------ claim_time


def test_never_edited_uses_creation_time() -> None:
    h = hist([], [c("a", -10)])
    assert t.claim_time(h, CLAIM) == (T0, t.PINNED)


def test_claim_added_by_later_edit() -> None:
    h = hist(
        [v(0, "WIP"), v(30, "Done. All tests pass."), v(60, "Done. All tests pass. More.")], []
    )
    assert t.claim_time(h, CLAIM) == (at(30), t.PINNED)


def test_versions_in_any_order() -> None:
    h = hist([v(60, "x All tests pass."), v(0, "WIP"), v(30, "All tests pass.")], [])
    assert t.claim_time(h, CLAIM) == (at(30), t.PINNED)


def test_removed_then_readded_dates_from_readd() -> None:
    h = hist([v(0, CLAIM), v(10, "WIP"), v(20, CLAIM)], [])
    assert t.claim_time(h, CLAIM) == (at(20), t.PINNED)


def test_whitespace_and_case_insensitive() -> None:
    h = hist([v(0, "notes\n\nALL   tests\npass.")], [])
    assert t.claim_time(h, "all tests pass.") == (T0, t.PINNED)


def test_claim_missing_from_latest_version() -> None:
    h = hist([v(0, CLAIM), v(10, "rewritten")], [])
    assert t.claim_time(h, CLAIM) == (None, t.NOT_IN_HISTORY)


def test_empty_claim() -> None:
    assert t.claim_time(hist([], []), "  \n") == (None, t.NOT_IN_HISTORY)


def test_deleted_version_inside_run() -> None:
    h = hist([v(0, CLAIM), v(10, None), v(20, CLAIM)], [])
    assert t.claim_time(h, CLAIM) == (None, t.HISTORY_INCOMPLETE)


def test_deleted_version_just_before_run() -> None:
    h = hist([v(0, "WIP"), v(10, None), v(20, CLAIM)], [])
    assert t.claim_time(h, CLAIM) == (None, t.HISTORY_INCOMPLETE)


def test_deleted_version_well_before_run_is_harmless() -> None:
    h = hist([v(0, None), v(10, "WIP"), v(20, CLAIM)], [])
    assert t.claim_time(h, CLAIM) == (at(20), t.PINNED)


def test_original_version_missing_from_history() -> None:
    h = hist([v(30, CLAIM), v(40, CLAIM + " x")], [])
    assert t.claim_time(h, CLAIM) == (None, t.HISTORY_INCOMPLETE)


def test_original_within_slack_is_fine() -> None:
    h = hist([t.BodyVersion(T0 + timedelta(seconds=3), CLAIM)], [])
    assert t.claim_time(h, CLAIM)[1] == t.PINNED


# ----------------------------------------------------------- claim_commit


def test_pins_last_commit_before_claim() -> None:
    h = hist([v(0, "WIP"), v(30, CLAIM)], [c("a", -5), c("b", 20), c("c", 40)])
    got = t.claim_commit(h, CLAIM)
    assert got == t.ClaimCommit("b", at(30), t.PINNED)


def test_real_case_shape_later_commits_ignored() -> None:
    """The claim names a head; commits and edits after it must not move it."""
    h = hist(
        [v(0, "draft"), v(60, "CI at head f929 passes."), v(5000, "CI at head f929 passes. +")],
        [c("early", -1), c("f929", 50), c("late1", 4000), c("late2", 4990)],
        body="CI at head f929 passes. +",
    )
    assert t.claim_commit(h, "CI at head f929 passes.").oid == "f929"


def test_commit_exactly_at_claim_time_counts() -> None:
    h = hist([v(0, "WIP"), v(30, CLAIM)], [c("a", 30)])
    assert t.claim_commit(h, CLAIM).oid == "a"


def test_commit_shortly_after_claim_is_ambiguous() -> None:
    h = hist([v(0, "WIP"), v(30, CLAIM)], [c("a", 10), c("b", 31.5)])
    assert t.claim_commit(h, CLAIM) == t.ClaimCommit(None, at(30), t.NEAR_COMMIT)


def test_commit_at_window_edge_is_ambiguous() -> None:
    h = hist([v(0, "WIP"), v(30, CLAIM)], [c("a", 10), c("b", 32)])
    assert t.claim_commit(h, CLAIM).reason == t.NEAR_COMMIT


def test_commit_just_past_window_is_fine() -> None:
    h = hist([v(0, "WIP"), v(30, CLAIM)], [c("a", 10), c("b", 32.1)])
    assert t.claim_commit(h, CLAIM).oid == "a"


def test_force_push_after_claim() -> None:
    h = hist([v(0, "WIP"), v(30, CLAIM)], [c("a", 10)], pushes=[45])
    assert t.claim_commit(h, CLAIM).reason == t.FORCE_PUSHED


def test_force_push_before_claim_is_fine() -> None:
    h = hist([v(0, "WIP"), v(30, CLAIM)], [c("a", 10)], pushes=[5])
    assert t.claim_commit(h, CLAIM).oid == "a"


def test_no_commit_before_claim() -> None:
    h = hist([], [c("a", 10)])
    assert t.claim_commit(h, CLAIM) == t.ClaimCommit(None, T0, t.NO_COMMIT)


def test_no_commits_at_all() -> None:
    assert t.claim_commit(hist([], []), CLAIM).reason == t.NO_COMMIT


def test_out_of_order_commit_dates() -> None:
    # A rebased or cherry-picked commit dated before the claim sits after a
    # commit dated after it: branch order and dates disagree.
    h = hist([v(0, "WIP"), v(30, CLAIM)], [c("a", 10), c("b", 100), c("c", 20)])
    assert t.claim_commit(h, CLAIM).reason == t.OUT_OF_ORDER


def test_claim_not_found_propagates() -> None:
    h = hist([v(0, "nothing")], [c("a", -1)], body="nothing")
    assert t.claim_commit(h, CLAIM) == t.ClaimCommit(None, None, t.NOT_IN_HISTORY)


# ------------------------------------------------------------- fetching


class FakeAPI:
    def __init__(self, pages: dict[str, list[dict[str, Any]]]) -> None:
        self.pages = pages
        self.calls: list[tuple[str, str | None]] = []

    def graphql(self, query: str, variables: dict[str, Any]) -> dict[str, Any]:
        kind = "edits" if "userContentEdits" in query else "timeline"
        self.calls.append((kind, variables["c"]))
        return self.pages[kind].pop(0)


def edits_page(nodes: list[dict[str, Any]], cursor: str | None) -> dict[str, Any]:
    return {
        "repository": {
            "pullRequest": {
                "createdAt": "2026-11-20T12:00:00Z",
                "body": CLAIM,
                "userContentEdits": {
                    "pageInfo": {"hasNextPage": cursor is not None, "endCursor": cursor},
                    "nodes": nodes,
                },
            }
        }
    }


def timeline_page(
    nodes: list[dict[str, Any]], cursor: str | None, total: int = 2
) -> dict[str, Any]:
    return {
        "repository": {
            "pullRequest": {
                "commits": {"totalCount": total},
                "timelineItems": {
                    "pageInfo": {"hasNextPage": cursor is not None, "endCursor": cursor},
                    "nodes": nodes,
                },
            }
        }
    }


def commit_node(oid: str, when: str) -> dict[str, Any]:
    return {"__typename": "PullRequestCommit", "commit": {"oid": oid, "committedDate": when}}


def test_fetch_history_paginates_and_parses() -> None:
    api = FakeAPI(
        {
            "edits": [
                edits_page([{"editedAt": "2026-11-20T12:30:00Z", "diff": CLAIM}], "E1"),
                edits_page([{"editedAt": "2026-11-20T12:00:00Z", "diff": None}], None),
            ],
            "timeline": [
                timeline_page([commit_node("a", "2026-11-20T11:59:00Z")], "T1"),
                timeline_page(
                    [
                        {
                            "__typename": "HeadRefForcePushedEvent",
                            "createdAt": "2026-11-21T00:00:00Z",
                        },
                        {"__typename": "SomethingElse"},
                        commit_node("b", "2026-11-20T12:20:00Z"),
                    ],
                    None,
                ),
            ],
        }
    )
    h = t.fetch_history(api, "o", "r", 1)
    assert api.calls == [("edits", None), ("edits", "E1"), ("timeline", None), ("timeline", "T1")]
    assert h.created_at == T0
    assert h.body == CLAIM
    assert [x.text for x in h.versions] == [CLAIM, None]
    assert [x.oid for x in h.commits] == ["a", "b"]
    assert h.force_pushes == (t.ForcePush(datetime(2026, 11, 21, tzinfo=UTC)),)


def test_fetch_history_missing_pr() -> None:
    api = FakeAPI({"edits": [{"repository": {"pullRequest": None}}], "timeline": []})
    with pytest.raises(LookupError):
        t.fetch_history(api, "o", "r", 1)


def test_fetch_history_missing_repo() -> None:
    api = FakeAPI({"edits": [{"repository": None}], "timeline": []})
    with pytest.raises(LookupError):
        t.fetch_history(api, "o", "r", 1)


def test_fetch_history_page_limit(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(t, "MAX_PAGES", 2)
    api = FakeAPI({"edits": [edits_page([], "E"), edits_page([], "E")], "timeline": []})
    with pytest.raises(LookupError, match="page limit"):
        t.fetch_history(api, "o", "r", 1)


def test_fetch_history_incomplete_commit_list() -> None:
    api = FakeAPI(
        {
            "edits": [edits_page([], None)],
            "timeline": [
                timeline_page([commit_node("a", "2026-11-20T11:59:00Z")], None, total=300)
            ],
        }
    )
    with pytest.raises(LookupError, match="1 of 300 commits"):
        t.fetch_history(api, "o", "r", 1)
