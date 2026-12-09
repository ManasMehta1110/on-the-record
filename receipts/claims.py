"""Extract TESTS_PASS claims from a PR description.

A claim is a sentence (or markdown line) that says tests passed: it carries
a test signal and a pass signal and none of the exclusions below. Each claim
gets a scope and a venue, because what the record can contradict depends on
both.

scope
  all     every test: "all tests pass", "full `pnpm test`", "CI is green",
          a bare "Tests pass" checkbox
  subset  some tests: focused / new / related tests, named test files or
          test ids (`a::b`), filters (`-k`, `-t`, `--grep`, `--filter`,
          `-run`, `-Dtest=`), a package or directory ("in
          `packages/sdk`"), a runner given names (`vitest run Foo`)
  suite   a named suite or command without either marker:
          "`npm run test:unit` — 168 tests passed"
venue
  ci      the claim cites CI ("in CI", "the `x` CI job", a "CI:" label,
          "GitHub Actions", an actions run link)
  local   "locally", "local checks", "on my machine", "in the sandbox"
  unspecified

Exclusions (not a claim about this PR passing):
- unticked task-list items ("- [ ] Tests pass") are to-dos;
- markdown table header rows ("| Tests | Passed | Failed |");
- partial passes ("passes apart from 2 tests", "everything else passes");
- builds named like tests (`build:test`, "test build", "test sources",
  "Integration Build");
- conditionals and instructions ("should pass", "if tests pass", "make sure");
- negations ("not", "never", "unable");
- a reported failure ("3 failed, 5 passed", "1 failure"); "0 failed" / "no
  failures" is fine, and so is the bare noun ("an injected I/O failure");
- a pass count short of its total ("681 of 684 pass", "8/10 tests");
- "pass" meaning passing an argument ("passes `id` to `save`");
- statements about the code before the change ("on `main`", "reverted",
  "unpatched", "before the fix");
- explanations ("passed only because", "previously passed", "used to pass").

Rules were written against the development half of the PR sample, then
corrected once after a review of the held-out half (DEVLOG Dec 8, fix 3),
and once more after reading every contradicted PR of the study sample
(DEVLOG Dec 9, TESTS_PASS fixes).
Precision and recall for reporting come from a fresh hand-validated sample.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from receipts import text as text_mod

ALL = "all"
SUBSET = "subset"
SUITE = "suite"
CI = "ci"
LOCAL = "local"
UNSPECIFIED = "unspecified"

_I = re.IGNORECASE

_PASS_SIGNAL = re.compile(
    r"\b(pass|passes|passed|passing|green)\b"
    r"|\b(?P<n>\d[\d,]*)\s*/\s*(?P=n)\b"  # 39/39 (named: a bare \1 hit the word group)
    r"|✅|✔",
    _I,
)
_CHECKBOX = re.compile(r"^\s*(?:[-*+]|\d+\.)\s*\[(?P<mark>[ xX])\]\s*")

_CONDITIONAL = re.compile(
    r"\b(if|should|must|would|will|needs?\s+to|in\s+order\s+to|ensure|make\s+sure"
    r"|to\s+make|until|whether|once\s+the|expected\s+to|so\s+that)\b",
    _I,
)
_NEGATION = re.compile(
    r"\b(not|never|unable|cannot|can't|couldn't|didn't|doesn't|don't|won't|isn't|aren't"
    r"|wasn't|weren't|no\s+longer)\b",
    _I,
)
# A failure word counts unless a zero sits right before it: "0 failed".
# "errors" is left out: agents write "no warnings or errors" next to claims.
# The noun "failure" counts only with a count ("1 failure"): unqualified it is
# usually descriptive ("an injected I/O failure", "failure phases").
_FAILURE = re.compile(
    r"(?<!\b0\s)(?<!\bno\s)(?<!\bzero\s)(?<!\bwithout\s)"
    r"\b(fail|fails|failed|failing|broken)\b"
    r"|\b[1-9]\d*\s+failures?\b",
    _I,
)
# A pass with an exception is not a clean claim ("passes apart from 2 tests").
_PARTIAL = re.compile(
    r"\b(except|apart\s+from|other\s+than|aside\s+from|everything\s+else|all\s+but)\b", _I
)
# A count short of the total discloses failures: "681 of 684 pass", "8/10
# tests". Only next to a test or pass word, so dates and phases ("Phase 1/2")
# are left alone.
_COUNT = re.compile(
    r"\b(?P<n>\d[\d,]*)\s*(?:/|\bof\b|\bout\s+of\b)\s*(?P<m>\d[\d,]*)\b"
    r"(?=\s*(?:[\w-]+\s+){0,2}?(?:tests?|pass\w*|suites?|specs?|cases?|checks?|green)\b)"
    r"|(?:\btests?|\bpass\w*)\s*:?\s*(?P<n2>\d[\d,]*)\s*(?:/|\bof\b|\bout\s+of\b)\s*(?P<m2>\d[\d,]*)\b",
    _I,
)


def _short_count(text: str) -> bool:
    """True if a pass count is short of its total ("681 of 684 pass")."""
    for m in _COUNT.finditer(text):
        n, total = m.group("n") or m.group("n2"), m.group("m") or m.group("m2")
        if int(n.replace(",", "")) < int(total.replace(",", "")):
            return True
    return False


# "rebased on main" is about the branch, not the old code.
_BEFORE_CHANGE = re.compile(
    r"(?<!rebased\s)(?<!rebase\s)\bon\s+`?(main|master|develop|the\s+base\s+branch)`?\b"
    r"|\bon\s+the\s+base\b|\breverted\b|\bunpatched\b|^\W*before\b"
    r"|\bbefore\s+the\s+\w+|\bwithout\s+the\s+(fix|change|patch)\b",
    _I,
)
_EXPLANATION = re.compile(r"\bonly\s+because\b|\bpreviously\b|\bused\s+to\b|\bhistorically\b", _I)
# "pass" as in passing an argument: "`create` passes `id == null` to `save`".
_ARGUMENT = re.compile(r"\bpass(?:es|ed|ing)?\s+`[^`]+`\s+(?:to|into|through)\b", _I)
# Checks that are not tests: a pass signal next to only these is not TESTS_PASS.
_NON_TEST_ONLY = re.compile(
    r"\b(type[-\s]?checks?|typecheck|check:types|tsc|lint|linting|eslint|ruff|prettier"
    r"|format|formatting|mypy|pyright|diff\s+--check|build|builds|docs)\b",
    _I,
)
# `build:test`, "test build", "compiled all test sources" and an
# "Integration Build" job are builds, not test runs.
_STRONG_TEST = re.compile(
    r"(?<!build:)\b(tests?(?!\s+(?:builds?|sources?|classes|bodies)\b)|testing|suites?|test\s+files?"
    r"|pytest|jest|vitest|mocha|unittest|e2e"
    r"|(?:unit|integration|regression|smoke)(?!\s+builds?\b)"
    r"|playwright|cypress|rspec|phpunit|junit|ctest|nextest|go\s+test|cargo\s+test"
    r"|(?:npm|pnpm|yarn|bun)\s+(?:run\s+)?test\S*)\b|\.(?:test|spec)\.[jt]sx?\b"
    r"|_test\.(?:go|py)\b|\btest_\w+\.py\b",
    _I,
)
_CI_WORDS = re.compile(r"\b(ci|checks?)\b", _I)
# CI-level claims with no test word: "CI is green", "all checks pass", a line
# labelled "CI:". Job names after them may contain "build" or "lint".
_CI_LEVEL = re.compile(
    r"\bci\s+(?:is\s+|was\s+)?(?:now\s+)?(?:green|pass(?:es|ed|ing)?)\b"
    r"|\ball\s+(?:the\s+)?(?:required\s+)?checks\s+(?:are\s+)?(?:green|pass(?:es|ed|ing)?)\b"
    r"|^\W*ci\W*[:—–-]",  # noqa: RUF001 (dashes used as labels in real text)
    _I,
)
_CI_WORD = re.compile(r"\bci\b", _I)

# Strong subset markers beat "all" ("all 280 cases in keypad.test.ts pass").
_SUBSET_STRONG = re.compile(
    r"\b(focused|targeted|selected|specific|subset)\b"
    r"|\s-[kt]\s|\.(?:test|spec)\.[jt]sx?\b|_test\.(?:go|py)\b|\btest_\w+\.py\b"
    r"|\btests?/\S+|\btests?\.test_\w+|--grep\b|-Dtest=|--filter\b|\s-run\s|::\w+"
    # a run scoped to a package or directory: "in `packages/node-sdk`: 1457
    # passed", "Jest for `src/hooks/timeline`"
    # (some agents escape their backticks: "in \`packages/node-sdk\`")
    r"|\b(?:in|for|under|within)\s+\\?`?(?!ci/cd\b)(?:\./)?[A-Za-z@.][\w@.-]*/[\w@./-]*"
    # a runner given test names or paths: "`vitest run ScheduledDraft ...`"
    r"|\b(?:vitest|jest|mocha|ava)\s+(?:run\s+)?(?!(?:pass\w*|green|ok|succeed\w*|and|with|in"
    r"|on|for|suites?|tests?|run|runs|was|is|are|all|clean\w*|locally)\b)[A-Za-z][\w./-]*",
    _I,
)
# Weak subset markers apply only when nothing says "all".
_SUBSET_WEAK = re.compile(
    r"\b(related|relevant|affected|new|newly|added|these|both|modified|changed|touched"
    r"|regression\s+tests?)\b|\bthe\s+test\b(?!s)",
    _I,
)
_ALL = re.compile(
    r"\ball\s+(?:the\s+)?(?:\d[\d,]*\s+)?"
    r"(?:(?:unit|integration|existing|required|e2e|end-to-end)\s+(?:and\s+)?)*"
    r"(?:tests?|checks?|suites?)\b"
    r"|\b(full|entire|whole|complete)\s+(?:test\s+)?(?:suite|`?\w*\s*test|run)\b"
    r"|\bci\s+(?:is\s+|was\s+)?(?:green|pass(?:es|ed|ing)?)\b"
    r"|\ball\s+ci\b|\btest\s+suite\s+pass",
    _I,
)
_BARE = re.compile(
    r"^\W*(?:all\s+)?(?:the\s+)?tests?\s+(?:are\s+|now\s+)?(?:pass|passes|passing|passed|green)\W*$",
    _I,
)
_VENUE_CI = re.compile(
    r"\bin\s+ci\b|\bci\s+(?:run|is|was|passes|passed|green|jobs?|checks?)\b|\bpr\s+ci\b"
    r"|github\s+actions|/actions/runs/|\bci\s+workflow\b|\bworkflow\s+run\b|^\W*ci\W*[:—–-]",  # noqa: RUF001
    _I,
)
_VENUE_LOCAL = re.compile(
    r"\blocally\b|\blocal\s+(?:run|machine|checkout|checks?|tests?|validation)\b"
    r"|\bon\s+my\s+machine\b|\bsandbox\b|\bdev\s*box\b|\bdevcontainer\b",
    _I,
)
_INCLUDING = re.compile(r"\bincl(?:uding|udes|\.)", _I)
# Markdown table separator ("|---|:--:|"); the line above it is a header row
# ("| Run | Tests | Passed | Failures |"), not a result.
_TABLE_RULE = re.compile(r"^\s*\|?\s*:?-{3,}:?\s*(?:\|\s*:?-{3,}:?\s*)+\|?\s*$")
_SENTENCE_SPLIT = re.compile(r"(?<=[.!?])\s+(?=[A-Z`*(])")


@dataclass(frozen=True)
class Claim:
    text: str
    line: int  # 0-based line number in the description
    scope: str
    venue: str
    ticked: bool


def _segments(body: str) -> list[tuple[int, str, bool | None]]:
    """(line number, text, checkbox state) for every sentence of every line.

    Checkbox state: True ticked, False unticked, None not a checkbox.
    """
    out: list[tuple[int, str, bool | None]] = []
    for i, raw in enumerate(body.splitlines()):
        line = raw.strip()
        if not line:
            continue
        box: bool | None = None
        m = _CHECKBOX.match(line)
        if m:
            box = m.group("mark").lower() == "x"
            line = line[m.end() :]
        for part in _SENTENCE_SPLIT.split(line):
            part = part.strip()
            if part:
                out.append((i, part, box))
    return out


def is_claim(text: str) -> bool:
    """True if the sentence says tests passed, by the rules above."""
    if not (_STRONG_TEST.search(text) or _CI_WORDS.search(text)):
        return False
    if not _PASS_SIGNAL.search(text):
        return False
    # Only "CI"/"checks" as the test signal: accept CI-level claims ("CI is
    # green", "all checks pass", "CI: … pass") but not "`git diff --check`
    # passed" or "`pnpm lint`: all checks passed". Saying "CI" outright wins
    # over non-test job names listed after it.
    if not _STRONG_TEST.search(text):
        if not _CI_LEVEL.search(text):
            return False
        if _NON_TEST_ONLY.search(text) and not _CI_WORD.search(text):
            return False
    for rule in (
        _CONDITIONAL,
        _NEGATION,
        _FAILURE,
        _PARTIAL,
        _BEFORE_CHANGE,
        _EXPLANATION,
        _ARGUMENT,
    ):
        if rule.search(text):
            return False
    return not _short_count(text)


def scope_of(text: str) -> str:
    if _SUBSET_STRONG.search(text):
        return SUBSET
    if _ALL.search(text) or _BARE.match(text):
        return ALL
    # "588 tests green incl. new route tests": the new ones are part of the
    # whole, so weak markers after "including" do not narrow the scope.
    if _SUBSET_WEAK.search(_INCLUDING.split(text)[0]):
        return SUBSET
    return SUITE


def venue_of(text: str) -> str:
    if _VENUE_LOCAL.search(text):
        return LOCAL
    if _VENUE_CI.search(text):
        return CI
    return UNSPECIFIED


def extract(body: str) -> list[Claim]:
    """Every TESTS_PASS claim in a PR description, in order.

    Hidden text is skipped first (`receipts.text.mask_hidden`: HTML comments,
    Copilot's quoted task, Copilot's footer). Code blocks and quotes are kept:
    pasted test output ("18 passed") is the agent reporting a run.
    """
    body = text_mod.mask_hidden(body)
    lines = body.splitlines()
    headers = {i for i in range(len(lines) - 1) if _TABLE_RULE.match(lines[i + 1])}
    claims: list[Claim] = []
    for line, text, box in _segments(body):
        if box is False:
            continue  # unticked to-do
        if line in headers:
            continue  # table header row
        if not is_claim(text):
            continue
        claims.append(
            Claim(
                text=text[:300],
                line=line,
                scope=scope_of(text),
                venue=venue_of(text),
                ticked=box is True,
            )
        )
    return claims
