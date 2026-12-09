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

4. Afterwards (`job_record`, `jobs_wanted`): the job record of every Actions
   job that ran on a pinned commit, for the run attempt and passing steps.

`refresh` re-derives a saved row offline when the claim or check rules
change: claims from the saved history, failure kinds from the saved steps.

This module collects evidence only. Verdicts are a separate offline step
over the saved rows, so verdict rules can change without re-collecting.
"""

from __future__ import annotations

import urllib.parse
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


def job_record(api: API, repo: str, job_id: int) -> dict[str, Any]:
    """Run attempt and every step (name, conclusion) of one Actions job.

    The attempt tells a first run from a re-run (check runs come back as the
    latest attempt only); passing steps show whether a job ran tests.
    """
    job = api.rest(f"/repos/{repo}/actions/jobs/{job_id}")
    if not isinstance(job, dict):
        raise LookupError(f"job {job_id}: record is not an object")
    steps = job.get("steps") or []
    return {
        "run_attempt": job.get("run_attempt"),
        "steps": [{"name": s.get("name"), "conclusion": s.get("conclusion")} for s in steps],
    }


def jobs_wanted(row: dict[str, Any]) -> list[int]:
    """Actions jobs that ran on a pinned commit of this evidence row."""
    ids: set[int] = set()
    for sha in {c["oid"] for c in row["claims"] if c["oid"]}:
        for x in row["ci"][sha]["checks"]:
            if (
                x["app"] == checks.ACTIONS_APP
                and x["status"] == "completed"
                and x["conclusion"] != "skipped"
                and x["id"] is not None
            ):
                ids.add(x["id"])
    return sorted(ids)


MAX_FILES = 3000  # GitHub lists at most 3,000 changed files per PR


def pr_files(api: API, repo: str, number: int) -> dict[str, Any]:
    """The files a PR changes (its diff against the base, at the head).

    `complete` is False when the PR hits GitHub's 3,000-file cap, so an
    absent file cannot be taken as unchanged.
    """
    rows = api.rest_pages(f"/repos/{repo}/pulls/{number}/files")
    files = [
        {
            "filename": f["filename"],
            "status": f.get("status"),
            "additions": f.get("additions"),
            "deletions": f.get("deletions"),
            "previous_filename": f.get("previous_filename"),
        }
        for f in rows
    ]
    return {"files": files, "complete": len(files) < MAX_FILES}


def pr_patches(api: API, repo: str, number: int, head: str | None) -> dict[str, Any]:
    """Each changed file's patch at commit `head`, the head the evidence was
    collected at, so the patches match the CI shown with them.

    While the PR's head is still `head`, from the PR's file list ("pull");
    after a later push, from the three-dot comparison of the base branch
    with `head`, the same diff a PR shows ("compare"; at most 300 files).
    `patch` is None where GitHub gives none (binary or very large files).
    A PR whose evidence has no head (no commits) has no patches ("none").
    """
    if head is None:
        return {"head": None, "source": "none", "files": []}
    pr = api.rest(f"/repos/{repo}/pulls/{number}")
    if pr["head"]["sha"] == head:
        rows = api.rest_pages(f"/repos/{repo}/pulls/{number}/files")
        source = "pull"
    else:
        base = urllib.parse.quote(pr["base"]["ref"], safe="")
        rows = api.rest(f"/repos/{repo}/compare/{base}...{head}")["files"]
        source = "compare"
    files = [{"filename": f["filename"], "patch": f.get("patch")} for f in rows]
    return {"head": head, "source": source, "files": files}


def pinned_claims(h: timing.History) -> list[dict[str, Any]]:
    """Every claim in the current description, pinned to its commit."""
    found = []
    for c in claims.extract(h.body):
        pin = timing.claim_commit(h, c.text)
        found.append(
            {**asdict(c), "reason": pin.reason, "claim_time": iso(pin.claim_time), "oid": pin.oid}
        )
    return found


def history_from_record(r: dict[str, Any]) -> timing.History:
    """The inverse of `history_record`."""
    dt = datetime.fromisoformat
    return timing.History(
        created_at=dt(r["created_at"]),
        body=r["body"],
        versions=tuple(timing.BodyVersion(dt(v["edited_at"]), v["text"]) for v in r["versions"]),
        commits=tuple(timing.Commit(c["oid"], dt(c["committed_at"])) for c in r["commits"]),
        force_pushes=tuple(timing.ForcePush(dt(f)) for f in r["force_pushes"]),
    )


def refresh(row: dict[str, Any]) -> dict[str, Any]:
    """An evidence row re-derived offline under the current rules: claims
    re-extracted and re-pinned from the saved history, failed checks
    re-classified from their saved steps. CI is not re-read, so a claim
    pinned to a commit without a saved CI record raises LookupError (that PR
    must be collected again)."""
    found = pinned_claims(history_from_record(row["history"]))
    missing = {c["oid"] for c in found if c["oid"]} - set(row["ci"])
    if found and row["head"] is not None:
        missing |= {row["head"]} - set(row["ci"])
    if missing:
        raise LookupError(f"{row['url']}: no saved CI for {sorted(missing)}")
    ci_out = {
        sha: {
            **rec,
            "failures": [
                {**f, "kind": checks.kind_of(f["name"], tuple(f["steps"]))} for f in rec["failures"]
            ],
        }
        for sha, rec in row["ci"].items()
    }
    return {**row, "claims": found, "ci": ci_out}


def collect(api: API, repo: str, number: int) -> dict[str, Any]:
    """Claims, pins and CI for one PR (raises GitHubError or LookupError)."""
    owner, name = repo.split("/", 1)
    h = timing.fetch_history(api, owner, name, number)
    head = h.commits[-1].oid if h.commits else None
    found = pinned_claims(h)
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
