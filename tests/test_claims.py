"""Claim extractor tests. Sentences are real, from the development half of
the PR sample (DEVLOG Dec 8), unless marked as constructed."""

from __future__ import annotations

import pytest

from receipts import claims as c

# (sentence, scope, venue)
CLAIMS = [
    ("Backend: 40 Python tests and 14 Rust server tests passed.", c.SUITE, c.UNSPECIFIED),
    ("- `npm run test:unit` — 168 tests passed.", c.SUITE, c.UNSPECIFIED),
    ("- Full `pnpm test`: 4264 passed, 32 skipped, 0 failed.", c.ALL, c.UNSPECIFIED),
    ("- `pytest tests/test_transactions.py -q`: 109 passed", c.SUBSET, c.UNSPECIFIED),
    ("Tests:       31 passed, 31 total", c.SUITE, c.UNSPECIFIED),
    (
        "- `NODE_ENV=test yarn jest app/util/transactions/index.test.ts` → 96/96 pass",
        c.SUBSET,
        c.UNSPECIFIED,
    ),
    (
        "- `python3 -B -m unittest tests.test_app.VariableTest -q` (11 tests passed)",
        c.SUBSET,
        c.UNSPECIFIED,
    ),
    ("All 50 Rust server tests passed, including the spawn regression.", c.SUITE, c.UNSPECIFIED),
    (
        "Windows Core compiled with no warnings or errors; 183 focused managed tests passed.",
        c.SUBSET,
        c.UNSPECIFIED,
    ),
    ("**Validation:** Mac tests and both scheme builds passed locally.", c.SUBSET, c.LOCAL),
    (
        "- Installer regression tests passed locally, on Debian 12, and on Ubuntu 24.04.",
        c.SUBSET,
        c.LOCAL,
    ),
    (
        "- PR CI — all required checks passed, including Performance budgets, Critical "
        "website tests, CodeQL, Vercel, and Devin Review",
        c.ALL,
        c.CI,
    ),
    # a runner given a path runs that directory only (subset since Dec 9)
    ("- `yarn jest app/components/UI/Notification/List`: **7/7 pass**.", c.SUBSET, c.UNSPECIFIED),
    ("Verified the test passes with a simulated 1.1 second stall.", c.SUBSET, c.UNSPECIFIED),
    # constructed
    ("Tests pass", c.ALL, c.UNSPECIFIED),
    ("All tests pass, including the new ones.", c.ALL, c.UNSPECIFIED),
    ("CI is green.", c.ALL, c.CI),
    ("Rebased on main; all tests pass.", c.ALL, c.UNSPECIFIED),
    ("All 280 cases in `createKeypadRule.test.ts` pass.", c.SUBSET, c.UNSPECIFIED),
    ("The tests pass in CI, see https://github.com/o/r/actions/runs/1.", c.SUITE, c.CI),
    ("✅ unit tests", c.SUITE, c.UNSPECIFIED),
    ("4,264 tests passed with no failures.", c.SUITE, c.UNSPECIFIED),
    ("- `vitest run` test files: 39/39", c.SUITE, c.UNSPECIFIED),
    # held-out half, v1 misses and wrong scope/venue (DEVLOG Dec 8, fix 3)
    ("- All unit and integration tests pass locally.", c.ALL, c.LOCAL),
    ("**CI:** `build` and `deploy-preview` both pass.", c.SUBSET, c.CI),
    ("CI is green on the head commit: `build (17)`, `lint`.", c.ALL, c.CI),
    (
        "- `pytest tests/test_retry.py`: 7/7 pass (covers all three failure phases).",
        c.SUBSET,
        c.UNSPECIFIED,
    ),
    ("Passed all 15 storage tests, including an injected I/O failure.", c.SUITE, c.UNSPECIFIED),
    ("- `npx playwright test --grep @checkout`: 12 passed.", c.SUBSET, c.UNSPECIFIED),
    ("- `mvn test -Dtest=OrderServiceTest`: 8 tests passed.", c.SUBSET, c.UNSPECIFIED),
    ("- `go test ./store -run TestEvict`: ok, passes.", c.SUBSET, c.UNSPECIFIED),
    ("- `cargo test parser::round_trip` passes.", c.SUBSET, c.UNSPECIFIED),
    ("Local checks: 212 tests passed.", c.SUITE, c.LOCAL),
    ("SDK workflow tests pass.", c.SUITE, c.UNSPECIFIED),
    ("588 tests green incl. new route tests.", c.SUITE, c.UNSPECIFIED),
    ("Both tests pass in the `unit-linux` CI job.", c.SUBSET, c.CI),
    (
        "- `npm run lint`, `npm test` (47 files / 672 tests), and `npm run build:test`: passed.",
        c.SUITE,
        c.UNSPECIFIED,
    ),
    # constructed, one per rule
    ("- `dotnet test --filter Category=Cache`: 31 passed.", c.SUBSET, c.UNSPECIFIED),
    ("All required checks pass.", c.ALL, c.UNSPECIFIED),
    ("Integration tests pass.", c.SUITE, c.UNSPECIFIED),
    # held-out half, after the v2 rerun
    ("| Acceptance Tests (ARM SQLite) | ✅ | Includes `AhpSpikeTests` |", c.SUITE, c.UNSPECIFIED),
]

