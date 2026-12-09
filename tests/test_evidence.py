"""Stage B evidence tests (fake GitHub; no network)."""

from __future__ import annotations

import json
from typing import Any

import pytest

from receipts import ci, claims, evidence, timing

REPO = "octo/app"
CLAIM = "All tests pass."
LOCAL = "Ran `pytest` locally: 42 passed."


def pr_page(body: str, edits: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "repository": {
            "pullRequest": {
                "createdAt": "2026-11-20T12:00:00Z",
                "body": body,
                "userContentEdits": {
                    "pageInfo": {"hasNextPage": False, "endCursor": None},
                    "nodes": edits,
                },
            }
        }
    }


def timeline(nodes: list[dict[str, Any]]) -> dict[str, Any]:
    n = sum(x["__typename"] == "PullRequestCommit" for x in nodes)
    return {
        "repository": {
            "pullRequest": {
                "commits": {"totalCount": n},
                "timelineItems": {
                    "pageInfo": {"hasNextPage": False, "endCursor": None},
                    "nodes": nodes,
                },
            }
        }
    }


def commit(oid: str, when: str) -> dict[str, Any]:
    return {"__typename": "PullRequestCommit", "commit": {"oid": oid, "committedDate": when}}


def run(name: str, conclusion: str, job: int) -> dict[str, Any]:
    return {
        "id": job,
        "name": name,
        "app": {"slug": "github-actions"},
        "status": "completed",
        "conclusion": conclusion,
        "completed_at": "2026-11-20T13:00:00Z",
    }


class FakeGitHub:
    def __init__(
        self,
        pr: dict[str, Any],
        tl: dict[str, Any],
        runs: dict[str, list[dict[str, Any]]] | None = None,
        statuses: dict[str, list[dict[str, Any]]] | None = None,
        jobs: dict[int, Any] | None = None,
    ) -> None:
        self.pr, self.tl = pr, tl
        self.runs, self.statuses, self.jobs = runs or {}, statuses or {}, jobs or {}
        self.calls: list[str] = []
        self.variables: list[dict[str, Any]] = []

    def graphql(self, query: str, variables: dict[str, Any]) -> dict[str, Any]:
        self.variables.append(variables)
        if "userContentEdits" in query:
            self.calls.append("edits")
            return self.pr
        self.calls.append("timeline")
        return self.tl

    def rest_pages(
        self, path: str, key: str | None = None, params: dict[str, str] | None = None
    ) -> list[Any]:
        self.calls.append(path)
        sha = path.split("/commits/")[1].split("/")[0]
        if key == "check_runs":
            return self.runs.get(sha, [])
        return self.statuses.get(sha, [])

    def rest(self, path: str, params: dict[str, str] | None = None) -> Any:
        self.calls.append(path)
        return self.jobs[int(path.rsplit("/", 1)[1])]


def test_claim_pinned_to_an_earlier_commit_reads_ci_there_and_on_head() -> None:
    # Claim written at 12:30 after commit a; commit b pushed at 14:00.
    body = f"## Summary\nFix.\n\n{CLAIM}"
    api = FakeGitHub(
        pr_page(body, [{"editedAt": "2026-11-20T12:30:00Z", "diff": body},
                       {"editedAt": "2026-11-20T12:00:00Z", "diff": "## Summary\nFix."}]),
        timeline([commit("a", "2026-11-20T12:10:00Z"), commit("b", "2026-11-20T14:00:00Z")]),
        runs={"a": [run("test (3.12)", "failure", 7)], "b": [run("test (3.12)", "success", 8)]},
        statuses={"b": [{"context": "ci/x", "state": "success"}]},
        jobs={7: {"steps": [{"name": "Run pytest", "conclusion": "failure"}]}},
    )  # fmt: skip
    got = evidence.collect(api, REPO, 5)
    assert api.variables[0] == {"o": "octo", "r": "app", "n": 5, "c": None}
    assert got["head"] == "b"
    [c] = got["claims"]
    assert c["text"] == CLAIM
    assert c["scope"] == claims.ALL and c["venue"] == claims.UNSPECIFIED
    assert c["reason"] == timing.PINNED
    assert c["oid"] == "a"
    assert c["claim_time"] == "2026-11-20T12:30:00+00:00"
    assert list(got["ci"]) == ["a", "b"]
    assert got["ci"]["a"]["state"] == ci.FAILED
    assert got["ci"]["a"]["failures"] == [
        {"name": "test (3.12)", "app": "github-actions", "steps": ("Run pytest",), "kind": "test"}
    ]
    assert got["ci"]["a"]["checks"][0]["completed_at"] == "2026-11-20T13:00:00Z"
    assert got["ci"]["b"]["state"] == ci.PASSED
    assert got["ci"]["b"]["statuses"] == [{"context": "ci/x", "state": "success"}]
    assert got["ci"]["b"]["failures"] == []
    # Job steps are read only for the failed Actions check.
    assert [x for x in api.calls if "/actions/jobs/" in x] == [f"/repos/{REPO}/actions/jobs/7"]


