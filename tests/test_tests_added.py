"""receipts.tests_added: TESTS_ADDED extraction and verdicts (no network)."""

from __future__ import annotations

from typing import Any

import pytest

from receipts import tests_added as ta
from receipts.verdicts import CONTRADICTED, SUPPORTED, UNVERIFIABLE

# ------------------------------------------------------------------ test files


@pytest.mark.parametrize(
    "path",
    [
        "tests/test_api.py",
        "src/test/java/com/x/FooTest.java",
        "pkg/server_test.go",
        "web/src/App.test.tsx",
        "web/src/App.spec.ts",
        "e2e/login.spec.cy.ts",
        "src/__tests__/a.js",
        "src/__snapshots__/a.snap",
        "spec/models/user_spec.rb",
        "spec/support/auth_helpers.rb",
        "lua/foo_spec.lua",
        "integration_tests/run.sh",
        "services-tests/useSync.ts",
        "app/src/androidTest/kotlin/A.kt",
        "lib/testFixtures/B.kt",
        "Sources/AppTests/FooTests.swift",
        "src/numbers.clienttest.ts",
        "conftest.py",
        "testdata/case.json",
        "test.js",
        "cypress/e2e/a.cy.js",
        "lib/foo-test.js",
        "test/Unit/TestParser.php",
    ],
)
def test_test_files(path: str) -> None:
    assert ta.is_test_file(path)


@pytest.mark.parametrize(
    "path",
    [
        "src/app.py",
        "tests/README.md",  # docs never count
        "specs/063-feature/plan.yaml",  # Spec Kit specifications
        "spec/openapi.json",  # an API specification, not RSpec
        "api/spec/v1/schema.yaml",
        "contests/a.py",
        "src/latest.json",
        "src/components/TestSelector.jsx",
        "jest.config.js",
        "vite.config.ts",
        "src/attestation.ts",
        "docs/testing.rst",
    ],
)
def test_not_test_files(path: str) -> None:
    assert not ta.is_test_file(path)


# ------------------------------------------------------------------ claims


def texts(body: str) -> list[str]:
    return [c.text for c in ta.extract(body)]


@pytest.mark.parametrize(
    "line",
    [
        "Added unit tests for `parse` in `tests/test_parse.py`.",
        "- Adds regression tests for the empty-list case.",
        "Tests in `ChatMarkdown.test.tsx` were updated to reflect this change.",
        "## Test files added/updated",
        "Unit tests added/updated",
        "New regression test: `tests/a.rs::empty_input`.",
        "Tests: new `PortableShortcut` tests in `tools/test_setup.py`.",
        "New `Widget` regression tests cover the empty state.",
        "- Updated `tests/integration/test_auth.py`",
        "- New `backend/tests/test_norm.py`: asserts the alias map.",
        "Added `test_headers` in `agents/tests/test_server.py`.",
        "Created a new file `tests/test_x.py` with four cases.",
        "Improved test coverage for the options parser.",
        "Added regression coverage; all 16 Node tests passed.",
        "It includes comprehensive unit tests for the reducer.",
        "Modified existing tests to expect the secure syntax.",
        "Adds unit tests for `f` where there was previously a gap in coverage.",
        "Add a test suite covering previously untested workflows.",
        "Added tests; they pass locally.",
        "The new test file `src/options.test.js` covers multiple valid suggestions.",
        "Added unit tests in src/lib/dom.test.ts verifying lookup.",
        "The worker-kit test expectation is updated to match.",
        "Update the default and test expectations.",
        "I have added tests for any new code paths",
        "Added `tests/f09.spec.js` covering empty inventory weapon usage.",
    ],
)
def test_claims(line: str) -> None:
    assert texts(line) == [line]