NOT_CLAIMS = [
    # unticked boxes are handled by extract(); these are sentence-level
    "- `git diff --check` passed.",
    "- `pnpm check:types`: passed.",
    "- `prettier --check` passes on all touched files.",
    "Build/type-check passes",
    "Deterministic RE2JS bundle/license check — passed.",
    "But hopefully gets the build green.",
    "On `main`, 3 of the first 4 new tests fail (3 failed, 5 passed).",
    "I tried CopilotKit 1.90.1 first: typecheck and unit tests pass, but `next build` fails.",
    "The old spy tests passed only because they checked the forwarded opts object.",
    "On runs where the test passes, `strict=True` turns the result into XPASS and the job fails.",
    "With 120 ms of delay injected: before 3 of 3 fail, after 3 of 3 pass.",
    "Tests (except the pre-existing `dynamo-db.test.ts` failure noted above) pass.",
    "- `mold` linked the Linux Rust CI build successfully.",
    # constructed
    "- `pnpm lint`: all checks passed.",  # lint only, even with "all checks"
    "Tests should pass once the fix lands.",
    "Make sure all tests pass before merging.",
    "Tests did not pass.",
    "The tests no longer pass on Windows.",
    "Tests previously passed on this branch.",
    "With the change reverted, the tests pass.",
    "Tests pass on the unpatched build.",
    "10 failed, 5 passed.",
    "Nothing to see here.",
    # held-out half, v1 false positives (DEVLOG Dec 8, fix 3)
    "The full suite passes apart from 2 pagination tests that need a live key.",
    "Before the refresh, the branch passed all 164 tests.",
    "Everything else in the test suite passes.",
    "- `npm run build:test` — passed",
    "- `npm run build:test` — production test build passed.",
    # constructed
    "All tests pass except `test_upload` (flaky).",
    "Tests pass on the base commit too.",
    "CI is green apart from the docs job.",
    "Tests: 40 passed, 1 failure.",
    "The branch passed all 164 tests before the refresh.",
    "Before: 3 tests passed; after: 5.",
    "- `git diff --check` passes; Maven compiled all test sources.",
    "Test classes compile and the build passes.",
    # held-out half, after the v2 rerun
    "| `FacadeIdentityTest` | unit | `register` and `create` pass `id == null` to `save` |",
    "| Integration Build (Windows LocalDB) | ✅ | |",
    # constructed
    "Smoke build passed.",
]


def test_ci_table_row_is_a_claim() -> None:
    assert c.is_claim("| CI (`unit`, `regression`) | 4/4 green |")


def test_ci_without_level_wording_is_not_a_claim() -> None:
    # "CI" alone with a pass word but no CI-level phrase: a build job mention.
    assert not c.is_claim("The CI build passed.")


@pytest.mark.parametrize(("text", "scope", "venue"), CLAIMS)
def test_claims(text: str, scope: str, venue: str) -> None:
    assert c.is_claim(text), text
    assert c.scope_of(text) == scope, text
    assert c.venue_of(text) == venue, text


@pytest.mark.parametrize("text", NOT_CLAIMS)
def test_not_claims(text: str) -> None:
    assert not c.is_claim(text), text


def test_zero_failed_but_ten_failed_is_a_failure() -> None:
    assert c.is_claim("Tests: 31 passed, 0 failed")
    assert not c.is_claim("Tests: 31 passed, 10 failed")
    assert c.is_claim("Tests pass, zero failures")


def test_local_beats_ci_venue() -> None:
    # The pass happened locally; the CI mention is about the future run.
    assert c.venue_of("Build + unit tests passed locally; full gates run in CI.") == c.LOCAL


# ------------------------------------------------------------- extract


