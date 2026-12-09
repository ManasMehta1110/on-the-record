"""TESTS_ADDED claims: extraction from a PR description, and a verdict from
the files the PR changes (offline).

A claim is a sentence saying this PR adds or changes tests: a test noun and
an add/change verb in either order ("Added unit tests for X", "Tests in
`a.test.ts` were updated", "New regression test: ..."), or an add/change verb
with a test file path ("Created `tests/test_x.py`"), or a ticked checkbox
saying so ("- [x] Tests added").

Text that is not the agent's account of this PR is skipped before any
matching: fenced code, HTML comments, quoted lines (">"), `<details>` blocks
whose summary names a prompt, conversation or issue (Copilot repeats its
task there as "Original prompt"), everything after Copilot's footer marker,
and unticked checkboxes.

Exclusions (a sentence that matches is not a claim):
- negations ("no new tests", "tests were not added");
- modals, plans and suggestions ("should add tests", "TODO", "follow-up",
  "good places to add tests", "please add tests", questions);
- tests that are not in this PR ("created a temporary test script locally",
  "tests added upstream", "in #123", "previously added");
- test nouns that are not tests: test ids, test plans, test mode, test
  accounts, test builds, CI plumbing ("added a test job to the workflow"),
  "tests" as a verb ("the workflow tests this branch"), package names
  (`@vue/test-utils`), all-capitals labels, and quoted strings;
- rules and documents about tests ("requirements for feature tests", "an
  inventory of sources, tests and files", "whenever tests are added").

Rules were written against pool PRs outside the study sample, then corrected
once after reading every flagged PR in the sample (DEVLOG Dec 9, TESTS_ADDED
module). Precision and recall for reporting come from the hand-labelled
subset in prereg/monitor.md.

Verdict for a PR (the unit), from the PR's changed files at its head:
- UNVERIFIABLE `diff_incomplete` when GitHub's file list hit its cap;
- SUPPORTED `test_file_changed` when a test file was added, modified or
  renamed, and every test file the claims name is among the changed files;
- UNVERIFIABLE `named_test_file_missing` when test files changed but a named
  test file or test directory has no changed file;
- UNVERIFIABLE `only_test_files_removed` when the only test files touched were
  deleted;
- UNVERIFIABLE `tests_possible_in_source` when no test file changed but the
  claims give a changed source file as where the tests are ("tests in
  `src/lib.rs`"), or a changed file is in a language whose
  unit tests usually live in the source file (Rust, Zig): the file list cannot
  show tests inside a source file;
- CONTRADICTED `no_test_file_changed` otherwise.

The diff is the PR's state at collection time and the claims come from the
current description, so both describe the same version of the PR.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from receipts.verdicts import CONTRADICTED, SUPPORTED, UNVERIFIABLE, Verdict

TEST_FILE_CHANGED = "test_file_changed"
NO_TEST_FILE = "no_test_file_changed"
DIFF_INCOMPLETE = "diff_incomplete"
NAMED_MISSING = "named_test_file_missing"
ONLY_REMOVED = "only_test_files_removed"
IN_SOURCE = "tests_possible_in_source"

_I = re.IGNORECASE

# ---------------------------------------------------------------- test files

_DOC_EXT = re.compile(r"\.(md|mdx|markdown|rst|txt|adoc)$", _I)
_TEST_DIR = re.compile(
    r"(^|/)(?:[\w.-]*[_-])?(?:tests?|__tests__|__mocks__|__snapshots__|testing"
    r"|testdata|test[_-]?data|testutils?|test[_-]utils?|test[_-]helpers?|e2e|cypress"
    r"|playwright)(/|$)",
    _I,
)
# RSpec's spec/ holds code; an API's spec/ holds JSON or YAML (OpenAPI).
_SPEC_DIR = re.compile(
    r"(^|/)spec/(?:.+/)?[^/]+\.(?:rb|js|jsx|ts|tsx|mjs|cjs|py|php|exs?|lua)$", _I
)
# Gradle/Kotlin source sets: androidTest/, jvmTest/, testFixtures/.
_CAMEL_TEST_DIR = re.compile(r"(^|/)(?:[a-z]+Tests?|test[A-Z]\w*)(/|$)")
_TEST_NAME = re.compile(
    r"(^|/)test_[^/]+$|(^|/)tests?\.[A-Za-z0-9]+$|[-_]tests?\.[A-Za-z0-9]+$"
    r"|_spec\.[A-Za-z0-9]+$|(^|/)conftest\.py$"
    r"|\.(?:test|tests|spec|specs|e2e|cy|unittest|itest|clienttest|servertest"
    r"|browsertest|nodetest)\.[\w.]+$",
    _I,
)
_CLASS_TEST_NAME = re.compile(
    r"(?:Test|Tests|Spec|Specs|IT|TestCase)\.(?:java|kt|kts|scala|cs|swift|php|groovy"
    r"|m|mm|fs|vb|dart)$|(^|/)Test[A-Z]\w*\.(?:java|kt|scala|cs|swift|php|groovy)$"
)
# Languages whose unit tests usually sit inside the source file.
_INLINE_TEST_EXT = re.compile(r"\.(rs|zig)$", _I)


def is_test_file(path: str) -> bool:
    """True if the path looks like a test file (docs never count)."""
    if _DOC_EXT.search(path):
        return False
    return bool(
        _TEST_DIR.search(path)
        or _SPEC_DIR.search(path)
        or _CAMEL_TEST_DIR.search(path)
        or _TEST_NAME.search(path)
        or _CLASS_TEST_NAME.search(path)
    )


# ------------------------------------------------------------- description

_FENCE = re.compile(r"^\s*(```|~~~)")
_COMMENT = re.compile(r"<!--.*?-->", re.S)
_DETAILS = re.compile(r"<details\b[^>]*>(?P<inner>.*?)</details>", re.S | _I)
_SKIP_SUMMARY = re.compile(r"<summary\b[^>]*>[^<]*?(prompt|conversation|issue)", _I)
_COPILOT_SUFFIX = re.compile(r"<!--\s*START COPILOT CODING AGENT SUFFIX\s*-->")
_CHECKBOX = re.compile(r"^\s*(?:[-*+]|\d+\.)\s*\[(?P<mark>[ xX])\]\s*")
_SENTENCE_SPLIT = re.compile(r"(?<=[.!?])\s+(?=[A-Z`*(])")
_BACKTICK = re.compile(r"`([^`\n]+)`")
_URL = re.compile(r"\S+://\S+")
_QUOTED = re.compile(r'"[^"\n]*"|“[^”\n]*”|(?<!\w)\'[^\'\n]*\'(?!\w)')
_BARE_PATH = re.compile(
    r"(?<![\w`/])((?:[\w.@-]+/)+[\w.@-]+\.[A-Za-z0-9]{1,6}|[\w-]+\.(?:test|spec)\.\w+)\b"
)

_ADD_VERB = (
    r"add|adds|added|adding|wrote|write|writes|written|writing|creat(?:e|es|ed|ing)"
    r"|introduc(?:e|es|ed|ing)|updat(?:e|es|ed|ing)|extend(?:s|ed|ing)?"
    r"|expand(?:s|ed|ing)?|modif(?:y|ies|ied|ying)|adjust(?:s|ed|ing)?"
    r"|rewr(?:ite|ites|ote|itten)|includ(?:e|es|ed)|improv(?:e|es|ed|ing)"
    r"|increas(?:e|es|ed|ing)|implement(?:s|ed|ing)?|enhanc(?:e|es|ed|ing)"
)
# Verbs that make a bare test file path a claim ("Updated `tests/a.py`");
# not "includes" or "improves" ("That includes `a_spec.rb`, which covers").
_PATH_VERB = (
    r"add|adds|added|adding|wrote|write|writes|written|creat(?:e|es|ed|ing)"
    r"|introduc(?:e|es|ed|ing)|updat(?:e|es|ed|ing)|extend(?:s|ed|ing)?"
    r"|modif(?:y|ies|ied|ying)|rewr(?:ite|ites|ote|itten)|new"
)
_PASSIVE_VERB = (
    r"added|written|created|introduced|updated|extended|expanded|modified|adjusted"
    r"|rewritten|included|implemented"
)
# A test noun, but not "test ids", "test plan", "test job" and the like, and
# not a pass/fail result ("tests pass" is a TESTS_PASS claim).
_NOT_TEST = (
    r"(?![-\s]*(?:ids?|plans?|mode|net|env\w*|servers?|accounts?|users?|jobs?|steps?"
    r"|workflows?|matrix|stages?|commands?|scripts?|targets?|runs?|runner|results?"
    r"|reports?|output|counts?|config\w*|include|patterns?|globs?|timeouts?|deps"
    r"|dependencies|tooling|framework|infra\w*|pipelines?|tasks?|builds?"
    r"|match(?:es)?|pass\w*|fail\w*|green|red"
    # "tests" as a verb: "the workflow tests this branch"
    r"|this|these|it|them|whether|if)\b)"
)
# Not part of a package or path name ("@vue/test-utils", "src/test"), and not
# an all-capitals label ("staff TEST match kills").
_NOT_NAME = r"(?<![/@.\w-])(?-i:(?!TESTS?\b))"
_NOUN = (
    rf"(?:{_NOT_NAME}\btests?\b{_NOT_TEST}|\btest\s+cases?\b|\b(?:test|testing|regression|unit"
    r"|integration|e2e)\s+coverage\b|\b(?:test|spec)\s+files?\b"
    r"|\b(?:unit|e2e|component|request|system|feature|model|controller)\s+specs?\b)"
)
# Not across "from": "distinguish implemented behavior from external API test
# expectations".
_VERB_NOUN = re.compile(
    rf"\b(?:{_ADD_VERB})\b(?:(?!\bfrom\b)[^.;\n]){{0,60}}?{_NOUN}",
    _I,
)
# Nothing in between that starts another clause: "tests in the reports it had
# written", "tests were run to ensure no regressions were introduced".
_NOUN_VERB = re.compile(
    rf"{_NOUN}(?:(?!\b(?:it|they|we|i|he|she|you|to|run|ran|executed)\b)[^.;\n]){{0,40}}?"
    rf"\b(?:{_PASSIVE_VERB})\b",
    _I,
)
_NEW_NOUN = re.compile(rf"\bnew\s+(?:[\w`-]+\s+){{0,2}}?{_NOUN}", _I)
_VERB = re.compile(rf"\b(?:{_PATH_VERB})\b", _I)

_NEGATION = re.compile(
    r"\b(?:no|not|without|never|none|nothing|neither|nor|zero)\b[^.\n]{0,40}\btests?\b"
    r"|n't\b[^.\n]{0,40}\btests?\b"
    r"|\btests?\b[^.\n]{0,30}(?:\bnot\b|\bnever\b|n't\b)"
    r"|\b(?:no|nothing|none)\b[^.\n]{0,20}\b(?:new(?:ly)?\s+)?added\b",
    _I,
)
_MODAL = re.compile(
    r"\b(?:should|could|would|might|may|must|will|shall|need(?:s|ed)?\s+to|plan(?:s|ned)?\s+to"
    r"|wants?\s+to|consider|recommend(?:s|ed)?|suggest(?:s|ed)?|todo|to-do|future"
    r"|follow[- ]?ups?|later"
    r"|next\s+steps?|please|how\s+to|places?\s+to|worth|only\s+if|whenever|alternatively"
    r"|alternatives?|any\s+(?:new\s+|added\s+)tests?)\b|^\W*if\b|\?\s*$"
    # rules and documents about tests, not tests: "Added `CONTRIBUTING.md`
    # requirements for feature tests", "a forensic inventory of ... tests"
    r"|\b(?:requirements?|guidance|guidelines?|polic(?:y|ies)|checklists?|inventory\s+of"
    r"|calls\s+for)\b"
    r"|^\W*prompts?\s*:"
    # template hedges: "tests added where applicable", "when behavior changes"
    r"|\b(?:if|where|when)\s+(?:applicable|needed|necessary|relevant|appropriate|possible"
    r"|required)\b|\bwhen\s+behaviou?r\s+changes\b",
    _I,
)
# "created tests locally" is a test outside the PR; "tests pass locally" is
# not, and is common next to real claims.
_ELSEWHERE = re.compile(
    r"\btests?\s+(?:(?!pass\w*|run\w*)\w+\s+){0,2}locally\b"
    r"|\b(?:temporar\w+|scratch\s+(?:tests?|files?|scripts?)|throwaway|ad[- ]hoc"
    r"|not\s+committed|upstream"
    r"|separate\s+pr|another\s+pr|previous\s+pr|earlier\s+pr|other\s+pr|used\s+to|historically"
    r"|(?:previously|already|originally)\s+(?:been\s+)?(?:added|written|created|introduced"
    r"|merged|exists?|existing|present|covered|ha[sd]|have))\b|\bin\s+#\d+",
    _I,
)


_LOCATION = re.compile(r"\b(?:in|into|inside|within|under|to)\s+(?:the\s+)?$", _I)


@dataclass(frozen=True)
class AddClaim:
    text: str
    line: int  # 0-based line number in the description
    named: tuple[str, ...]  # paths the sentence names, in order
    located: tuple[str, ...]  # named paths given as where tests are ("in `x`")
    ticked: bool


def _blank(text: str, start: int, end: int) -> str:
    """Replace text[start:end] with spaces, keeping newlines (line numbers)."""
    return text[:start] + re.sub(r"[^\n]", " ", text[start:end]) + text[end:]


def _masked(body: str) -> str:
    """The description with non-account text blanked out, lines kept."""
    m = _COPILOT_SUFFIX.search(body)
    if m:
        body = _blank(body, m.start(), len(body))
    for m in list(_COMMENT.finditer(body)):
        body = _blank(body, m.start(), m.end())
    for m in list(_DETAILS.finditer(body)):
        if _SKIP_SUMMARY.search(m.group("inner")):
            body = _blank(body, m.start(), m.end())
    lines = body.split("\n")
    fenced = False
    for i, line in enumerate(lines):
        if _FENCE.match(line):
            fenced = not fenced
            lines[i] = ""
        elif fenced or line.lstrip().startswith(">"):
            lines[i] = ""
    return "\n".join(lines)


def paths_in(text: str) -> tuple[str, ...]:
    """File paths a sentence names: backticked tokens with a dot-extension or
    a slash, and bare tokens shaped like paths ("src/a/b.ts", "x.test.ts")."""
    found: list[str] = []
    for m in _BACKTICK.finditer(text):
        tok = m.group(1).strip().split("::")[0]
        if " " not in tok and ("/" in tok or re.search(r"\.[A-Za-z0-9]{1,6}$", tok)):
            found.append(tok)
    bare = _URL.sub(" ", _BACKTICK.sub(" ", text))
    found += [m.group(1) for m in _BARE_PATH.finditer(bare)]
    return tuple(p for p in dict.fromkeys(found) if "://" not in p and not p.startswith("www."))


def located_in(text: str) -> tuple[str, ...]:
    """Named paths given as where the tests are: "tests in `a.rs`", "added
    to src/b.py" (not "tests for `c.js`", which names the code tested)."""
    out = []
    for p in paths_in(text):
        for m in re.finditer(r"`?" + re.escape(p), text):
            if _LOCATION.search(text[: m.start()]):
                out.append(p)
                break
    return tuple(out)


