from __future__ import annotations

from typing import Any

import pytest

from receipts import checks as k
from receipts.ci import CI, Check, Status

# Real check and step names from the pilot data (DEVLOG Dec 8).


@pytest.mark.parametrize(
    "name",
    [
        "test",
        "unit",
        "unit-tests (9)",
        "Tests (Py 3.13 - supported)",
        "Selected tests (shard 3/4)",
        "e2e-test (macos-latest, chrome)",
        "api-test (ubuntu-latest, 24)",
        "SDK Tests Status",
        "proxy-infra / Run tests",
        "Run Playwright demo tests",
        "Run tests",
        "pytest",
        "acceptance",
        "functional",
        "Test installer",  # "installer" is not the word "install"
        "integration",
    ],
)
def test_test_names(name: str) -> None:
    assert k.classify(name) == k.TEST


@pytest.mark.parametrize(
    "name",
    [
        "CodeQL",
        "codecov/patch",
        "continuous-integration/styleci/pr",
        "Scrutinizer",
        "Static Analysis",
        "pip-audit",
        "trivy",
        "Deploy-Preview",
        "Vercel – cyfsanavigator",  # noqa: RUF001 (real name, en dash)
        "lychee",
        "lint",
        "Mypy",
        "check-pr-labels",
        "CLABot",
        "size",
        "Devin Review",
        "copilot",
    ],
)
def test_non_test_names(name: str) -> None:
    assert k.classify(name) == k.NON_TEST


@pytest.mark.parametrize(
    "name",
    [
        "build (x64)",
        "Ubuntu build - cmake - debugClang",
        "Build app archive",
        "docker",
        "Install dependencies",
        "Set up job",
        "Checkout",
    ],
)
def test_build_names(name: str) -> None:
    assert k.classify(name) == k.BUILD


@pytest.mark.parametrize(
    "name",
    [
        "frontend",
        "runtime",
        "Check all jobs pass",
        "Web & engine gates",
        "Python SDK - Build and test (ubuntu-22.04)",  # build + test
        "lint-and-test",  # non-test + test
        "docker-test",  # build + test
    ],
)
def test_unknown_names(name: str) -> None:
    assert k.classify(name) == k.UNKNOWN


def test_word_boundaries() -> None:
    # "contest", "latest", "attestation" contain "test" but are not tests.
    assert k.classify("contest results") == k.UNKNOWN
    assert k.classify("latest") == k.UNKNOWN
    assert k.classify("attestation") == k.UNKNOWN


# ------------------------------------------------------------- kind_of


def test_steps_override_name_real_case() -> None:
    # BittyTax: job "build (3.14, macos-latest)" failed at step "Mypy".
    assert k.kind_of("build (3.14, macos-latest)", ("Mypy",)) == k.NON_TEST


def test_test_step_in_any_job_is_test() -> None:
    assert k.kind_of("frontend", ("Run tests",)) == k.TEST
    assert k.kind_of("lint", ("Lint", "Run tests")) == k.TEST


def test_setup_failure_in_test_job_is_build() -> None:
    assert k.kind_of("test", ("Set up job",)) == k.BUILD


def test_unrecognised_step_in_test_job_is_test() -> None:
    assert k.kind_of("unit-tests", ("Run ./scripts/ci.sh",)) == k.TEST


def test_unrecognised_step_elsewhere_is_unknown() -> None:
    assert k.kind_of("frontend", ("Run ./scripts/ci.sh",)) == k.UNKNOWN


def test_build_and_non_test_steps() -> None:
    assert k.kind_of("ci", ("Install dependencies", "Lint")) == k.BUILD
    assert k.kind_of("ci", ("Lint", "Mypy")) == k.NON_TEST


def test_no_steps_falls_back_to_name() -> None:
    assert k.kind_of("unit", ()) == k.TEST
    assert k.kind_of("CodeQL", ()) == k.NON_TEST


# ------------------------------------------------------------- failures


class FakeREST:
    def __init__(self, jobs: dict[int, Any]) -> None:
        self.jobs = jobs
        self.calls: list[str] = []

    def rest(self, path: str, params: dict[str, str] | None = None) -> Any:
        self.calls.append(path)
        return self.jobs[int(path.rsplit("/", 1)[1])]


def chk(name: str, conclusion: str | None, app: str = "github-actions", id: int = 1,
        status: str = "completed") -> Check:  # fmt: skip
    return Check(name, app, status, conclusion, None, id)


