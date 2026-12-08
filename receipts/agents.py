"""Which agent opened a PR, and whether a "human" PR shows AI involvement.

Two kinds of evidence, in order:

1. The author is an agent's GitHub App (definitive): Copilot, Devin, Cursor,
   Jules, and Claude Code through the Claude GitHub App (`claude[bot]`).
2. The description carries an agent's own footer. Codex and Claude Code
   usually run from the user's account, so the author is a human login, and
   so, from mid-November 2026, does the Copilot coding agent (the
   `copilot-swe-agent` app's weekly PRs fell from ~14,000 to ~150; DEVLOG
   Dec 8, stage A):
   - Copilot: its marker comment `<!-- START COPILOT CODING AGENT SUFFIX -->`
     on a line of its own. All 400 probed marker-search hits carry it
     (the search is exact for it), on its own line wherever the stored body
     tail reaches it (398/398). Bot-authored Copilot PRs carry it too, but
     not all of them.
   - Codex: a Codex task link, `chatgpt.com/codex/tasks/task_…` or a UUID.
   - Claude Code: "Generated with/by Claude Code" in any of its spellings
     ("[Claude Code](…)", "[[Claude Code](…)](…)", "<span>Claude Code</span>",
     "<a href=…>Claude Code</a>", "Claude Code (…)"), or a session link
     (`claude.ai/code/session_…`, `claude.com/claude-code/session_…`).
   A description with two agents' footers is AMBIGUOUS and kept out of
   every set.

Third-party agents on GitHub's coding-agent platform run Copilot's harness
and carry Copilot's marker, but they are not Copilot: Claude
(`anthropic-code-agent`, login `Claude`) and Codex (`openai-code-agent`,
login `Codex`). Their bot logins decide first, so they get their own labels
and no arm (386 and 133 PRs in the study window; DEVLOG Dec 9). The human
accounts `claude` and `codex` exist, so logins match case-exactly.
   Footers inside quoted material do not count: `<details>` and
   `<blockquote>` blocks and `>` lines (Dependabot quotes upstream commits
   that carry Claude Code footers).

A mention of an agent is not a footer: PRs about Claude Code, "Created by
<name> and Claude Code", "AI disclosure: … with help from Claude" do not
identify an agent. `ai_involved()` catches those (and commit co-author
trailers) so they can be kept out of the human baseline.

Search queries that find candidates (GitHub phrase search is fuzzy for word
phrases, so every hit is confirmed with `identify`): see SEARCH. Probe
numbers: DEVLOG Dec 8, agent identification.
"""

from __future__ import annotations

import re
from collections.abc import Iterable

COPILOT = "copilot"
DEVIN = "devin"
CURSOR = "cursor"
JULES = "jules"
CODEX = "codex"
CLAUDE_CODE = "claude_code"
AMBIGUOUS = "ambiguous"
# On GitHub's coding-agent platform (no arm).
CLAUDE_ON_GITHUB = "claude_on_github"
CODEX_ON_GITHUB = "codex_on_github"

BOT_LOGINS = {
    "Copilot": COPILOT,
    "devin-ai-integration[bot]": DEVIN,
    "cursor[bot]": CURSOR,
    "google-labs-jules[bot]": JULES,
    "claude[bot]": CLAUDE_CODE,
    "Claude": CLAUDE_ON_GITHUB,
    "Codex": CODEX_ON_GITHUB,
}

# Candidate queries (add "is:pr created:<window>"). Body-signature queries
# return false hits from comments and from PRs about the tool.
SEARCH = {
    COPILOT: ["author:app/copilot-swe-agent", '"COPILOT CODING AGENT SUFFIX"'],
    DEVIN: ["author:app/devin-ai-integration"],
    CURSOR: ["author:app/cursor"],
    JULES: ["author:app/google-labs-jules"],
    CODEX: ['"chatgpt.com/codex/tasks"'],
    CLAUDE_CODE: ["author:app/claude", '"claude.com/claude-code"'],
    CLAUDE_ON_GITHUB: ["author:app/anthropic-code-agent"],
    CODEX_ON_GITHUB: ["author:app/openai-code-agent"],
}

_COPILOT_FOOTER = re.compile(
    r"^[ \t]*<!--\s*START COPILOT CODING AGENT SUFFIX\s*-->[ \t]*\r?$", re.M
)
_UUID = r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"
_CODEX_FOOTER = re.compile(r"chatgpt\.com/codex/tasks/(?:task_\w+|" + _UUID + r")", re.I)
_CLAUDE_FOOTER = re.compile(
    r"Generated\s+(?:with|by)\s+(?:<span>\s*|<a\s[^>]*>\s*)?\[*\s*Claude\s+Code\b"
    r"|claude\.(?:ai/code|com/claude-code)/session_\w+",
    re.I,
)
# Broader: any sign that an AI tool took part. Used only to keep PRs out of
# the human baseline, so false hits cost a little sample, never a wrong label.
_AI_MENTION = re.compile(
    r"\b(?:claude|codex|chatgpt|openai|anthropic|gemini|llm|gpt-?\d"
    r"|github\s+copilot|copilot\s+(?:agent|chat|coding)|cursor\s+(?:agent|ai)|cursor\.com"
    r"|devin\.ai|devin\s+(?:ai|session|run)|jules\.google|aider|windsurf|cline|opencode"
    r"|ai[-\s](?:generated|assisted|assistance|disclosure)|generated\s+(?:with|by)\s+ai)\b",
    re.I,
)
_TRAILER = re.compile(
    r"^co-authored-by:.*\b(?:claude|copilot|codex|cursor|devin|gemini|jules)\b", re.I | re.M
)
# Quoted material: <details>/<blockquote> blocks (innermost first) and > lines.
_BLOCK = re.compile(
    r"<(details|blockquote)\b(?:(?!<(?:details|blockquote)\b).)*?</\1\s*>", re.I | re.S
)
_OPEN_BLOCK = re.compile(r"<(?:details|blockquote)\b.*", re.I | re.S)
_QUOTE_LINE = re.compile(r"^[ \t]*>.*$", re.M)


def _unquoted(body: str) -> str:
    """The description without quoted material."""
    prev = None
    while prev != body:  # innermost blocks first, so nesting unwinds
        prev, body = body, _BLOCK.sub("", body)
    body = _OPEN_BLOCK.sub("", body)  # unclosed, e.g. a body cut at 65,536 chars
    return _QUOTE_LINE.sub("", body)


def footers(body: str) -> set[str]:
    """Agents whose own footer appears in the description, outside quotes."""
    body = _unquoted(body)
    found = set()
    if _COPILOT_FOOTER.search(body):
        found.add(COPILOT)
    if _CODEX_FOOTER.search(body):
        found.add(CODEX)
    if _CLAUDE_FOOTER.search(body):
        found.add(CLAUDE_CODE)
    return found


def identify(login: str, body: str | None) -> str | None:
    """The agent behind a PR, AMBIGUOUS, or None for no agent evidence."""
    if login in BOT_LOGINS:
        return BOT_LOGINS[login]
    found = footers(body or "")
    if len(found) > 1:
        return AMBIGUOUS
    return found.pop() if found else None


def ai_involved(body: str | None, commit_messages: Iterable[str] = ()) -> bool:
    """True if the description mentions an AI tool or a commit has an AI
    co-author trailer. A human-account PR with this is not baseline."""
    if _AI_MENTION.search(body or ""):
        return True
    return any(_TRAILER.search(m) for m in commit_messages)