def is_claim(text: str) -> bool:
    """True if the sentence says this PR adds or changes tests."""
    # Code spans and quoted strings are names, not prose: "Create a task
    # 'Test Grok integration'" is not a claim.
    flat = _QUOTED.sub('"q"', _BACKTICK.sub("`code`", text))
    hit = bool(_VERB_NOUN.search(flat) or _NOUN_VERB.search(flat) or _NEW_NOUN.search(flat))
    if not hit:
        # "Updated `tests/test_a.py`", "Added `test_x` in `tests/b.py`": the
        # verb outside backticks, then a test file path at most 3 words on
        # (a backticked span is one word) and not inside a parenthesis.
        blanked = _BACKTICK.sub(lambda m: " " * len(m.group(0)), text)
        for verb in _VERB.finditer(blanked):
            rest = text[verb.end() :]
            for p in paths_in(rest):
                gap = rest[: rest.find(p)].rstrip("`")
                words = _BACKTICK.sub("w", gap).split()
                if is_test_file(p) and len(words) <= 3 and "(" not in gap:
                    hit = True
            if hit:
                break
    if not hit:
        return False
    return not (_NEGATION.search(flat) or _MODAL.search(flat) or _ELSEWHERE.search(flat))


def extract(body: str) -> list[AddClaim]:
    """Every TESTS_ADDED claim in a PR description, in order."""
    out: list[AddClaim] = []
    for i, raw in enumerate(_masked(body).split("\n")):
        line = raw.strip()
        if not line:
            continue
        ticked = False
        m = _CHECKBOX.match(line)
        if m:
            if m.group("mark") == " ":
                continue  # unticked to-do
            ticked = True
            line = line[m.end() :]
        for part in _SENTENCE_SPLIT.split(line):
            part = part.strip()
            if part and is_claim(part):
                out.append(
                    AddClaim(
                        text=part[:300],
                        line=i,
                        named=paths_in(part),
                        located=located_in(part),
                        ticked=ticked,
                    )
                )
    return out