def test_failures_reads_steps_for_actions_only() -> None:
    api = FakeREST(
        {
            1: {"steps": [
                {"name": "Set up job", "conclusion": "success"},
                {"name": "Mypy", "conclusion": "failure"},
            ]},
            2: {"steps": [{"name": "Run tests", "conclusion": "failure"}]},
        }
    )  # fmt: skip
    ci = CI(
        (
            chk("build (3.14)", "failure", id=1),
            chk("frontend", "failure", id=2),
            chk("CodeQL", "failure", app="github-advanced-security", id=3),
            chk("unit", "success", id=4),
            chk("e2e", None, id=5, status="in_progress"),
        ),
        (Status("continuous-integration/styleci/pr", "failure"), Status("ci/x", "success")),
    )
    got = k.failures(api, "o/r", ci)
    assert api.calls == ["/repos/o/r/actions/jobs/1", "/repos/o/r/actions/jobs/2"]
    assert [(f.name, f.steps, f.kind) for f in got] == [
        ("build (3.14)", ("Mypy",), k.NON_TEST),
        ("frontend", ("Run tests",), k.TEST),
        ("CodeQL", (), k.NON_TEST),
        ("continuous-integration/styleci/pr", (), k.NON_TEST),
    ]
    assert k.tests_failed(got)


@pytest.mark.parametrize("bad", ["failure", "timed_out", "startup_failure"])
def test_all_failed_conclusions_count(bad: str) -> None:
    api = FakeREST({1: {"steps": []}})
    assert len(k.failures(api, "o/r", CI((chk("unit", bad),), ()))) == 1


def test_missing_job_id_skips_step_lookup() -> None:
    api = FakeREST({})
    got = k.failures(api, "o/r", CI((Check("unit", "github-actions", "completed", "failure",
                                            None, None),), ()))  # fmt: skip
    assert api.calls == []
    assert got[0].kind == k.TEST


def test_job_without_steps_or_odd_payload() -> None:
    api = FakeREST({1: {}, 2: ["not", "a", "dict"]})
    ci = CI((chk("unit", "failure", id=1), chk("lint", "failure", id=2)), ())
    assert [f.kind for f in k.failures(api, "o/r", ci)] == [k.TEST, k.NON_TEST]


def test_tests_failed_false_for_non_test_only() -> None:
    fails = [k.Failure("CodeQL", None, (), k.NON_TEST), k.Failure("b", None, (), k.BUILD)]
    assert not k.tests_failed(fails)
    assert not k.tests_failed([])


def test_continuous_integration_prefix_is_not_a_test_word() -> None:
    assert k.classify("continuous-integration/travis-ci/pr") == k.UNKNOWN
    assert k.classify("continuous integration / styleci") == k.NON_TEST


def test_build_mixed_with_non_test_is_unknown() -> None:
    assert k.classify("Build docs") == k.UNKNOWN
    assert k.classify("docker lint") == k.UNKNOWN


# Hand review of the real run (DEVLOG Dec 8): cases the first version got wrong.


def test_api_spec_validation_is_not_a_test() -> None:
    # "specs" in a repository name; the step validates API specs.
    assert (
        k.kind_of("Azure REST API Specs", ("Run TypeSpec validation in azure-rest-api-specs",))
        != k.TEST
    )
    assert k.classify("rspec") == k.TEST


def test_failed_build_step_outranks_generic_step_in_test_job() -> None:
    steps = ("Build Docker image", "Show container logs")
    assert k.kind_of("test-server-root-path (/api/v1)", steps) == k.BUILD


def test_linters_plural() -> None:
    assert k.classify("Run guardrails and linters") == k.NON_TEST


def test_underscores_separate_words() -> None:
    assert k.classify("run_unit_tests") == k.TEST
    assert k.classify("Run node scripts/audit_web_dependencies.mjs") == k.UNKNOWN  # audit + deps


@pytest.mark.parametrize(
    "step",
    [
        "Vulnerability check (govulncheck)",
        "Run govulncheck",
        "Run gosec",
        "Bandit",
        "Semgrep scan",
        "gitleaks",
        "OSV-Scanner",
    ],
)
def test_security_scanners_are_not_tests(step: str) -> None:
    # Real case (DEVLOG Dec 9): a job named "test (go 1.26.9)" failed at its
    # govulncheck step; the job name must not make that a test failure.
    assert k.classify(step) == k.NON_TEST
    assert k.kind_of("test (go 1.26.9)", (step,)) == k.NON_TEST
