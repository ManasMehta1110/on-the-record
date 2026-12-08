"""Which agent opened a PR, and whether a "human" PR shows AI involvement.

Two kinds of evidence, in order:

1. The author is an agent's GitHub App (definitive): Copilot, Devin, Cursor,
   Jules, and Claude Code through the Claude GitHub App (`claude[bot]`).
2. The description carries an agent's own footer. Codex and Claude Code
   usually run from the user's account, so the author is a human login:
   - Codex: a Codex task link, `chatgpt.com/codex/tasks/task_…` or a UUID.
   - Claude Code: "Generated with/by Claude Code" in any of its spellings
     ("[Claude Code](…)", "[[Claude Code](…)](…)", "<span>Claude Code</span>",
     "<a href=…>Claude Code</a>", "Claude Code (…)"), or a session link
     (`claude.ai/code/session_…`, `claude.com/claude-code/session_…`).
   A description with both footers is AMBIGUOUS and kept out of every set.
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

BOT_LOGINS = {
    "Copilot": COPILOT,
    "devin-ai-integration[bot]": DEVIN,
    "cursor[bot]": CURSOR,
    "google-labs-jules[bot]": JULES,
    "claude[bot]": CLAUDE_CODE,
}

# Candidate queries (add "is:pr created:<window>"). Body-signature queries
# return false hits from comments and from PRs about the tool.
SEARCH = {
    COPILOT: ["author:app/copilot-swe-agent"],
    DEVIN: ["author:app/devin-ai-integration"],
    CURSOR: ["author:app/cursor"],
    JULES: ["author:app/google-labs-jules"],
    CODEX: ['"chatgpt.com/codex/tasks"'],
    CLAUDE_CODE: ["author:app/claude", '"claude.com/claude-code"'],
}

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