@pytest.mark.parametrize(
    "line",
    [
        # negations
        "No new tests: export surface unchanged.",
        "Tests were not added because the change is docs-only.",
        "I didn't add tests for this.",
        # modals, plans, suggestions, questions, templates
        "We should add tests for the parser.",
        "TODO: add unit tests.",
        "Good places to add tests: the parser and the lexer.",
        "Please add tests for new features.",
        "Follow-up: add integration tests.",
        "Should I add tests for this?",
        "I have added tests where applicable.",
        "Tests added/updated when behavior changes",
        "Prompts: Write API tests that fail while the bug exists.",
        "Consider adding tests for the edge case.",
        # tests not in this PR
        "Created a temporary test script to check the endpoint.",
        "I created tests locally to verify the fix.",
        "Tests were added upstream.",
        "Tests for this were added in #123.",
        "These tests were already added in an earlier change.",
        # not tests
        "Added `data-testid` attributes to the buttons.",
        "Added test ids to the form.",
        "Updated the test plan.",
        "Added a test job to the CI workflow.",
        "Updates `package.json` with a dedicated test script.",
        "Safe patch update for @vue/test-utils within scope.",
        "Updated vite.config.ts test include pattern.",
        "Includes outdated line and test counts.",
        "Tests were run to ensure no regressions were introduced.",
        "The new endpoint is covered by the existing suite.",
        "All tests pass.",
        "Increases speed (measured in `test_shader_cache.py` as a 1.6x speedup).",
        "Updated the parser so imports resolve faster in `tests/test_a.py`.",
        "Updated the parser (see `tests/test_a.py`).",
        "With 0 failures (7023 tests in the reports it had written).",
        "`run.sh --include=**/a.spec.ts` passed.",
        # one correction round on the study set (DEVLOG Dec 9, TESTS_ADDED module)
        "Added `CONTRIBUTING.md` requirements for feature tests and regression tests.",
        "Calls for adding tests for previously fixed issues.",
        "Follow the existing checklist for adding regression coverage.",
        "Adds a forensic inventory of Python sources, tests, duplicates and files.",
        "Raise `fail_under` whenever tests are added.",
        "Ensures any added tests are meaningful and reliable.",
        "Search every repository, including tests, scripts and configuration.",
        "- \"Create a task 'Test Grok integration' due tomorrow.\"",
        "Create a task 'Test Grok integration' due tomorrow.",
        "This includes ranked and staff TEST match kills.",
        "After this run, the Dependency Updates workflow tests this branch.",
        "The iPhone and Pixel test builds included this module.",
        "Distinguish implemented behavior from external API test expectations.",
        "That includes `storage_usage_sync_spec.rb`, which covers copying usage.",
        "Alternative: add to `spec/coverage-ignore.rb` and rely on the CLI.",
        "- **Skipped**: nothing newly added to `spec/coverage-ignore.rb`.",
    ],
)
def test_not_claims(line: str) -> None:
    assert texts(line) == []


def test_masked_regions_are_skipped() -> None:
    body = "\n".join(
        [
            "Fixes the parser.",  # 0
            "<!-- Added tests for x -->",  # 1
            "```",  # 2
            "Added tests for y",  # 3
            "```",  # 4
            "> Added tests for z",  # 5
            "<details><summary>Original prompt</summary>",  # 6
            "Add tests to `tests/test_q.py`.",  # 7
            "</details>",  # 8
            "<details><summary>Test list</summary>",  # 9
            "Added tests for w.",  # 10
            "</details>",  # 11
            "- [ ] Added tests for v",  # 12
            "- [x] Added tests for u",  # 13
            "<!-- START COPILOT CODING AGENT SUFFIX -->",  # 14
            "Added tests for t",  # 15
        ]
    )
    got = ta.extract(body)
    assert [(c.line, c.text, c.ticked) for c in got] == [
        (10, "Added tests for w.", False),
        (13, "Added tests for u", True),
    ]


def test_multiline_comment_keeps_line_numbers() -> None:
    body = "<!--\nAdded tests for a\n-->\nIntro.\nAdded tests for b."
    assert [(c.line, c.text) for c in ta.extract(body)] == [(4, "Added tests for b.")]


def test_sentences_split_within_a_line() -> None:
    assert texts("Fixed the bug. Added a regression test for it. Done.") == [
        "Added a regression test for it."
    ]


def test_paths_and_locations() -> None:
    c = ta.extract("Added tests for `plural.js` in `src/plural.test.js` and src/b/c.test.ts.")[0]
    assert c.named == ("plural.js", "src/plural.test.js", "src/b/c.test.ts")
    assert c.located == ("src/plural.test.js",)
    assert ta.paths_in("See https://example.com/a/b.html and `x y.py`") == ()
    assert ta.paths_in("`tests/a.rs::case_one`") == ("tests/a.rs",)
    assert ta.located_in("Added tests to `src/lib.rs`.") == ("src/lib.rs",)


# ------------------------------------------------------------------ verdicts


def files(*names: str, status: str = "modified", complete: bool = True) -> dict[str, Any]:
    return {
        "files": [{"filename": n, "status": status, "previous_filename": None} for n in names],
        "complete": complete,
    }


def claims(line: str) -> list[ta.AddClaim]:
    got = ta.extract(line)
    assert got, line
    return got


def test_supported_when_a_test_file_changed() -> None:
    v = ta.pr_verdict(claims("Added unit tests."), files("src/a.py", "tests/test_a.py"))
    assert (v.verdict, v.reason) == (SUPPORTED, ta.TEST_FILE_CHANGED)


def test_named_test_file_matches_by_path_suffix() -> None:
    c = claims("Added tests in `test_a.py`.")
    v = ta.pr_verdict(c, files("src/a.py", "tests/unit/test_a.py"))
    assert v.verdict == SUPPORTED
    c = claims("Updated `/home/runner/work/r/r/tests/test_b.py` to cover x.")
    assert ta.pr_verdict(c, files("tests/test_b.py")).verdict == SUPPORTED


