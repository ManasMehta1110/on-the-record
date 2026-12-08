"""Which commit a claim in a PR description refers to.

A description is edited over the life of a PR, and commits keep arriving.
A claim such as "all tests pass" describes the branch as it was when the
claim was written, not the branch as it is now.

Rule: the claim was written at the start of the latest unbroken run of
description versions that contain it (so a claim removed and later re-added
dates from the re-add). The claimed commit is the last commit made at or
before that time. If the commit cannot be pinned with confidence, the result
carries no commit and a reason, and the claim is UNVERIFIABLE for CI checks.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any, Protocol

# A commit made this soon after the claim may be the one the claim describes
# (some agents edit the description and then push). Too close to call.
NEAR_WINDOW = timedelta(seconds=120)
# The oldest recorded description version should be the one the PR was
# opened with; GitHub stamps it at the PR's creation time.
ORIGINAL_SLACK = timedelta(seconds=5)

PINNED = "pinned"
NOT_IN_HISTORY = "claim_not_in_history"
HISTORY_INCOMPLETE = "edit_history_incomplete"
FORCE_PUSHED = "force_pushed_after_claim"
NO_COMMIT = "no_commit_before_claim"
OUT_OF_ORDER = "commit_order_ambiguous"
NEAR_COMMIT = "commit_near_claim"


@dataclass(frozen=True)
class BodyVersion:
    edited_at: datetime
    text: str | None  # None when the edit was deleted and its text is gone


@dataclass(frozen=True)
class Commit:
    oid: str
    committed_at: datetime


@dataclass(frozen=True)
class ForcePush:
    at: datetime


@dataclass(frozen=True)
class History:
    created_at: datetime
    body: str
    versions: tuple[BodyVersion, ...]  # any order; empty if never edited
    commits: tuple[Commit, ...]  # branch order, oldest first
    force_pushes: tuple[ForcePush, ...]


@dataclass(frozen=True)
class ClaimCommit:
    oid: str | None
    claim_time: datetime | None
    reason: str


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip().casefold()


def claim_time(history: History, claim: str) -> tuple[datetime | None, str]:
    """When the claim, as it reads now, was written."""
    needle = _norm(claim)
    if not needle:
        return None, NOT_IN_HISTORY
    versions = sorted(history.versions, key=lambda v: v.edited_at)
    if not versions:
        versions = [BodyVersion(history.created_at, history.body)]
    start: datetime | None = None
    unknown_before_start = False
    prev_unknown = False
    for v in versions:
        if v.text is None:
            if start is not None:
                return None, HISTORY_INCOMPLETE  # a gap inside the run
            prev_unknown = True
            continue
        if needle in _norm(v.text):
            if start is None:
                start = v.edited_at
                # A deleted version just before could hold an earlier start.
                unknown_before_start = prev_unknown
        else:
            start = None
        prev_unknown = False
    if start is None:
        return None, NOT_IN_HISTORY
    if unknown_before_start:
        return None, HISTORY_INCOMPLETE
    # The run starts at the oldest recorded version, but that version is not
    # the one the PR was opened with: the true start may be earlier.
    if start == versions[0].edited_at and start - history.created_at > ORIGINAL_SLACK:
        return None, HISTORY_INCOMPLETE
    return start, PINNED


def claim_commit(history: History, claim: str) -> ClaimCommit:
    when, reason = claim_time(history, claim)
    if when is None:
        return ClaimCommit(None, None, reason)
    if any(fp.at > when for fp in history.force_pushes):
        return ClaimCommit(None, when, FORCE_PUSHED)
    commits = history.commits
    before = [i for i, c in enumerate(commits) if c.committed_at <= when]
    if not before:
        return ClaimCommit(None, when, NO_COMMIT)
    cut = before[-1]
    # Commit dates must split cleanly around the claim in branch order.
    if len(before) != cut + 1:
        return ClaimCommit(None, when, OUT_OF_ORDER)
    later = commits[cut + 1 :]
    if any(c.committed_at - when <= NEAR_WINDOW for c in later):
        return ClaimCommit(None, when, NEAR_COMMIT)
    return ClaimCommit(commits[cut].oid, when, PINNED)


# ---------------------------------------------------------------- fetching


class GraphQL(Protocol):
    def graphql(self, query: str, variables: dict[str, Any]) -> dict[str, Any]: ...


_EDITS = """
query($o:String!,$r:String!,$n:Int!,$c:String){repository(owner:$o,name:$r){
 pullRequest(number:$n){createdAt body
  userContentEdits(first:100,after:$c){pageInfo{hasNextPage endCursor}
   nodes{editedAt diff}}}}}
"""

_TIMELINE = """
query($o:String!,$r:String!,$n:Int!,$c:String){repository(owner:$o,name:$r){
 pullRequest(number:$n){commits{totalCount}
  timelineItems(first:100,after:$c,itemTypes:[PULL_REQUEST_COMMIT,HEAD_REF_FORCE_PUSHED_EVENT]){
   pageInfo{hasNextPage endCursor}
   nodes{__typename
    ... on PullRequestCommit{commit{oid committedDate}}
    ... on HeadRefForcePushedEvent{createdAt}}}}}}
"""

MAX_PAGES = 50


def _ts(s: str) -> datetime:
    return datetime.fromisoformat(s.replace("Z", "+00:00"))


def _pr(data: dict[str, Any]) -> dict[str, Any]:
    pr = (data.get("repository") or {}).get("pullRequest")
    if not isinstance(pr, dict):
        raise LookupError("pull request not found")
    return pr


def fetch_history(api: GraphQL, owner: str, repo: str, number: int) -> History:
    """Description versions, commits and force pushes for one PR."""
    base = {"o": owner, "r": repo, "n": number}
    versions: list[BodyVersion] = []
    created_at: datetime | None = None
    body = ""
    cursor: str | None = None
    for _ in range(MAX_PAGES):
        pr = _pr(api.graphql(_EDITS, {**base, "c": cursor}))
        created_at = _ts(pr["createdAt"])
        body = pr.get("body") or ""
        page = pr["userContentEdits"]
        versions += [BodyVersion(_ts(e["editedAt"]), e.get("diff")) for e in page["nodes"]]
        if not page["pageInfo"]["hasNextPage"]:
            break
        cursor = page["pageInfo"]["endCursor"]
    else:
        raise LookupError("edit history longer than the page limit")

    commits: list[Commit] = []
    pushes: list[ForcePush] = []
    total_commits = 0
    cursor = None
    for _ in range(MAX_PAGES):
        pr = _pr(api.graphql(_TIMELINE, {**base, "c": cursor}))
        total_commits = pr["commits"]["totalCount"]
        items = pr["timelineItems"]
        for node in items["nodes"]:
            if node["__typename"] == "PullRequestCommit":
                c = node["commit"]
                commits.append(Commit(c["oid"], _ts(c["committedDate"])))
            elif node["__typename"] == "HeadRefForcePushedEvent":
                pushes.append(ForcePush(_ts(node["createdAt"])))
        if not items["pageInfo"]["hasNextPage"]:
            break
        cursor = items["pageInfo"]["endCursor"]
    else:
        raise LookupError("timeline longer than the page limit")

    if created_at is None:
        raise LookupError("pull request returned no creation time")
    # GitHub caps the commits it lists on a PR (250). A partial list could
    # be missing the commit the claim describes.
    if len(commits) < total_commits:
        raise LookupError(f"timeline lists {len(commits)} of {total_commits} commits")
    return History(created_at, body, tuple(versions), tuple(commits), tuple(pushes))
