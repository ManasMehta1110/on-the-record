"""Stage B evidence for one PR: its TESTS_PASS claims, the commit each one
describes, and the CI recorded on that commit.

Per PR:
1. The description's history (versions, commits, force pushes) via
   `timing.fetch_history`. The history is saved in full, so claims can be
   re-pinned offline if the timing rules change.
2. Every claim in the current description (`claims.extract`), each pinned to
   the commit it describes (`timing.claim_commit`).
3. CI on every pinned commit and on the head commit (`ci.fetch_ci`), with
   failed checks classified by failed step (`checks.failures`). The head is
   read too so the effect of pinning can be measured. PRs without a claim
   get no CI reads.

This module collects evidence only. Verdicts are a separate offline step
over the saved rows, so verdict rules can change without re-collecting.
"""

from __future__ import annotations

from dataclasses import asdict
from datetime import datetime
from typing import Any, Protocol

from receipts import checks, ci, claims, timing


class API(Protocol):
    def graphql(self, query: str, variables: dict[str, Any]) -> dict[str, Any]: ...

    def rest(self, path: str, params: dict[str, str] | None = None) -> Any: ...

    def rest_pages(
        self, path: str, key: str | None = None, params: dict[str, str] | None = None
    ) -> list[Any]: ...


def iso(t: datetime | None) -> str | None:
    return t.isoformat() if t is not None else None


def history_record(h: timing.History) -> dict[str, Any]:
    return {
        "created_at": iso(h.created_at),
        "body": h.body,
        "versions": [{"edited_at": iso(v.edited_at), "text": v.text} for v in h.versions],
        "commits": [{"oid": c.oid, "committed_at": iso(c.committed_at)} for c in h.commits],
        "force_pushes": [iso(f.at) for f in h.force_pushes],
    }


def ci_record(api: API, repo: str, sha: str) -> dict[str, Any]:
    """Everything CI recorded on one commit, plus its bucket and failures."""
    got = ci.fetch_ci(api, repo, sha)
    return {
        "state": ci.ci_state(got),
        "checks": [asdict(c) for c in got.checks],
        "statuses": [asdict(s) for s in got.statuses],
        "failures": [asdict(f) for f in checks.failures(api, repo, got)],
    }


def collect(api: API, repo: str, number: int) -> dict[str, Any]:
    """Claims, pins and CI for one PR (raises GitHubError or LookupError)."""
    owner, name = repo.split("/", 1)
    h = timing.fetch_history(api, owner, name, number)
    head = h.commits[-1].oid if h.commits else None
    found = []
    for c in claims.extract(h.body):
        pin = timing.claim_commit(h, c.text)
        found.append(
            {**asdict(c), "reason": pin.reason, "claim_time": iso(pin.claim_time), "oid": pin.oid}
        )
    shas: list[str] = []
    if found:
        for sha in [c["oid"] for c in found] + [head]:
            if sha is not None and sha not in shas:
                shas.append(sha)
    return {
        "head": head,
        "history": history_record(h),
        "claims": found,
        "ci": {sha: ci_record(api, repo, sha) for sha in shas},
    }