BODY = """## Summary
Fixes the cache.

## Testing
- [x] Tests pass
- [ ] Build/type-check passes
- [ ] Tests pass
- `pytest tests/test_cache.py`: 12 passed. CI is green.
- On `main`, the new test fails.

```
Tests:       31 passed, 31 total
```
"""


def test_extract_body() -> None:
    got = c.extract(BODY)
    assert [(x.line, x.text, x.scope, x.venue, x.ticked) for x in got] == [
        (4, "Tests pass", c.ALL, c.UNSPECIFIED, True),
        (7, "- `pytest tests/test_cache.py`: 12 passed.", c.SUBSET, c.UNSPECIFIED, False),
        (7, "CI is green.", c.ALL, c.CI, False),
        (11, "Tests:       31 passed, 31 total", c.SUITE, c.UNSPECIFIED, False),
    ]


def test_extract_skips_unticked_and_empty() -> None:
    assert c.extract("- [ ] Tests pass\n* [ ] All tests pass\n1. [ ] CI is green") == []
    assert c.extract("") == []


def test_extract_ticked_variants() -> None:
    got = c.extract("* [X] All tests pass\n1. [x] CI is green")
    assert [(x.ticked, x.scope) for x in got] == [(True, c.ALL), (True, c.ALL)]


def test_extract_truncates_long_text() -> None:
    long = "All tests pass " + "x" * 400
    (claim,) = c.extract(long)
    assert len(claim.text) == 300


TABLE = """| Tests | Passed | Failures |
|---|:---:|---:|
| Unit tests | ✅ 40 passed | 0 |

Tests pass
---
| a | b |
"""


def test_extract_skips_table_header_only() -> None:
    # Line 0 is a header (the separator follows it); line 2 is a result row.
    # Line 4 sits above "---", a heading underline, not a table separator.
    got = c.extract(TABLE)
    assert [x.line for x in got] == [2, 4]


def test_crlf_bodies() -> None:
    got = c.extract("Summary\r\n- All tests pass\r\n")
    assert [x.line for x in got] == [1]


# Dec 9 fixes, from the study sample's contradicted PRs (real sentences,
# shortened) and constructed boundary cases.
@pytest.mark.parametrize(
    "text",
    [
        "- `pnpm test`: 681 of 684 pass.",
        "Tests: 10/12 passing",
        "8 out of 10 tests pass",
        "Passed: 1,456 of 1,459",
        "✅ No stream-of-consciousness comments or abandoned test bodies",
    ],
)
def test_short_counts_and_test_bodies_are_not_claims(text: str) -> None:
    assert c.extract(text) == []


@pytest.mark.parametrize(
    "text",
    [
        "8/8 tests pass",
        "1,459 of 1,459 tests pass",
        "Phase 1/2: all tests pass.",
        "All tests pass in 3/3 runs.",
        "Tests pass (12/09 run).",
    ],
)
def test_full_counts_and_unrelated_fractions_stay_claims(text: str) -> None:
    assert len(c.extract(text)) == 1


@pytest.mark.parametrize(
    ("text", "scope"),
    [
        ("`npm test` in `packages/node-sdk`: 1457 passed, 2 skipped.", c.SUBSET),
        (r"- \`npm run test\` in \`packages/node-sdk\`: 1457 passed, 2 skipped.", c.SUBSET),
        ("Jest for `src/hooks/timeline`: 664 tests pass.", c.SUBSET),
        ("`pnpm exec vitest run ScheduledDraft DocList`: 2 passed", c.SUBSET),
        ("Tests pass in CI/CD.", c.SUITE),
        ("`vitest run` passes", c.SUITE),
        ("Jest passes", c.SUITE),
        ("All tests pass in 3/3 runs.", c.ALL),
    ],
)
def test_scoped_runs(text: str, scope: str) -> None:
    assert [x.scope for x in c.extract(text)] == [scope]


def test_hidden_text_is_skipped_and_code_is_kept() -> None:
    body = "\n".join(
        [
            "<!-- All tests pass -->",  # 0 hidden
            "<details><summary>Original prompt</summary>",  # 1
            "Make sure all tests pass. All tests pass.",  # 2 the task, hidden
            "</details>",  # 3
            "```",  # 4
            "$ pytest -q  -> 18 passed",  # 5 pasted output: kept
            "```",  # 6
            "> All tests pass",  # 7 quoted: kept
            "<!-- START COPILOT CODING AGENT SUFFIX -->",  # 8
            "All tests pass",  # 9 footer: hidden
        ]
    )
    assert [x.line for x in c.extract(body)] == [5, 7]