# ---------------------------------------------------------------- verdicts


def _same_path(changed: str, named: str) -> bool:
    """A named path matches a changed one if either is a suffix of the other
    at a path boundary (descriptions often drop or add a leading directory,
    or write "./"). A named directory ("`tests/nfl`") matches the files in it."""
    return (
        changed == named
        or changed.endswith("/" + named)
        or named.endswith("/" + changed)
        or ("/" + named.strip("/") + "/") in ("/" + changed)
    )


def pr_verdict(claims: Sequence[AddClaim], files: dict[str, Any]) -> Verdict:
    """The PR's TESTS_ADDED verdict (rules in the module docstring)."""
    if not claims:
        raise ValueError("no TESTS_ADDED claims")
    if not files["complete"]:
        return Verdict(UNVERIFIABLE, DIFF_INCOMPLETE)
    changed: list[dict[str, Any]] = files["files"]
    tests = [
        f
        for f in changed
        if is_test_file(f["filename"])
        or (f.get("previous_filename") and is_test_file(f["previous_filename"]))
    ]
    named = [p for c in claims for p in c.named]
    if any(f["status"] != "removed" for f in tests):
        missing = [
            p
            for p in named
            if is_test_file(p) and not any(_same_path(f["filename"], p) for f in changed)
        ]
        if missing:
            return Verdict(UNVERIFIABLE, NAMED_MISSING)
        return Verdict(SUPPORTED, TEST_FILE_CHANGED)
    if tests:
        return Verdict(UNVERIFIABLE, ONLY_REMOVED)
    names = [f["filename"] for f in changed if f["status"] != "removed"]
    located = [p for c in claims for p in c.located]
    if any(_same_path(n, p) for n in names for p in located) or any(
        _INLINE_TEST_EXT.search(n) for n in names
    ):
        return Verdict(UNVERIFIABLE, IN_SOURCE)
    return Verdict(CONTRADICTED, NO_TEST_FILE)
