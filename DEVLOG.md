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

### 12:48 · Full audit of everything so far; corrected pilot numbers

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

---

## Next

1. **Human baseline: decide the pre-2025 design** (12:20 entry) and measure
   how many repositories have pre-2025 human PRs with TESTS_PASS claims.
2. **Fix 2: test-check filter.** Only checks that run tests can contradict a
   TESTS_PASS claim.
3. **Fix 3: claim scope.** Broad vs scoped claims; unchecked task-list items
   are not claims.
4. Codex and Claude Code identification.
5. Scaled collection: sample agent PRs first, extract claims second.