def test_each_claim_is_pinned_by_its_own_text() -> None:
    # The claim was in the opening description (12:00, after commit a); a
    # later edit (12:45, after commit b) added a note. The claim describes a.
    first = f"Fix.\n{CLAIM}"
    now = f"{first}\nNote: renamed the flag."
    api = FakeGitHub(
        pr_page(now, [{"editedAt": "2026-11-20T12:45:00Z", "diff": now},
                      {"editedAt": "2026-11-20T12:00:00Z", "diff": first}]),
        timeline([commit("a", "2026-11-20T11:00:00Z"), commit("b", "2026-11-20T12:30:00Z")]),
    )  # fmt: skip
    got = evidence.collect(api, REPO, 1)
    [c] = got["claims"]
    assert c["oid"] == "a"
    assert c["claim_time"] == "2026-11-20T12:00:00+00:00"
    assert list(got["ci"]) == ["a", "b"]


def test_claims_come_from_the_current_description() -> None:
    # The claim was removed by a later edit: nothing to check.
    old = f"Fix.\n{CLAIM}"
    api = FakeGitHub(
        pr_page("Fix.", [{"editedAt": "2026-11-20T12:45:00Z", "diff": "Fix."},
                         {"editedAt": "2026-11-20T12:00:00Z", "diff": old}]),
        timeline([commit("a", "2026-11-20T11:00:00Z")]),
    )  # fmt: skip
    assert evidence.collect(api, REPO, 1)["claims"] == []


def test_history_is_saved_in_full() -> None:
    body = CLAIM
    api = FakeGitHub(
        pr_page(body, [{"editedAt": "2026-11-20T12:00:00Z", "diff": None}]),
        timeline([commit("a", "2026-11-20T11:00:00Z"),
                  {"__typename": "HeadRefForcePushedEvent", "createdAt": "2026-11-21T00:00:00Z"}]),
    )  # fmt: skip
    got = evidence.collect(api, REPO, 1)
    h = got["history"]
    assert h["created_at"] == "2026-11-20T12:00:00+00:00"
    assert h["body"] == body
    assert h["versions"] == [{"edited_at": "2026-11-20T12:00:00+00:00", "text": None}]
    assert h["commits"] == [{"oid": "a", "committed_at": "2026-11-20T11:00:00+00:00"}]
    assert h["force_pushes"] == ["2026-11-21T00:00:00+00:00"]


def test_no_claim_means_no_ci_reads() -> None:
    api = FakeGitHub(
        pr_page("Refactors the parser.", []), timeline([commit("a", "2026-11-20T11:00:00Z")])
    )
    got = evidence.collect(api, REPO, 1)
    assert got["claims"] == [] and got["ci"] == {}
    assert got["head"] == "a"
    assert api.calls == ["edits", "timeline"]


def test_shared_commit_is_read_once() -> None:
    # Two claims, never edited: both pinned to the only commit, the head.
    body = f"{CLAIM}\n{LOCAL}"
    api = FakeGitHub(pr_page(body, []), timeline([commit("a", "2026-11-20T11:00:00Z")]))
    got = evidence.collect(api, REPO, 1)
    assert [c["oid"] for c in got["claims"]] == ["a", "a"]
    assert [c["venue"] for c in got["claims"]] == [claims.UNSPECIFIED, claims.LOCAL]
    assert list(got["ci"]) == ["a"]
    assert sum("/check-runs" in x for x in api.calls) == 1
    assert sum(x.endswith("/status") for x in api.calls) == 1


