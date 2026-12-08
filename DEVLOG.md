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

### 00:12 · Feasibility check started · `eadefb2`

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

### 00:33 · Fix 1: claims pinned to the commit they describe · `eadefb2`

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

## Next

1. **Human baseline size (risk check).** Count how often human-authored PRs
   in the same repositories make a TESTS_PASS claim. If it is rare, the
   baseline for this claim type is thin and must be reported as such.
2. **Fix 2: test-check filter.** Only checks that run tests can contradict a
   TESTS_PASS claim.
3. **Fix 3: claim scope.** Broad vs scoped claims; unchecked task-list items
   are not claims.
4. Codex and Claude Code identification.
5. Scaled collection: sample agent PRs first, extract claims second.
