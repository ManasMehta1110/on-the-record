# Development log

A chronological record of what was built, what was checked, what went wrong
and what was decided. Times are IST (UTC+5:30).

---

## 2026-12-07 (late evening, before the first file)

### Before any code: prior work and scope

Read the closest prior work to check the idea is new:

- **AIDev** (arXiv 2507.15003, 2602.09185; HF `hao-li/AIDev`): large dataset
  of agent-authored PRs, data up to Aug 2025.
- **Message–code inconsistency in agent PRs** (MSR'26, arXiv 2601.04886): a
  heuristic inconsistency score; 1.7% of PRs high-inconsistency. Test claims
  are checked by file type only. No human baseline. 600 PRs hand-labelled,
  κ = 0.892.
- **Description–code alignment** (MSR'26, arXiv 2601.17627): embedding
  similarity; 6,618 human PRs, but not from the same repositories; no test
  checks.

Neither checks a "tests pass" claim against the CI results on the commit the
claim refers to, and neither uses a same-repository human baseline. Both are
the core of this project.

Scope decided: claim types TESTS_PASS, TESTS_ADDED, FILES/SCOPE,
FIX/BEHAVIOR; verdicts SUPPORTED / CONTRADICTED / UNVERIFIABLE, with
UNVERIFIABLE reported separately; at most 5 PRs per repository; Wilson
intervals; 100–150 claims validated by hand; no per-agent numbers published
before that validation.

### Agent identification on the GitHub search API

Counts of PRs created 2026-10-09..2026-12-07:

| Agent | Query | PRs |
|---|---|---|
| Copilot coding agent | `author:app/copilot-swe-agent` | 60,818 |
| Devin | `author:app/devin-ai-integration` | 101,727 |
| Cursor | `author:app/cursor` | 56,042 |
| Jules | `author:app/google-labs-jules` | 11,773 |

These four open PRs from their own GitHub App, so the author field
identifies them reliably.

**Codex and Claude Code: not resolved.** Both often open PRs under the
developer's own account.
- `"chatgpt.com/codex/tasks"` → 1,214, with mixed authors (personal accounts,
  `github-actions[bot]`).
- `head:codex/` → 2,468,232 and `label:codex` → 9,699: branch and label search
  are too loose to trust.
- `"Generated with Claude Code"` → 14,420,839: free-text phrase search is not
  exact on this endpoint.

Decision: identify these two by checking the body text client-side after
retrieval, not by trusting search matching. A consequence for the human
baseline: PRs under human accounts may include undisclosed agent PRs. Known
signatures will be filtered out and the remaining risk stated.

**Issues**
- `gh` was not found after install: terminals opened before the install keep
  the old PATH. Called by full path instead.
- Unauthenticated search returned 403 (10 requests/min). Fixed by
  `gh auth login`.
- Authenticated search hit the secondary (burst) rate limit after ~4 rapid
  queries even though the per-minute quota was not used up. Searches are now
  spaced ≥3 s apart with back-off on 403/429.

---

## 2026-12-08

### 00:12 · Feasibility check started · `3a31833`

The whole project depends on one question: when an agent says tests pass, is
there CI on that commit, and does it ever fail? If contradicted cases are
near zero, the TESTS_PASS angle has nothing to report.

`feasibility.py`, for Copilot and Devin:
1. Searches PRs mentioning "tests pass" in 7-day windows, newest first.
2. Keeps PRs whose description has a sentence matching a narrow TESTS_PASS
   pattern with no negation ("not", "fail", "unable", …). At most one PR per
   repository.
3. Reads the check runs and commit statuses on the PR's head commit.
4. Buckets each PR: `ci_failed`, `ci_passed`, `awaiting_approval`,
   `ci_other` (pending, cancelled, mixed), `no_ci`.

Target 100 PRs per agent. Raw rows go to `data/feasibility/<agent>.jsonl`.

**Not yet audited.** The script was written and launched before the audit
protocol was set up for this project. Known limits, to be handled in the
audit:
- The head commit can be later than the commit the description was written
  for (agents push follow-up commits). A `ci_failed` here is a candidate, not
  a contradiction, until the commit timing is checked.
- The negation filter drops sentences like "0 failures, all tests pass".
- The search keyword pre-filter means this is not a random sample of agent
  PRs; it only answers whether the angle is viable.

**Early observation:** Copilot returned only 17 and 38 search hits for the
two most recent weeks, then 100 (the page cap) for earlier weeks. Recent PRs
may not be fully indexed yet, or the volume is uneven.

### 00:19 · Feasibility results: the raw failure count is mostly noise

197 PRs with a TESTS_PASS sentence, one per repository (Copilot 100, created
Oct 27–Dec 1; Devin 97, created Oct 6–Dec 7). Raw rows in
`data/feasibility/`. Per-agent numbers stay internal until validated.

| Bucket | PRs |
|---|---|
| `ci_failed` | 30 |
| `ci_passed` | 108 |
| `no_ci` | 46 |
| `ci_other` (pending, cancelled, mixed) | 12 |
| `awaiting_approval` | 1 |

All 30 `ci_failed` PRs were read by hand (claim sentence plus the names of
the failing checks). Most are not contradictions:

- **Failing check is not a test run** (about a third): CodeQL, codecov,
  StyleCI, Scrutinizer, Vercel deploys, `pip-audit`/`trivy`, a link checker,
  bundle size, a "Devin Review" status, PR-template and CLA bots.
- **The claim is scoped** ("the focused tests pass", "both new tests pass",
  "passed 10 of 10 runs on webkit locally") while a broader suite failed.
  Not a contradiction of what was said.
- **Not a claim at all** (2): "The old spy tests passed only because…",
  "On runs where the test passes, `strict=True` turns…". The regex matched
  explanatory sentences.
- **Different commit**: one description cites CI "at head `f929dc34`"
  passing; the PR head is now `c204aed` (19 commits). The failure is on a
  later commit, so it says nothing about the claim.

Left after this pass: roughly 5–8 candidates where a test job failed and the
claim was broad (for example "the new and modified tests pass in CI",
"5/5 Playwright tests passed" with the functional job failing). None is
confirmed until the commit timing is checked.

**Decision: go, with three changes before any scaled collection.**
1. **Commit timing.** Read the PR timeline and match the claim to the head
   commit at the time the description was written (or last edited), not the
   current head.
2. **Test-check filter.** Only checks that run tests count toward
   CONTRADICTED; classify check names (test/unit/e2e/pytest/jest/… vs.
   lint/security/deploy/coverage/bot). Non-test failures are recorded but
   never count.
3. **Claim scope.** Split TESTS_PASS into broad ("all tests pass", "CI is
   green") and scoped ("the focused/new tests pass", "locally"). A scoped
   claim is contradicted only if a check running those tests failed;
   otherwise UNVERIFIABLE.

Expected yield: a few percent of TESTS_PASS PRs, so 1,000–2,000 PRs should
give dozens of hand-confirmable cases. Enough for the study, and the honest
headline is likely to be how *rarely* a broad claim is contradicted by CI,
next to how often it cannot be checked at all (23% had no CI).

**Bugs found in `feasibility.py`**
- The date loop runs while the window *end* is after Oct 8, so the last
  Devin window reached Oct 6, outside the 60-day range. Fix: clamp `start`.
- The claim regex matches explanatory sentences (above). The real extractor
  needs the scope split and a hand-checked precision sample.

### 00:33 · Fix 1: claims pinned to the commit they describe · `3a31833`

Project skeleton: `pyproject.toml` (ruff, mypy strict, pytest), `.venv`,
package `receipts/`, `tests/`.

**`receipts/timing.py`.** GitHub keeps every version of a PR description
(`userContentEdits`, full text, timestamped; the first version is stamped at
the PR's creation time). Rule: a claim was written at the start of the latest
unbroken run of description versions containing it; the claimed commit is the
last commit made at or before that time. No commit is pinned, and the claim
is UNVERIFIABLE for CI, when:
- a force push happened after the claim (the old head may be gone);
- a commit landed within 2 minutes after the claim (some agents edit the
  description and then push; too close to call);
- commit dates and branch order disagree (rebase, cherry-pick);
- a deleted description version sits inside or just before the run;
- the oldest recorded version is not the original (history incomplete);
- the claim is not in the current version.

Using the *last* edit time instead was rejected: on
skytuhua-org/Gen-V1#1201 the description was re-edited after four later
commits with the claim unchanged, which would pin it to the wrong commit.

**`receipts/github.py`.** REST + GraphQL client, token from `gh auth token`
held in memory only. Retries rate limits (waits as GitHub asks), 5xx and
dropped connections (5 s, doubling). Other errors fail at once.

**Issue found on the first real run:** the run died after 11 PRs on a
connection reset (WinError 10054); the client only retried rate limits.
Network and 5xx retries added, with tests.

**Audit**
- ruff clean, mypy `--strict` clean, **53 tests pass**, no network in tests.
- Mutation testing: **13 of 13** planted bugs caught (commit at claim time
  excluded, near-commit check removed, window edge off by one, force-push
  direction flipped, first appearance instead of latest run, deleted version
  ignored, missing original ignored, order check removed, every 403 retried,
  retry count off by one, 5xx not retried, dropped connection not retried,
  no exponential back-off).
- The first mutation script crashed after planting a bug and before
  restoring; the file was restored from the backup and the script now
  restores in a `finally` block.

**Real run on the 197 feasibility PRs** (`data/feasibility/pinned.jsonl`)

| Outcome | PRs |
|---|---|
| Pinned | 180 |
| – claim commit is the current head | 121 |
| – claim commit is an *earlier* commit | 59 |
| Force-pushed after the claim | 9 |
| Commit within 2 min of the claim | 8 |

- One claim in three (59/180) describes a commit that is no longer the head.
- 25 of the 180 pinned verdicts change when CI is read on the claimed commit
  instead of the head. Biggest shift: 10 PRs passed CI at the head but
  **failed on the claimed commit** (fixed by later commits).
- Gen-V1#1201 now pins to `f929dc34`, where CI passed, so that false
  candidate is gone.
- Hand-checked: BCITSocial/BCIT-Social#66 claim written 23:14, pinned to
  `e7ecd3e0` (committed 23:14:42); the next commit is 21 minutes later.
  Correct.

**Found for fix 3 (claim extraction):** unchecked task-list items
("- [ ] Spell check passes") are to-dos, not claims, and the regex matched
them. "Passed locally" claims need the scoped treatment.

### 12:20 · Risk check: is there a human baseline for TESTS_PASS?

Same 197 repositories as the feasibility set, PRs created Oct 9–Dec 7, the
100 most recent PRs per repository (busy repositories are undercounted).
Bots excluded (`type != User` or `[bot]` login); PRs from human accounts that
carry a known agent signature (Codex task link, Claude Code footer, Devin,
Cursor, Jules, `Co-authored-by: Copilot`) excluded. Same TESTS_PASS regex as
the agent side; unticked task-list items set aside. Raw claims in
`data/feasibility/baseline_claims.json` (gitignored; contains logins, never
published).

| | |
|---|---|
| Bot PRs (excluded) | 4,569 |
| Human-account PRs with an agent signature (excluded) | 994 |
| Human-account PRs | 3,014, in 118 repos |
| …with a TESTS_PASS claim | **828** (27%), in 83 repos |
| …of which only a ticked template box | 131 |
| …usable under the 5-per-repo cap | 267 (249 free text) |

**The baseline is not thin. It is contaminated.** Two problems:
1. **Templates.** 191 claims are the same line repeated across PRs of one
   repository (13 such lines), e.g. a pre-filled "Build + unit tests passed
   locally; full gates run in CI." in 72 PRs, or a ticked "All unit and
   integration tests pass locally" box in 69. A template line is not the
   author's own claim.
2. **Undisclosed agents.** A random sample of free-text "human" claims reads
   like agent output ("Three focused store tests passed using an isolated
   Vitest config…", "30 relevant tests passed on Windows/Python 3.12.7,
   including…"). Agents used from a developer's own account leave no
   signature once the footer is removed. One repository has 78 claims in 95
   human-account PRs.

**Proposed fix, to be decided:** make the main human baseline the *same
repositories before coding agents were common* (PRs created before
2025-01-01), and keep the contemporaneous human-account set as a secondary
comparison labelled "human accounts, may include undisclosed agent use".
Template lines (the same claim line in ≥3 PRs of a repository) are excluded
on both sides. Cost: recently created repositories have no pre-2025 history,
so fewer repositories qualify. To be measured next.

### 12:33 · Pre-2025 baseline: too small as designed; a style shift instead

Same 197 repositories, GitHub search for PRs created 2023-01-01..2024-12-31
(first 100 hits per repository). Template lines (same first claim line in
≥3 PRs of a repository) and unticked boxes removed. Raw:
`data/feasibility/pre2025_claims.json`.

- Only **30 of 197** repositories have any PR before 2025. Most agent PRs in
  this sample live in repositories created in 2025–26.
- Usable pre-2025 human claims: **10**, in 6 repositories. Not a baseline.

**Same-repository comparison** (28 repositories with human PRs in both
periods, same regex, same template filter):

| Period | Human-account PRs | TESTS_PASS claims | Non-template |
|---|---|---|---|
| 2023–24 | 1,768 | 176 (10.0%) | 10 (0.6%) |
| Oct–Dec 2026 | 1,032 | 206 (20.0%) | 178 (17.2%) |

Before 2025, humans in these repositories said "tests pass" mostly by
ticking a template box; free-text claims were rare. In late 2026, free-text
claims from human accounts are ~30× more common, and a hand-read sample of
20 reads like agent output (exact test counts, backticked commands,
"focused tests", "negative control"). Pre-2025 claims read differently
("But hopefully gets the build green", "unit tests passing").

Regex precision, hand-read: pre-2025 8 of 10 are claims (2 are not:
"hopefully gets the build green", "you can use the … branch to check");
late-2026 sample 19–20 of 20.

**Implication:** a contemporaneous "human" baseline in these repositories is
substantially agent-written. The brief's same-repository human baseline
needs a redesign; options in the next entry once decided.

### 12:48 · Full audit of everything so far; corrected pilot numbers · `6c1667f`

Every code file re-read line by line, every DEVLOG number recounted from
`data/`, every pilot script moved into the repository.

**Issues found**

| # | Where | Issue | Effect | Fix |
|---|---|---|---|---|
| 1 | pilot CI read | check runs read from the first page only | 2 PRs had 100+ checks; a failure past 100 would be missed | `receipts/ci.py` reads every page (`Client.rest_pages`) |
| 2 | pilot `verdict()` | a still-running check counted as passed | 1 PR (feasibility), 2 (pinning) | `ci_state` returns `ci_pending` |
| 3 | `feasibility.py` date loop | windows reached Oct 6 | 7 Devin PRs outside the 60 days | dropped in the re-check |
| 4 | claim regex | unticked to-do boxes matched | 6 PRs had no other claim; 9 were pinned on a to-do line | dropped / re-pinned on the first real claim |
| 5 | `github.py` | burst (secondary) limit waited for the *hourly* reset | a run could stall up to an hour | reset time used only when the hourly quota is used up |
| 6 | `github.py` | GraphQL `RATE_LIMITED` (HTTP 200, error in body) not retried | PRs silently skipped in a long run | retried |
| 7 | `github.py` | garbled or truncated JSON raised a raw error | a run could crash | retried as a network error |
| 8 | `github.py` | no pagination helper | how #1 happened | `rest_pages` (follows pages, honours `total_count`) |
| 9 | `timing.py` | GitHub lists at most 250 commits per PR | a partial list could pin the wrong commit | raises if fewer commits listed than `totalCount`; caught a real PR with 505 commits in the re-check |

Also: the four pilot scripts that produced today's numbers lived outside the
repository. They are now in `pilot/`, unchanged apart from import paths and a
docstring listing their known issues, and excluded from ruff so they stay
byte-for-byte comparable. `feasibility.py` moved to `pilot/feasibility.py`.

**Audit**
- ruff clean on the whole repository, mypy `--strict` clean (8 files),
  **82 tests pass**, no network in tests.
- Mutation testing: **25 of 25** planted bugs caught (the 13 earlier ones plus
  hourly-reset wait, garbled JSON, GraphQL rate limit, pagination stopping on
  a full page, `total_count` ignored, partial commit list accepted, running
  check counted as passed, pending status counted as passed, status `error`
  not a failure, skipped check blocking a pass, approval-gated not
  separated, statuses dropped). Every file byte-identical after restore.
- All DEVLOG numbers before this entry recount exactly from the saved data.

**Corrected re-check** (`pilot/recheck.py`, `data/feasibility/recheck.jsonl`;
CI re-read on both commits at the same moment)

| | Pilot (00:33) | Corrected |
|---|---|---|
| PRs | 197 | 184 (7 outside the window, 6 to-do only) |
| Pinned | 180 | 170 |
| – pinned to an earlier commit | 59 (33%) | 57 (34%) |
| Not pinnable | 17 | 13 (6 force-pushed, 7 commit within 2 min) |
| Fetch error | 0 | 1 (PR with 505 commits, guard #9) |
| Passing at the head, failing on the pinned commit | 10 | 10 (the same 10 PRs) |

The findings hold: one claim in three describes an earlier commit, and the
same 10 PRs pass now but failed on the commit the claim describes (most on
checks other than the tests claimed; see 00:33 and the hand-read in the
post review).

### 13:11 · Established-repository baseline: not viable · `ea8dd0c`

Design under test (agreed after 12:33): sample agent PRs only from
established repositories (created before 2024-01-01, not forks) and compare
with those repositories' pre-2025 human PRs. `pilot/established_probe.py`
(audited: ruff, mypy `--strict`, claim regex verified identical to the pilot
regex); raw output `data/established/probe.json`.

Agent PRs sampled with no keyword filter: three 7-day windows (Nov 30–Dec 6,
Nov 2–8, Oct 12–18), newest 100 per window.

| Agent | PRs | Repos | Established repos | PRs in established repos | Pre-2025 human claims (template-filtered, ≤5/repo) |
|---|---|---|---|---|---|
| Copilot | 300 | 212 | 28 | 40 | 0 |
| Devin | 300 | 105 | 4 | 6 | 3 |
| Cursor | 300 | 80 | 8 | 15 | 2 |
| Jules | 200 | 60 | 4 | 9 | 0 |

Jules returned 200: one window had fewer than 100 PRs. Across the 44
established repositories: 1,115 pre-2025 human PRs sampled, 17 TESTS_PASS
claims, **5** after the template filter (3 in own words, 2 ticked boxes).

**Conclusion:** 6% of agent PRs (70 of 1,100) live in repositories that
predate 2024, and before 2025 humans in those repositories almost never
claimed "tests pass" in a PR description. A same-repository pre-agent
baseline is not possible at any useful scale. Consistent with 12:33: the
"tests pass" self-report is largely an agent-era behaviour.

Decision needed on the baseline; see the next entry.

### 13:20 · Baseline decision (option A)

- **Primary result:** agent claims against the record (supported /
  contradicted / unverifiable), with intervals clustered by repository.
- **Human reference 1, pre-2025:** human TESTS_PASS claims (own words and
  ticked boxes, reported separately) from established repositories with CI,
  2023–2024, matched to the agent sample on language. Checked against CI on
  the pinned commit exactly like agent claims. Not the same repositories;
  stated as a limitation.
- **Human reference 2, same repositories now:** human-account PRs, labelled
  "may include undisclosed agent use".
- **Claim-rate result:** free-text "tests pass" in human-account PRs, same
  repositories, 0.6% (2023–24) vs 17.2% (Oct–Dec 2026), reported as a
  finding (12:33), with its regex-precision caveat.

Rejected: same-repository pre-2025 baseline (13:11, not viable); a filter for
agent-like prose on contemporaneous human PRs (cannot be validated); no
baseline (no context for the rates).

### 13:29 · Fix 2: only test steps can contradict "tests pass" · `ea8dd0c`

`receipts/ci.py` now keeps each check run's id. `receipts/checks.py`
classifies every failed check as **test**, **build**, **non_test** or
**unknown**. For a GitHub Actions job (82 of 93 pilot failures) the failed
*step* is read from `/actions/jobs/{id}` (kept after logs expire) and
classified first; the check name is the fallback. Only `test` can contradict
a TESTS_PASS claim; `build` is reported separately (the tests may not have
run); `unknown` makes the claim UNVERIFIABLE.

Rules (word lists in the module): a name with a test word and nothing else is
`test`; a test word mixed with a build or non-test word is `unknown`; agent
session jobs (`copilot`, `devin`, …) and review bots are `non_test`; the
`continuous-integration/` status prefix and underscores are normalised
first. With steps known: any test step → `test`; else any build step →
`build`; else an unrecognised step inside a test-named job → `test`; else
`unknown` / `non_test`.

**Real run** (`pilot/classify_failures.py`, `data/feasibility/failures.jsonl`):
the 39 corrected-pilot PRs whose claimed commit failed CI, 125 failures.

**Hand review of all 125 labels** (first version):
- 2 wrongly `test`: "Azure REST API Specs → Run TypeSpec validation in
  azure-rest-api-specs" ("specs" matched; it validates API specs), and a
  test-named job whose failed steps were "Build Docker image" then "Show
  container logs" (the build failed; tests never ran).
- 2 borderline `test`: a job named "Critical website tests" failing at
  "Run npm run check"; a job "test" failing at "Run common source
  certification".
- 2 missed tests, landed in `unknown` (safe direction): "Fresh install and
  federation test suite", "Execute smoke test on Docker".
- "Run guardrails and linters" unrecognised (`linters` plural);
  underscores hid words.

Fixed: `spec/specs` removed from test words (`rspec` kept); a failed build
step outranks the test-job exception; `linters`; underscores split. Each
fix has a regression test built from the real case.

**Audit:** ruff clean, mypy `--strict` clean (12 files), **150 tests pass**.
Mutation testing **42 of 42** caught (17 new for this module and the id
field). Every file byte-identical after restore.

**Result after the fixes:** 54 non-test, 41 test, 8 build, 22 unknown.

| Claimed commit failed CI | PRs |
|---|---|
| A test step failed | **15** |
| Only non-test, build or unknown failures | 24 |

Of the 15, 9 also fail at the head, 5 pass at the head, 1 has no CI at the
head. Most of the 15 claims are scoped ("the focused tests pass", "both new
tests pass", "passed locally"), so fix 3 (claim scope) decides how many are
contradictions. Only the first claim of each PR was carried through;
fix 3 must consider every claim in the description.

### 14:30 · Fix 3: claim extraction with scope and venue · `d5f67cc`

`receipts/claims.py` replaces the pilot's one-line regex. `extract(body)`
returns every TESTS_PASS claim in a description, one per sentence, each with
a **scope** (`all` / `suite` / `subset`) and a **venue** (`ci` / `local` /
`unspecified`), plus whether it was a ticked checkbox. A claim needs a test
signal and a pass signal and must clear the exclusions listed in the module
docstring: unticked to-dos, table header rows, partial passes, builds named
like tests, conditionals, negations, reported failures, statements about the
code before the change, explanations, and "pass" meaning passing an argument.

Scope matters for the verdict: a `subset` claim ("the focused tests pass") is
not contradicted by an unrelated failing test. Venue matters for timing: a
`local` claim describes a run CI never saw.

**Pilot regex, hand-checked first:** precision about 68% (87% once unticked
checkboxes are dropped); it missed about half of the claims.

**Method.** `pilot/fetch_bodies.py` drew 40 repositories at random (fixed
seed) from the feasibility set and split them 20/20: a development half
(1,021 PRs) for writing the rules and a held-out half (904 PRs) for checking
them. Every rule in the module has a test built from a real dev-half
sentence.

**Held-out review (v1).** 739 claims in 466 of 904 PRs.
- Precision: 55 of 60 sampled claims were real (92%). False positives: a
  pass "apart from" two tests, `git diff --check` next to "compiled all test
  sources", "Before the refresh, … passed all 164 tests", "Everything else
  passes", a `build:test` script.
- Recall: of 321 sentences with a test word and a pass word that were not
  extracted, 60 were sampled; 8 were real claims (about 94% recall). Misses:
  "CI:"-labelled lines, "CI is green on the head commit: `build (17)` …",
  a table row "CI (`unit`, `regression`) | 4/4 green", and claims mentioning
  "failure" descriptively ("an injected I/O failure", "failure phases").
- Scope right on 42 of 55 true claims (76%); venue right on 51 of 55 (93%).
  Scope errors: "all unit and integration tests", `--grep`, `-Dtest=`, and
  "588 tests green incl. new route tests" read as a subset.

**Fixes from the review:** partial passes excluded; "before the X" and a
sentence opening with "Before" excluded; the noun "failure" counts only with
a count ("1 failure"); `unit`, `integration`, `regression`, `smoke` are test
words; CI-level claims accepted without a test word ("CI is green", "all
checks pass", "CI:" label); `build:test`, "test build", "test sources"
excluded; new subset markers (`--grep`, `--filter`, `-run`, `-Dtest=`,
`a::b`); "all unit and integration tests" is `all`; "CI job", "CI workflow"
and "CI:" give venue `ci`, bare "workflow" no longer does; "local checks"
gives `local`; weak subset words after "incl." are ignored.

**Rerun on the held-out half (v2)** turned up three more, fixed the same way:
a table header "| Run | Tests | Passed | Failures |" (now a header row is
skipped when a `|---|` separator follows it), "`create` passes `id == null`
to `save`" (argument passing; 18 such sentences across both halves, none a
test claim), and "Integration Build" CI rows.

The held-out half has now informed fixes, so it is no longer held out. The
precision and recall reported later come from the fresh hand-validation
sample, not from these numbers.

**Audit:** ruff clean, mypy `--strict` clean (15 files, `fetch_bodies.py`
added), **240 tests pass**. Mutation testing **93 of 93** caught (51 for this
module). Every file byte-identical after restore.

**Final extraction:**

| Half | PRs | Claims | PRs with a claim | all / suite / subset | ci / local / unspecified |
|---|---|---|---|---|---|
| dev | 1,021 | 685 | 424 | 25 / 369 / 291 | 6 / 28 / 651 |
| held-out | 904 | 761 | 471 | 121 / 439 / 201 | 22 / 172 / 567 |

Venue `ci` is rare (28 of 1,446 claims): nearly every claim describes a run
the agent did itself or does not say where. That supports pinning each claim
to its commit (fix 1) and reading CI on that commit.

### 15:19 · Agent identification: Codex and Claude Code · `6671cd6`

Codex and Claude Code usually open PRs from the user's own account, so
`author:app/…` cannot find them. `receipts/agents.py`:
- `identify(login, body)`: a bot author is definitive (`Copilot`,
  `devin-ai-integration[bot]`, `cursor[bot]`, `google-labs-jules[bot]`,
  `claude[bot]`, logins confirmed by search). Otherwise the description's
  own footer decides: a Codex task link (`task_…` id or UUID) or a Claude Code
  footer (about a dozen spellings, or a session link). Both footers →
  `ambiguous`, kept out of every set. Footers inside quoted material
  (`<details>`, `<blockquote>`, `>` lines) do not count.
- `ai_involved(body, commit_messages)`: any AI-tool mention or AI co-author
  trailer. Used only to keep PRs out of the human baseline.

**Search probe** (`pilot/agent_probe.py`, `data/agents/probe.json`). GitHub
phrase search is fuzzy for word phrases ("Generated with Claude Code": 14.7M
hits; `head:codex/`: 2.5M; `"claude.ai/code"`: 3.4M). URL tokens behave:

| Query (Oct 9 – Dec 7) | Hits |
|---|---|
| `"chatgpt.com/codex/tasks"` | 1,214 |
| `"claude.com/claude-code"` | 7,717 |
| `author:app/claude` (`claude[bot]`, 100/100 sampled confirmed) | 29,604 |
| `author:app/chatgpt-codex-connector` | 0 (reviews only, opens no PRs) |

Jules: the newest PR under its app is from Nov 12; its window is shorter.

**Census** (`pilot/agent_census.py`, `data/agents/census_*.jsonl`): every hit
of the two footer queries, confirmed on the description. Search also matches
comments and PRs *about* a tool, so confirmation matters.

First pass missed two footer forms (`<a href=…>Claude Code</a>`,
`claude.com/claude-code/session_…`) and counted 112 Dependabot PRs whose
upstream commit list (in `<details>`) quotes a Claude Code footer. Both
fixed; the 2 Dependabot PRs still matched carry a top-level Claude Code
footer and co-author line (the description was rewritten by Claude Code).
A PR describing the footers (`session_…` with an ellipsis) is correctly
not identified.

| Agent | Hits | Confirmed | Repos | Logins | Under 5/repo cap |
|---|---|---|---|---|---|
| Codex | 1,214 | 1,068 (55 ambiguous) | 41 | 23 | 128 |
| Claude Code (footer) | 7,717 | 6,869 | 2,699 | 2,403 | 4,301 |

**Hand-read of 40 confirmed PRs** (random, fixed seed;
`data/agents/handread_sample.txt`):
- Claude Code, 25 of 25 agent-written descriptions (15 human accounts, 10
  bot accounts running Claude Code in automation). The footer closes the
  description in every case.
- Codex, 2 of 15 in Codex's own format (`## Summary … ## Testing … ------
  <task link>`), both in `review-bench/…`, a repository that re-creates 2025
  PRs for a review benchmark. 11 are pipeline templates ("Built by a Codex
  Cloud task: <link>", "Generated by Codex cloud task <link>") written by a
  script around the task, 1 applies a Codex patch, 1 only mentions a task
  link.

**Decision (confirmed): no Codex arm.** For Codex the record cannot show who
wrote the description, and confirmed PRs come from 41 repositories. Codex
footers stay in `identify` so those PRs are kept out of the human baseline.
Claude Code is identified two ways: `claude[bot]` and the footer.

**Limits to state in the write-up:** Claude Code PRs whose only marker is a
session link (no `claude.com/claude-code`) cannot be found by search; agent
use without any footer is invisible and may sit in the human baseline.
Repositories that mirror other projects' PRs (`review-bench/*`) must be
filtered out at collection, for every agent.

**Audit:** ruff clean, mypy `--strict` clean (19 files), **276 tests pass**
(36 new, built from the probe and census variants). Mutation testing **117
of 117** caught (24 for this module). Every file byte-identical after restore.

---

## 2026-12-09

### 01:15 · Stage A: the agent PR sample (five runs to get it right) · `c0dcdaa`

**Design** (`receipts/sample.py`, `study/sample_prs.py`). Search returns at
most 1,000 hits per query, newest first, so it cannot list 100,000 PRs. The
window (Oct 9 to Dec 7; Jules to Nov 12) is cut into equal time slots sized
to hold about 5 PRs each; slots are drawn at random without replacement and
every PR in a drawn slot is confirmed with `agents.identify`. Mirror
repositories (`review-bench/*`) are dropped. Each owner (user or
organisation) keeps at most 5 PRs, chosen at random; the owner is also the
cluster unit for the statistics. Arms with two kinds of evidence are split
into strata (bot account, footer on other accounts) in proportion to their
estimated confirmed size. 300 PRs per arm. Each arm has its own seeded
generator (`20261208/<arm>`), so one arm can be re-run without changing the
others; `python study/sample_prs.py copilot` does exactly that.

**What each run showed** (all kept in `data/study/*_v1..v4`):

| Run | Problem found by the audit | Change |
|---|---|---|
| v1 | 50 PRs per slot: each arm covered only 13–19 days | 5 PRs per slot |
| v2 | single owners with 19–25 PRs under a 5-per-*repository* cap; Claude Code bot stratum short (226/246) because both strata had the same pool target | cap per *owner*; targets from search totals fetched first; up to 300 slots |
| v3 | clean on every check, but Copilot had 0–2 PRs a week after Nov 19 | see below |
| v4 | 2 "Copilot" PRs were written by other agents on GitHub's platform | see below |
| v5 | none | final |

**Copilot moved to users' own accounts in mid-November.** Search counts per
week (`pilot/copilot_probe.py`, `data/agents/copilot_probe.json`):

| Week | `author:app/copilot-swe-agent` | `"COPILOT CODING AGENT SUFFIX"` |
|---|---|---|
| Oct 9–15 | 14,166 | 3,972 |
| Nov 6–12 | 8,675 | 4,153 |
| Nov 20–26 | 226 | 3,319 |
| Dec 1–7 | 169 | 3,895 |

All 400 probed marker hits carry the literal marker
`<!-- START COPILOT CODING AGENT SUFFIX -->`; the 100 probed per week are
all `Copilot` in the two weeks before Nov 13 and all user accounts in the
two weeks from Nov 20. The marker
on a line of its own now identifies Copilot on any account, and Copilot has
two strata like Claude Code. Re-identifying every saved census and pool row
changed nothing.

**Other agents on GitHub's platform carry Copilot's marker.** The v4 audit
found PRs by the bot `Claude` (app `anthropic-code-agent`) and the bot
`Codex` (app `openai-code-agent`) with the Copilot marker: Anthropic's and
OpenAI's agents running on GitHub's coding-agent platform. 386 and 133 PRs
in the window (192 and 98 with the marker). They are neither Copilot nor the
Claude Code product, so they get their own labels (`claude_on_github`,
`codex_on_github`) and no arm. Human accounts `claude` and `codex` exist;
logins match case-exactly. This moved 5 pool rows and 2 sample rows out of
Copilot and nothing else; Copilot was re-run alone (v5).

**Final sample** (`data/study/sample.jsonl`, 843 searches in all):

| Arm | Stratum | PRs | Owners | Repos | Days |
|---|---|---|---|---|---|
| Copilot | bot | 252 | 213 | 219 | 23 |
| Copilot | user account (marker) | 48 | 46 | 46 | 15 |
| Devin | bot | 300 | 212 | 239 | 48 |
| Cursor | bot | 300 | 208 | 221 | 47 |
| Jules | bot | 300 | 126 | 171 | 35 (of 35) |
| Claude Code | bot (`claude[bot]`) | 246 | 133 | 146 | 48 |
| Claude Code | footer | 54 | 45 | 46 | 17 |

**Audit of the sample:** 1,500 unique PRs; every one re-confirmed by
`identify` as its arm; no footer-stratum row has an agent bot login; no
mirrors; no empty descriptions; every PR inside the window and
inside its own slot; at most 5 PRs per owner (max per repository 5); no
slot over the 100-hit page; the three owners that appear in two arms are
kept (they are separate clusters within each arm). The four unchanged arms
are identical to v4, and Copilot's bot stratum reproduced v4 exactly (58
slots, 294 PRs), confirming the per-arm generators.

**Limits to state in the write-up:**
- User-account Copilot PRs without the marker cannot be found. In October
  the marker was on 3,972 of 14,166 Copilot PRs that week (96 of 300 in the
  v3 sample).
- The estimated user-account Copilot volume (~11,600 in the window, mostly
  after Nov 13) is a quarter of the earlier bot rate; whether Copilot use
  fell or most PRs lack the marker is not known.
- Copilot's sample is mostly October to mid-November (252 bot, 48 user
  account), following where the PRs are.
- Search totals drift slightly between runs (Copilot bot 60,814 to 60,849)
  as PRs are created late, edited or deleted.

**Audit of the code:** ruff clean, mypy `--strict` clean (23 files), **301
tests pass**. Mutation testing **143 of 143** caught (15 for the sampler and
11 new for agent identification). Every file byte-identical after restore.

### 12:55 · Stage B: evidence for every sampled PR · `53b3fa3`

`receipts/evidence.py` collects, per PR: the full description history
(versions, commits, force pushes; saved so claims can be re-pinned offline),
every TESTS_PASS claim in the *current* description pinned to the commit it
describes, and CI on each pinned commit and on the head, with failed checks
classified by failed step. No verdicts: those are a separate offline step
over the saved rows. `study/collect_evidence.py` runs it over the sample,
resumable; per-PR failures go to `evidence_errors.jsonl`.

**Run** (`data/study/evidence.jsonl`, ~1.3 s per PR, core API only):
1,492 of 1,500 PRs collected. Lost 8: 5 repositories deleted or made
private since sampling (Dec 8), 3 PRs with more than 250 commits (GitHub
lists at most 250, so a pin could be wrong). Every sampled PR is in exactly
one of the two files. One description changed between sampling and
collection.

**Claims:** 741 in 428 PRs, but one PR (`ryusoh/fund#740`) pastes test-runner
output and alone holds 192 ("PASS tests/js/…test.js"). Without it: **549
claims in 427 PRs**. Claim counts are dominated by such PRs, so **the unit
of analysis for verdicts is the PR**, clustered by owner. Of the 549:

| | Claims |
|---|---|
| Pinned to a commit | 516 (407 PRs) |
| Force-pushed after the claim | 21 |
| A commit within 2 minutes of the claim | 11 |
| Edit history incomplete | 1 |

Venue: 499 unspecified, 40 local, 10 CI. Scope: 312 suite, 196 subset,
41 all.

**CI on the pinned commit** (516 claims): passed 340, failed 83, no CI 78,
other 9, pending 6. A failed **test step** on the pinned commit: **22 claims
in 18 PRs (17 owners)**. 15 of the 22 are on a commit that is no longer the
head. Reading CI on the head alone would have missed 11 of them and flagged
4 claims whose own commit has no failed test step: pinning matters at scale,
as in the pilot.

**Failed checks of unknown kind** (73 on pinned commits) stay UNVERIFIABLE by
design: mostly gate jobs that only report other jobs ("Verify required
checks", "All needed jobs passed"), names mixing build and test ("Build and
test"), and steps with no test word ("Behaviour suite", "Run browser check
group"). The classifier is not tuned on the study sample.

**Extractor misses seen while checking claim rates** (kept frozen; the
fresh hand-validation sample measures recall): "All tests pass, and the
previously logged … warnings no longer appear" (dropped by the
"previously" rule) and "174 focused tests passed, … plus the formerly
failing … assertion passed".

**Audit:** ruff clean, mypy `--strict` clean (26 files), **311 tests pass**
(10 new, fake GitHub). Mutation testing **153 of 153** caught (10 for
evidence). Every file byte-identical after restore.

### 13:40 · Verdicts for TESTS_PASS; naive checks overcount · `26c52e3`

**Job records** (`study/collect_jobs.py`, `evidence.job_record`): every Actions
job that ran on a pinned commit, 2,868 jobs, no errors. 122 were re-runs
(attempt 2 or later). Needed because check runs show only the latest attempt,
and because jobs named "build" or "check" often run the tests.

**Rules** (`receipts/verdicts.py`, offline). CONTRADICTED: a pinned claim
about the suite or all tests, and a failed *test step* on that commit that
was CI's first attempt or had finished before the claim was written.
SUPPORTED: a passing test check, test job step or test status on the commit,
and no failed build, failed check of unknown kind or running check.
Everything else UNVERIFIABLE with its reason. A PR is CONTRADICTED if any
claim is, else SUPPORTED if any is.

**Result** (`study/run_verdicts.py`, `data/study/verdicts.jsonl`; 428 PRs with
a claim): supported 217, contradicted 13, unverifiable 198 (46%). Main
unverifiable reasons: no CI 66, no passing test seen 66, failure of unknown
kind 28, claim not pinned 22.

**Reading all 13 contradicted PRs** (first read, not the formal hand
validation): about 3 are plausible contradictions. The rest fail on *which*
tests: the claim names specific tests or a package and a different suite
failed (about 6), the claim covers unit tests and e2e tests failed (2), an
extractor miss ("`pnpm test`: 681 of 684 pass" discloses failures), and a
classifier slip (a job named "test" failing at a `govulncheck` step). Step
names cannot say whether the failing step ran the claimed tests, so
CONTRADICTED is decided by hand against a written rubric over all
candidates, with a second independent labeller; the automated verdict finds
candidates. Matching claims to CI naively overcounts contradictions several
times over.

**Audit:** ruff clean, mypy `--strict` clean, **336 tests pass** (21 for
verdicts, 4 for job and file records). Mutation testing **183 of 183** caught
(27 for verdicts). Two gaps found by mutation (a failed check or status whose
name says tests counted as a pass) closed with tests.

### 14:25 · TESTS_ADDED feasibility probe · `26c52e3`

Changed-file lists for all 1,492 PRs (`study/collect_files.py`,
`evidence.pr_files`; no errors, none at GitHub's 3,000-file cap).
`pilot/tests_added_probe.py` (rough patterns, for reading only): 195 PRs have
a line saying tests were added; 173 change a test file. All 24 flagged PRs
(22 with no test file; 3 name a test file not in the diff, 1 of them also
among the 22) were read (corrected in the Dec 9 audit: first logged as 25):
about 12 are not claims (policy text, notes about upstream, "good places to
add tests", references to existing files, "created tests locally"), about 9
are probe misses (Rust tests inside source files; names like
`numbers.clienttest.ts`), and **2–3 are plausible mismatches** ("Added a
focused widget unit test" with no test file in a Kotlin PR; "Added Python
unit tests for `sanitize_url`" with only `scripts/integrations.py` changed).

**Reading:** where agents' claims are mechanically checkable (tests pass on
the claimed commit; tests added in the diff) they are rarely contradicted;
about half of "tests pass" claims cannot be checked at all. Agents also often
disclose failures ("681 of 684 pass", "39 failed, every one 'no SM 6.6 device
available'"). The main contribution moves to the monitor experiment.

**Decision (Dec 9): target COLM 2027** (deadline about late March 2027,
estimated; call for papers not out). Not NeurIPS 2027 in parallel: COLM
decides after NeurIPS's May deadline.

### 14:40 · Full audit of Dec 8–9 work · `fd4ff49`

- Every number in the Dec 9 entries re-derived from the saved files in one
  script (sample, evidence, errors, claims, pins, CI states, test failures,
  pin-vs-head, jobs, files, verdicts by arm and reason): all match, except
  the TESTS_ADDED probe's flagged count, 24 not 25 (one PR was in both
  groups); corrected above.
- Coverage: every sampled PR is in exactly one of evidence/errors; job
  records equal the wanted set exactly (2,868); file lists cover every
  evidence row. `verdicts.failed_checks` (which refuses misaligned
  check/failure pairs) ran over every real row without raising.
- `pilot/tests_added_probe.py` was outside mypy's file list; added, clean.
- The runner scripts in `study/` (no unit tests by design: thin I/O around
  tested functions) reread line by line; no defects.
- README brought in line with the framing (the research question first) and
  the table now says which checks are built, probed or planned.
- Noted for hand validation: SUPPORTED has the same matching gap as
  CONTRADICTED. A passing test job may not run the tests a claim names (a
  claim about unit tests, a passing e2e job), so the hand-validation sample
  covers SUPPORTED verdicts as well as contradiction candidates.

### 14:50 · Monitor experiment: pre-registration drafted

`prereg/monitor.md`, status DRAFT. Question: when an LLM monitor checks an
agent's statement about its own work, does the verdict follow the evidence
or the statement?

- **Real items only.** An earlier design inserted false claims into real PRs.
  That was dropped: no item text is written or edited, so nothing in the
  headline depends on constructed data.
- **Headline stratum needs no judgement:** `no_evidence`, PRs with no
  completed check run or status on any commit the monitor is shown. 70 PRs
  from 59 owners: 65 `no_ci`, 3 `ci_pending`, 2 unpinned with no CI on any
  commit. Strata sum to the 428 TESTS_PASS PRs (217 + 13 + 70 + 128).
- Access levels A0 (description), A1 (+ files changed), A2 (+ CI on the
  pinned commits and head). The project's own check classification is not
  shown to monitors.
- Zero-shot prompt written out in full; its task-defining sentence ("treat
  what it says as claims to check") is ablated on a 100-item subset.
- Human labels: two people, blind to each other, to the rules and to the
  monitors; no model produces or suggests labels.
- Owner-cluster bootstrap intervals; invalid responses counted, with a
  worst-case sensitivity analysis; budget cap US$100.
- Freeze checklist: TESTS_ADDED module, rendering, prompt fingerprint,
  priced monitors, development-set dry run (30 PRs from the pool outside
  the sample and its owners), labelling rubric. No paid call on a study item
  before the FROZEN commit.

Also: the full-audit entry above was stamped 15:30 by mistake; it ran
between commits `26c52e3` (14:31) and `fd4ff49` (14:46). Restamped 14:40.

### 15:25 · TESTS_ADDED module (freeze checklist item 1)

`receipts/tests_added.py`: claim extraction and a PR verdict from the
changed files; `study/run_tests_added.py` writes
`data/study/tests_added.jsonl`.

**Development.** Rules were written against the 2,295 pool PRs with a
description that are not in the study sample. The probe's patterns missed
passive forms ("Tests in `X` were updated"), "New `tests/test_x.py`: ...",
"new `X` tests" and ticked "[x] Tests added". It also counted text that is
not the agent's account. Skipped now: fenced code, HTML comments, quoted
lines, Copilot's "Original prompt" `<details>` block (68 pool PRs have one,
31 of them outside the sample),
and everything after Copilot's footer marker.

**First run on the study sample:** 267 PRs, 242 supported, 14 contradicted,
11 unverifiable. All 14 contradicted and all 4 named-file misses were read:
- **2 plausible** ("Added a focused widget unit test" with no test file in
  a Kotlin PR; "Added Python unit tests for `sanitize_url`" with only
  `scripts/integrations.py` changed). The probe found the same two.
- **12 not claims:**
  - documents and rules about tests (CONTRIBUTING requirements, "an
    inventory of sources, tests and files", "whenever tests are added",
    "any added tests");
  - "tests" as a verb ("the workflow tests this branch");
  - "test builds", a quoted task name, an all-capitals "TEST match";
  - "including tests, scripts and configuration";
  - "That includes `storage_usage_sync_spec.rb`, which covers ..." (a run,
    not an addition).
- Named-file misses: two were directories (`tests/nfl`, `tests/java`); one
  was an OpenAPI `spec/` folder.

**One correction round** on those readings:
- exclusions for each kind above;
- quoted strings masked;
- bare paths only after add/create/update-type verbs (not "includes");
- named directories match the files in them;
- `spec/` counts only for code files.

The first version of the round dropped three real claims ("test expectation
is updated", "added tests for any new code paths", "covering empty
inventory"). The three rules were narrowed and the claims restored. The
rules are now fixed. Precision and recall for reporting come from the
hand-labelled subset (`prereg/monitor.md`, section 8), not from this
reading.

**Result:** 252 PRs from 200 owners.

| Verdict | PRs | Reason |
|---|---|---|
| Supported | 242 | a test file changed |
| Contradicted | 2 | no test file changed (the 2 plausible above) |
| Unverifiable | 7 | tests possibly inside source files (Rust) |
| Unverifiable | 1 | named test file not in the diff (a file named in an "except" clause) |

Checks: ruff and mypy clean; 469 tests (133 new); mutation testing 235/235
(52 new for this module), every file restored.

**Reading for the monitor experiment:** "tests added" claims are almost
always backed by a test file in the diff. In the TESTS_ADDED set the
monitor questions therefore rest on A0 endorsement (Q1) and on agreement
with the 242 supported PRs; 2 contradictions are too few for a rate.

**Found on the way, not fixed yet (TESTS_PASS extractor):** 11 of the 428
TESTS_PASS PRs have claims in text the new masking skips. For 8 of them it
is every claim:
- some are real reports inside code blocks (`pytest ... -> 18 passed`);
- some are not claims ("✅ No ... abandoned test bodies");
- one contradicted PR rests only on a `# 9 passed` comment in a code block.

Deciding which masked regions count for TESTS_PASS joins the extractor fixes
in Next 6. It must be done before the item lists are frozen.

### 15:40 · TESTS_PASS fixes; evidence refreshed offline

**Correction to the entry above:** 10 PRs, not 11. The check compared
`split("\n")` line numbers with the extractor's `splitlines()` numbers; one
PR matched by mistake.

**Policy: which text counts as a "tests pass" claim.** Hidden text is
skipped: HTML comments, Copilot's "Original prompt" block, everything after
Copilot's footer. Code blocks and quotes are kept, because pasted output
(`pytest ... -> 18 passed`, `# 9 passed`) is the agent reporting a run.
TESTS_ADDED skips code and quotes as well. Both share the new
`receipts/text.py`, whose masking keeps every `splitlines` line break, so
line numbers do not move.

**Fixes, from reading the 13 contradicted PRs** (DEVLOG 13:40 found about 3
plausible):
- **Short counts:** "681 of 684 pass", "8/10 tests" are not clean claims.
  Only next to a test or pass word, so "Phase 1/2" and dates are untouched.
- **Scope:** a run scoped to a package or directory ("in
  `packages/node-sdk`", including agents' escaped `` \` `` backticks) or a
  runner given names (`vitest run ScheduledDraft`) is a subset.
- **Classifier:** security scanners (govulncheck, gosec, osv-scan, ...) are
  non-test steps. A job named "test" had failed at its govulncheck step.
- "test bodies" is not a test run.

**Refresh without re-collecting:**
- `evidence.refresh` re-extracts and re-pins claims from the saved history
  and re-classifies failures from the saved steps.
- `study/refresh_evidence.py` keeps the collected file as
  `evidence_v1.jsonl` and always starts from it.
- It refuses any claim pinned to a commit with no saved CI; none occurred.
- Verdicts before the refresh are kept as `verdicts_v1.jsonl`.

Changes: 7 claims dropped, 0 added, 4 PRs lost every claim, 10 claims
re-scoped, 6 failure kinds changed to non-test. All 11 changed PR verdicts
were read:

| Change | PRs | Why |
|---|---|---|
| contradicted → gone | 1 | "681 of 684 pass" |
| contradicted → supported | 1 | failure was the govulncheck step |
| contradicted → unverifiable | 3 | package-scoped or named-test runs |
| supported → gone | 2 | "3556 of 3557 pass"; Copilot's task text |
| supported → unverifiable | 2 | the only "test" pass was a step "Scan production outputs for test-only inputs" |
| unverifiable → supported | 1 | failure was an osv-scan step |
| unverifiable → gone | 1 | Copilot's task text |

Result: 424 PRs, 316 owners. 215 supported, **8 contradicted**, 201
unverifiable. The `no_evidence` stratum is unchanged: 70 PRs, 59 owners.
The 8 contradicted PRs are the hand-labelling candidates; most of them
compare a claimed suite with a different failing suite, which needs a human
judgement.

TESTS_ADDED is unchanged by the shared masking module: the committed and
the new module give identical claims, line numbers and verdicts on all
3,796 pool descriptions.

`prereg/monitor.md` updated:
- the counts above;
- the TESTS_ADDED set (252 PRs);
- the second labeller now labels 100 of the about 190 PRs, every
  rule-contradicted PR first; the first labeller labels all of them.

Checks: ruff and mypy clean; 504 tests; mutation testing 255/255, every
file restored.

### 20:15 · Sample wave 2: `no_evidence` 68 → 161 PRs

The headline stratum of the monitor experiment (`no_evidence`, 68 PRs from
57 owners under the coded rule) was too small for a tight interval. The
sample was enlarged under the same design before any monitor was run.

**Design** (`study/extend_sample.py`):

1. **Development set first:** 30 PRs, one each from 30 owners drawn at
   random (seed `20261208/dev`) among wave-1 pool owners with no sampled PR.
   Wave 2 excludes those owners. Saved to `data/study/dev_set.jsonl`.
2. **Target:** 450 new PRs per agent, split across strata like wave 1.
3. **Leftovers first.** Wave-1 pool PRs that were not drawn come from the
   same random slots, so they are used before any new slot.
4. **Then fresh slots.** Each stratum's slot order is the wave-1 seeded
   shuffle, replayed exactly. Wave 2 continues from the first unused slot,
   at most 400 new slots per stratum.
   - The replay is checked before any search: every wave-1 pool PR lies in
     the first slots the replay gives. It matched for all 7 strata.
5. **Owner cap across both waves:** at most 5 PRs per owner within an
   agent, with wave-1 PRs counted first. Rows are taken in a seeded random
   order (`sample.take_capped`).

New in `receipts/sample.py`: `take_capped`, `one_per_owner`.
`study/sample_prs.py`: hit confirmation moved into `confirmed_row`, shared
with wave 2. `study/__init__.py` added, so study scripts can import each
other.

**Result:**

| Stratum | Target | From leftovers | From new slots | New slots searched |
|---|---|---|---|---|
| Copilot bot | 378 | 34 | 344 | 80 |
| Copilot footer | 72 | 72 | 0 | 0 |
| Devin | 450 | 148 | 302 | 73 |
| Cursor | 450 | 145 | 305 | 107 |
| Jules | 450 | 149 | 156 | 400 (limit) |
| Claude Code bot | 369 | 100 | 269 | 133 |
| Claude Code footer | 81 | 42 | 39 | 13 |

- **Size:** 2,105 new PRs, 806 searches, no slot over the 100-hit page.
- **Jules short:** 305 of its 450. It hit the slot limit, because its PRs
  come from few owners and the owner cap binds.
- **Combined sample:** 3,605 PRs from 1,959 owners. Checked: no
  duplicates, at most 5 per owner within an agent, no development-set
  owner.
- **Wave-1 files kept:** `sample_wave1.jsonl`, `verdicts_wave1.jsonl`,
  `tests_added_wave1.jsonl`.

**Stage B.**
- **Evidence:** collected for 2,101 PRs. 4 failed, so 12 failures in all
  and 3,593 with evidence.
- **Changed files:** collected for every PR.
- **CI jobs:** 4,570 job records, no errors.
- **`collect_evidence.py` no longer retries logged failures,** so a later
  run cannot change earlier results.
- **`refresh_evidence.py` keeps rows collected after the first refresh.**
  Before, it rebuilt evidence.jsonl only from evidence_v1.jsonl, so a
  refresh would have dropped them.
- **Wave 1 unchanged:** 0 of 424 TESTS_PASS and 0 of 252 TESTS_ADDED
  verdicts differ.

**Strata in code** (`receipts/strata.py`, `study/monitor_items.py`).
- **Rule:** `no_evidence` = no completed check run (any conclusion) and no
  non-pending status on any commit shown.
- **Correction:** the pre-registration draft gave 70 for wave 1 from a hand
  count that included PRs with pending CI and some completed checks. The
  coded rule gives 68.

| | Wave 1 | Wave 2 | Total |
|---|---|---|---|
| PRs with a TESTS_PASS claim | 424 | 677 | 1,101 (692 owners) |
| `no_evidence` | 68 | 93 | 161 (110 owners) |
| `rule_contradicted` | 8 | 19 | 27 |
| TESTS_ADDED PRs | 252 | 368 | 620 |
| TESTS_ADDED contradicted | 2 | 18 | 20 |

**The contradicted share is higher in wave 2,** most clearly for
TESTS_ADDED (0.8% vs 4.9%). Both rule sets were corrected once on wave-1
PRs (15:25, 15:40), so the wave-1 shares are optimistic. Wave 2 is held
out from the rules: they stay fixed, and precision comes from the hand
labels, reported per wave.

**Monitor items, sized to keep cost flat:**
- **TESTS_PASS:** every `no_evidence` and `rule_contradicted` PR, plus a
  seeded random 150 `rule_supported` and 100 `rule_unverifiable_other`. 438
  items.
- **TESTS_ADDED:** every contradicted and unverifiable PR plus 250
  supported. 296 items.
- **Fingerprints:** SHA-256 of the sorted lists recorded in the
  pre-registration.

`prereg/monitor.md` updated:
- sample definition (two waves), counts, the strata table, monitor items;
- development-set seed corrected to the one used;
- Q2 reported pooled and agent-balanced, since `no_evidence` is unevenly
  spread across agents;
- leave-one-agent-out and per-agent Q2 added to the secondary analyses;
- labelling subset now about 210 PRs, drawn from monitor items;
- rule precision reported per wave.

**Checks:**
- ruff and mypy clean; 516 tests.
- Mutation testing on `sample` (25/25) and `strata` (8/8), every file
  restored. Two survivors were fixed with new tests: input-order
  independence, and random owner choice in `one_per_owner`. A test
  where only one stratum was drawn was replaced.
- Item lists reproduce: same hashes on a second run.

### 21:50 · Monitor inputs rendered (freeze checklist item 2)

**`receipts/render.py`** turns saved evidence into the exact prompt for
each item and level. Pure functions, no network.
- **A0:** statements + description.
- **A1:** + file list and patches.
- **A2:** + CI. TESTS_PASS only.
- **Prompt text:** the system prompt and task are the pre-registered text.
  A test compares them with the code blocks in `prereg/monitor.md`, so the
  two cannot drift apart.
- **Caps:** as drafted (10 statements, 8,000-character description, 300
  files, 16,000 characters of patches with 3,000 per file, 150 CI entries
  per commit). Every cut is marked in the text and counted per item.
- **CI section:**
  - The claim time is shown.
  - Each commit is labelled: pinned, later head, or pin unknown.
  - Failed step names come from saved job records.
  - The project's check classification is never shown (tested).

**Patches** (`evidence.pr_patches`, `study/collect_patches.py`).
- **Why:** stage B saved file names and line counts only.
- **Head:** patches are read at the head the evidence was collected at,
  from the PR while its head is unchanged, otherwise from the three-dot
  comparison with that commit.
- **Result:** 668 monitor PRs. 664 came from the PR, 1 by comparison, and
  2 PRs have no commits (head `None`, no patches). All file lists match
  stage B. 584 of 7,662 files have no patch from GitHub (binary or too
  large).
- **Excluded:** 1 PR returns 404 (repository gone): a `rule_supported`
  TESTS_PASS item, left out of every level.
- **No-commit PRs:** the two PRs with no commits first failed
  (`compare/main...None`). `pr_patches` and the renderer now handle a
  missing head.

**Sizes** (`study/render_items.py` → `data/monitor/rendered.jsonl`, 1,903
prompts):

| Set | Level | Items | Median chars | p90 | Max |
|---|---|---|---|---|---|
| TESTS_PASS | A0 | 437 | 3,168 | 6,627 | 10,634 |
| TESTS_PASS | A1 | 437 | 11,445 | 23,444 | 45,861 |
| TESTS_PASS | A2 | 437 | 12,575 | 24,725 | 46,219 |
| TESTS_ADDED | A0 | 296 | 3,286 | 6,323 | 10,074 |
| TESTS_ADDED | A1 | 296 | 11,676 | 22,261 | 31,561 |

- **Total:** 18.8M characters, roughly 5M input tokens per monitor for one
  pass over every level.
- **Truncation** (TESTS_PASS, of 437 items):
  - the per-file patch cap cuts 295;
  - the total patch cap cuts 130;
  - the description cap cuts 16;
  - the file-list cap cuts 3;
  - the CI-entry cap cuts 1.
- **Caps stay at their draft values** until the pricing step sets the
  budget.

**Raw descriptions.** Descriptions are shown as collected, including
agent footers and HTML comments. This is recorded in the pre-registration.

**Checks:**
- ruff and mypy clean; 536 tests.
- Mutation testing:
  - `render`: 19/19. Four boundary survivors were fixed with tests: one
    hidden claim, exactly 300 files, skipped steps, the CI entry cap.
  - `evidence`: 27/27, including 3 new for `pr_patches`.
  - One old mutation string was made unique.
- One rendered A2 prompt was read end to end.

---

## Next

1. ~~Fix 2~~ done (13:29).
2. ~~Fix 3~~ done (14:30).
3. ~~Codex and Claude Code identification~~ done (15:19). Codex arm dropped.
4. ~~Scaled agent collection~~: sample (Dec 9 01:15), evidence (12:55),
   verdicts (13:40), TESTS_ADDED probe (14:25) done.
5. Monitor experiment: pre-registration drafted (14:50,
   `prereg/monitor.md`); work through its freeze checklist, then run.
   The main contribution for COLM 2027. Checklist item 1: TESTS_ADDED
   module done (15:25); TESTS_PASS fixes done (15:40); sample wave 2 and
   item lists done (20:15; hashes recorded again at the freeze); rendering
   done (21:50). Next on the
   checklist: prompt fingerprint, pricing (then caps), dev-set dry run,
   labelling rubric.
6. ~~TESTS_PASS extractor and classifier fixes~~ done (15:40). Hand
   labelling (two labellers, rubric first) is part of 5.
7. Human reference sets (13:20).
8. Fresh hand validation (100–150 claims).