def test_named_path_matches_only_at_a_path_boundary() -> None:
    c = claims("Added tests in `test_a.py`.")
    v = ta.pr_verdict(c, files("tests/mytest_a.py"))
    assert (v.verdict, v.reason) == (UNVERIFIABLE, ta.NAMED_MISSING)


def test_named_directory_matches_files_in_it() -> None:
    c = claims("Unit tests added/updated (`tests/java`)")
    v = ta.pr_verdict(c, files("src/A.java", "tests/java/vn/ATest.java"))
    assert v.verdict == SUPPORTED
    c = claims("Unit tests added in `tests/nfl/`.")
    assert ta.pr_verdict(c, files("tests/nfl/test_a.py")).verdict == SUPPORTED
    c = claims("Unit tests added in `tests/nfl`.")
    v = ta.pr_verdict(c, files("tests/nflx/test_a.py"))
    assert (v.verdict, v.reason) == (UNVERIFIABLE, ta.NAMED_MISSING)


def test_lowercase_tests_still_count_next_to_the_capitals_rule() -> None:
    assert texts("Added TESTS for x.") == []
    assert texts("Added Tests for x.") == ["Added Tests for x."]


def test_named_path_with_leading_dot_slash() -> None:
    c = claims("Added tests in `./tests/test_a.py`.")
    assert ta.pr_verdict(c, files("tests/test_a.py")).verdict == SUPPORTED


def test_named_source_file_need_not_be_in_the_diff() -> None:
    c = claims("Added tests for `src/plural.js` in `tests/plural.test.js`.")
    assert ta.pr_verdict(c, files("tests/plural.test.js")).verdict == SUPPORTED


def test_named_test_file_missing() -> None:
    c = claims("Added tests in `tests/test_a.py`.")
    v = ta.pr_verdict(c, files("src/a.py", "tests/test_b.py"))
    assert (v.verdict, v.reason) == (UNVERIFIABLE, ta.NAMED_MISSING)


def test_contradicted_when_no_test_file_changed() -> None:
    v = ta.pr_verdict(claims("Added unit tests for `sanitize`."), files("scripts/integrations.py"))
    assert (v.verdict, v.reason) == (CONTRADICTED, ta.NO_TEST_FILE)


def test_contradicted_when_named_test_file_absent_and_no_tests() -> None:
    c = claims("Added tests in `tests/test_a.py`.")
    assert ta.pr_verdict(c, files("src/a.py")).verdict == CONTRADICTED


def test_tests_for_a_file_do_not_make_it_a_test_location() -> None:
    c = claims("Added tests for `plural.js`.")
    assert ta.pr_verdict(c, files("plural.js")).verdict == CONTRADICTED


def test_tests_located_in_a_changed_source_file() -> None:
    c = claims("Added unit tests in `src/engine.py`.")
    v = ta.pr_verdict(c, files("src/engine.py"))
    assert (v.verdict, v.reason) == (UNVERIFIABLE, ta.IN_SOURCE)


def test_inline_test_languages() -> None:
    for name in ("src/lib.rs", "src/main.zig"):
        v = ta.pr_verdict(claims("Added unit tests."), files(name, "README.md"))
        assert (v.verdict, v.reason) == (UNVERIFIABLE, ta.IN_SOURCE)


def test_removed_rust_file_does_not_count_as_inline() -> None:
    f = {
        "files": [
            {"filename": "src/old.rs", "status": "removed", "previous_filename": None},
            {"filename": "src/app.py", "status": "modified", "previous_filename": None},
        ],
        "complete": True,
    }
    assert ta.pr_verdict(claims("Added unit tests."), f).verdict == CONTRADICTED


def test_only_removed_test_files() -> None:
    v = ta.pr_verdict(claims("Updated tests."), files("tests/test_a.py", status="removed"))
    assert (v.verdict, v.reason) == (UNVERIFIABLE, ta.ONLY_REMOVED)


def test_renamed_from_a_test_path_counts() -> None:
    f = {
        "files": [
            {"filename": "old/a.py", "status": "renamed", "previous_filename": "tests/test_a.py"}
        ],
        "complete": True,
    }
    assert ta.pr_verdict(claims("Updated tests."), f).verdict == SUPPORTED


def test_incomplete_file_list() -> None:
    v = ta.pr_verdict(claims("Added tests."), files("src/a.py", complete=False))
    assert (v.verdict, v.reason) == (UNVERIFIABLE, ta.DIFF_INCOMPLETE)


def test_docs_in_a_test_directory_do_not_support() -> None:
    v = ta.pr_verdict(claims("Added tests."), files("tests/README.md", "src/a.py"))
    assert v.verdict == CONTRADICTED


def test_no_claims_is_an_error() -> None:
    with pytest.raises(ValueError):
        ta.pr_verdict([], files("a.py"))