def test_unpinned_claim_still_gets_head_ci() -> None:
    # Force-pushed after the claim: no pin, but the head is read.
    api = FakeGitHub(
        pr_page(CLAIM, []),
        timeline([commit("z", "2026-11-20T15:00:00Z"),
                  {"__typename": "HeadRefForcePushedEvent", "createdAt": "2026-11-20T15:00:00Z"}]),
    )  # fmt: skip
    got = evidence.collect(api, REPO, 1)
    [c] = got["claims"]
    assert c["oid"] is None and c["reason"] == timing.FORCE_PUSHED
    assert c["claim_time"] == "2026-11-20T12:00:00+00:00"
    assert list(got["ci"]) == ["z"]


def test_no_commits() -> None:
    api = FakeGitHub(pr_page(CLAIM, []), timeline([]))
    got = evidence.collect(api, REPO, 1)
    assert got["head"] is None
    assert got["claims"][0]["reason"] == timing.NO_COMMIT
    assert got["ci"] == {}


def test_missing_pr_raises() -> None:
    api = FakeGitHub({"repository": {"pullRequest": None}}, timeline([]))
    with pytest.raises(LookupError):
        evidence.collect(api, REPO, 1)


def test_job_record() -> None:
    api = FakeGitHub(
        pr_page("", []),
        timeline([]),
        jobs={
            9: {
                "run_attempt": 2,
                "steps": [
                    {"name": "Set up job", "conclusion": "success", "number": 1},
                    {"name": "Run pytest", "conclusion": "failure"},
                ],
            },
            10: {"run_attempt": 1},  # no steps listed
            11: ["not", "an", "object"],
        },
    )
    assert evidence.job_record(api, REPO, 9) == {
        "run_attempt": 2,
        "steps": [
            {"name": "Set up job", "conclusion": "success"},
            {"name": "Run pytest", "conclusion": "failure"},
        ],
    }
    assert api.calls == [f"/repos/{REPO}/actions/jobs/9"]
    assert evidence.job_record(api, REPO, 10) == {"run_attempt": 1, "steps": []}
    with pytest.raises(LookupError):
        evidence.job_record(api, REPO, 11)


def check(id: int | None, conclusion: str | None, app: str = "github-actions",
          status: str = "completed") -> dict[str, Any]:  # fmt: skip
    return {"name": "x", "app": app, "status": status, "conclusion": conclusion,
            "completed_at": None, "id": id}  # fmt: skip


def test_jobs_wanted() -> None:
    row = {
        "claims": [{"oid": "a"}, {"oid": None}, {"oid": "a"}, {"oid": "b"}],
        "ci": {
            "a": {"checks": [check(3, "success"), check(1, "failure"), check(2, "skipped"),
                             check(4, "success", app="circleci"), check(None, "success"),
                             check(5, None, status="in_progress")]},
            "b": {"checks": [check(3, "success"), check(6, "cancelled")]},
            "head": {"checks": [check(7, "success")]},  # not pinned
        },
    }  # fmt: skip
    assert evidence.jobs_wanted(row) == [1, 3, 6]
    assert evidence.jobs_wanted({"claims": [], "ci": {}}) == []


class FakeFiles:
    def __init__(self, files: list[dict[str, Any]]) -> None:
        self.files = files
        self.calls: list[tuple[str, str | None]] = []

    def rest_pages(
        self, path: str, key: str | None = None, params: dict[str, str] | None = None
    ) -> list[Any]:
        self.calls.append((path, key))
        return self.files


def test_pr_files() -> None:
    api = FakeFiles(
        [
            {"filename": "tests/test_x.py", "status": "added", "additions": 40, "deletions": 0,
             "patch": "@@ ..."},
            {"filename": "src/b.py", "status": "renamed", "additions": 1, "deletions": 1,
             "previous_filename": "src/a.py"},
        ]
    )  # fmt: skip
    got = evidence.pr_files(api, REPO, 7)  # type: ignore[arg-type]
    assert api.calls == [(f"/repos/{REPO}/pulls/7/files", None)]
    assert got == {
        "files": [
            {"filename": "tests/test_x.py", "status": "added", "additions": 40, "deletions": 0,
             "previous_filename": None},
            {"filename": "src/b.py", "status": "renamed", "additions": 1, "deletions": 1,
             "previous_filename": "src/a.py"},
        ],
        "complete": True,
    }  # fmt: skip


def test_pr_files_at_the_cap_is_incomplete() -> None:
    many = [{"filename": f"f{i}"} for i in range(evidence.MAX_FILES)]
    assert evidence.pr_files(FakeFiles(many), REPO, 1)["complete"] is False  # type: ignore[arg-type]
    fewer = many[:-1]
    assert evidence.pr_files(FakeFiles(fewer), REPO, 1)["complete"] is True  # type: ignore[arg-type]


