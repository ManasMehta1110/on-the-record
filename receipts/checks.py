"""Does a failed CI check mean failed tests?

A "tests pass" claim is contradicted only by a failure in a step that runs
tests. Lint, type checks, security scans, deploy previews, bots and the
agent's own session job are not tests. A failed build is reported on its
own: the tests may never have run.

For a GitHub Actions check the failing *step* is read from the job record
(`/actions/jobs/{id}`, kept after logs expire) and classified first; the
check name is the fallback. Names that mention both a test word and a
non-test word ("lint-and-test") are UNKNOWN unless a step settles them.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Protocol

from receipts.ci import CI, FAILED_CONCLUSIONS, FAILED_STATES

TEST = "test"
BUILD = "build"
NON_TEST = "non_test"
UNKNOWN = "unknown"

ACTIONS_APP = "github-actions"

_TEST = re.compile(
    r"\b(tests?|testing|pytest|jest|vitest|mocha|jasmine|karma|unit|integration|e2e"
    r"|end-to-end|playwright|cypress|rspec|phpunit|junit|ctest|nextest|tox|nox"
    r"|smoke|regression|acceptance|functional)\b",
    re.IGNORECASE,
)
_BUILD = re.compile(
    r"\b(build|builds|compile|compilation|cmake|make|archive|package|packaging|bundle"
    r"|docker|image|install|setup|set\s+up|checkout|cache|dependencies)\b",
    re.IGNORECASE,
)
_NON_TEST = re.compile(
    r"\b(lint|linters?|linting|eslint|ruff|flake8|pylint|black|prettier|format|formatting"
    r"|fmt|mypy|pyright|typecheck|type-check|tsc|types|codeql|security|audit|pip-audit"
    r"|trivy|snyk|sast|secrets?|deploy|deployment|preview|vercel|netlify|pages|docs"
    r"|documentation|spell|spelling|cspell|links?|lychee|markdown|size|labels?|cla|clabot"
    r"|license|codecov|coverage|review|triage|template|stale|commitlint|semantic"
    r"|changeset|changelog|deps|dependabot|scrutinizer|styleci|static|compliance"
    r"|copilot|devin|claude|codex|cursor|jules"
    # security scanners ("Vulnerability check (govulncheck)" in a job named test)
    r"|vulnerabilit(?:y|ies)|vuln\w*|govulncheck|gosec|bandit|semgrep|gitleaks|trufflehog"
    r"|osv(?:-scanner)?|sbom|scan|scans|scanning|scanner)\b",
    re.IGNORECASE,
)


_CI_PREFIX = re.compile(r"\bcontinuous[-\s]integration\b", re.IGNORECASE)


def classify(text: str) -> str:
    """Kind of work a check or step name describes."""
    # "continuous-integration/<service>" is a naming convention for commit
    # statuses, not a sign of integration tests.
    text = _CI_PREFIX.sub(" ", text)
    # Underscores join words ("audit_web_dependencies") and defeat \b.
    text = text.replace("_", " ")
    t = bool(_TEST.search(text))
    n = bool(_NON_TEST.search(text))
    b = bool(_BUILD.search(text))
    if t and not n and not b:
        return TEST
    if t:
        return UNKNOWN  # a test word mixed with something else
    if n and not b:
        return NON_TEST
    if b and not n:
        return BUILD
    return UNKNOWN  # nothing recognisable, or build mixed with non-test


@dataclass(frozen=True)
class Failure:
    name: str
    app: str | None
    steps: tuple[str, ...]  # failed step names, if read
    kind: str


class REST(Protocol):
    def rest(self, path: str, params: dict[str, str] | None = None) -> Any: ...


def kind_of(name: str, steps: tuple[str, ...]) -> str:
    """Kind of a failed check from its failed steps, else from its name.

    Once steps are known the name cannot turn them into a test failure, with
    one exception: a step with an unrecognised name ("Run ./ci.sh") inside a
    job named as a test job is taken as the test step. A failed build step
    outranks that exception: after a failed build the tests did not run
    ("Build Docker image" then "Show container logs").
    """
    if not steps:
        return classify(name)
    kinds = {classify(s) for s in steps}
    if TEST in kinds:
        return TEST
    if BUILD in kinds:
        return BUILD
    if UNKNOWN in kinds:
        return TEST if classify(name) == TEST else UNKNOWN
    return NON_TEST


def failed_steps(api: REST, repo: str, job_id: int) -> tuple[str, ...]:
    job = api.rest(f"/repos/{repo}/actions/jobs/{job_id}")
    steps = job.get("steps") if isinstance(job, dict) else None
    return tuple(s["name"] for s in steps or [] if s.get("conclusion") in FAILED_CONCLUSIONS)


def failures(api: REST, repo: str, ci: CI) -> list[Failure]:
    """Every failed check and status on the commit, classified."""
    out: list[Failure] = []
    for c in ci.checks:
        if c.status != "completed" or c.conclusion not in FAILED_CONCLUSIONS:
            continue
        steps: tuple[str, ...] = ()
        if c.app == ACTIONS_APP and c.id is not None:
            steps = failed_steps(api, repo, c.id)
        out.append(Failure(c.name, c.app, steps, kind_of(c.name, steps)))
    for s in ci.statuses:
        if s.state in FAILED_STATES:
            out.append(Failure(s.context, None, (), classify(s.context)))
    return out


def tests_failed(fails: list[Failure]) -> bool:
    return any(f.kind == TEST for f in fails)