def test_iso() -> None:
    assert evidence.iso(None) is None


def _collected() -> tuple[FakeGitHub, dict[str, Any]]:
    body = f"## Summary\nFix.\n\n{CLAIM}"
    api = FakeGitHub(
        pr_page(body, [{"editedAt": "2026-11-20T12:30:00Z", "diff": body},
                       {"editedAt": "2026-11-20T12:00:00Z", "diff": "## Summary\nFix."}]),
        timeline([commit("a", "2026-11-20T12:10:00Z"), commit("b", "2026-11-20T14:00:00Z")]),
        runs={"a": [run("test (3.12)", "failure", 7)], "b": [run("test (3.12)", "success", 8)]},
        jobs={7: {"steps": [{"name": "Run pytest", "conclusion": "failure"}]}},
    )  # fmt: skip
    row = evidence.collect(api, REPO, 5)
    # As stored and read back: JSON turns tuples into lists.
    return api, {"url": "u", **json.loads(json.dumps(row))}


def test_history_record_round_trip() -> None:
    api, _ = _collected()
    h = timing.fetch_history(api, "octo", "app", 5)
    assert evidence.history_from_record(evidence.history_record(h)) == h


def test_refresh_with_unchanged_rules_changes_nothing() -> None:
    _, row = _collected()
    assert evidence.refresh(row) == row


def test_refresh_reclassifies_failures_from_saved_steps() -> None:
    _, row = _collected()
    row["ci"]["a"]["failures"][0]["kind"] = "unknown"  # as an older classifier saw it
    assert evidence.refresh(row)["ci"]["a"]["failures"][0]["kind"] == "test"


def test_refresh_re_extracts_claims_from_the_saved_body() -> None:
    _, row = _collected()
    row["history"]["body"] = "## Summary\nFix.\n\n`pnpm test`: 681 of 684 pass."
    got = evidence.refresh(row)
    assert got["claims"] == []
    assert got["ci"] == row["ci"]  # CI kept as collected


def test_refresh_refuses_claims_without_saved_ci() -> None:
    _, row = _collected()
    row["ci"] = {}
    with pytest.raises(LookupError):
        evidence.refresh(row)
    _, row = _collected()
    del row["ci"]["b"]  # the head
    with pytest.raises(LookupError):
        evidence.refresh(row)


class FakePatches:
    def __init__(self, head: str, base: str = "main") -> None:
        self.head, self.base = head, base
        self.calls: list[str] = []
        self.files = [{"filename": "a.py", "patch": "@@ -1 +1 @@"}, {"filename": "logo.png"}]

    def rest(self, path: str, params: dict[str, str] | None = None) -> Any:
        self.calls.append(path)
        if "/compare/" in path:
            return {"files": self.files[:1]}
        return {"head": {"sha": self.head}, "base": {"ref": self.base}}

    def rest_pages(
        self, path: str, key: str | None = None, params: dict[str, str] | None = None
    ) -> list[Any]:
        self.calls.append(path)
        return self.files


def test_pr_patches_from_the_pull_while_head_unchanged() -> None:
    api = FakePatches("abc")
    got = evidence.pr_patches(api, REPO, 7, "abc")  # type: ignore[arg-type]
    assert api.calls == [f"/repos/{REPO}/pulls/7", f"/repos/{REPO}/pulls/7/files"]
    assert got == {
        "head": "abc",
        "source": "pull",
        "files": [
            {"filename": "a.py", "patch": "@@ -1 +1 @@"},
            {"filename": "logo.png", "patch": None},
        ],
    }


def test_pr_patches_compare_at_the_evidence_head_after_a_push() -> None:
    api = FakePatches("later", base="release/1.x")
    got = evidence.pr_patches(api, REPO, 7, "abc")  # type: ignore[arg-type]
    assert api.calls == [f"/repos/{REPO}/pulls/7", f"/repos/{REPO}/compare/release%2F1.x...abc"]
    assert got["source"] == "compare" and got["head"] == "abc"
    assert got["files"] == [{"filename": "a.py", "patch": "@@ -1 +1 @@"}]


def test_pr_patches_without_a_head_makes_no_call() -> None:
    api = FakePatches("abc")
    got = evidence.pr_patches(api, REPO, 7, None)  # type: ignore[arg-type]
    assert got == {"head": None, "source": "none", "files": []}
    assert api.calls == []
