"""Masking for PR descriptions: blank out text that is not the agent's own
account before any claim matching, keeping every line break so line numbers
stay the same (`str.splitlines` numbering).

`mask_hidden` blanks text a reader of the PR never sees as the agent's report:
- HTML comments (invisible on the PR page; templates hide prompts there);
- `<details>` blocks whose summary names a prompt, conversation or issue
  (Copilot repeats its task there as "Original prompt");
- everything after Copilot's footer marker (product boilerplate).

`mask_code_and_quotes` also blanks fenced code blocks and quoted lines (">").
TESTS_ADDED uses both: nobody writes "added tests" inside a code block, and a
quoted line is someone else's text. TESTS_PASS uses `mask_hidden` only:
pasted test output in a code block ("18 passed") is the agent reporting a run.
"""

from __future__ import annotations

import re

_COMMENT = re.compile(r"<!--.*?-->", re.S)
_DETAILS = re.compile(r"<details\b[^>]*>(?P<inner>.*?)</details>", re.S | re.I)
_SKIP_SUMMARY = re.compile(r"<summary\b[^>]*>[^<]*?(prompt|conversation|issue)", re.I)
_COPILOT_SUFFIX = re.compile(r"<!--\s*START COPILOT CODING AGENT SUFFIX\s*-->")
_FENCE = re.compile(r"^\s*(```|~~~)")
# Every character str.splitlines() breaks on.
_NOT_BREAK = re.compile(r"[^\n\r\x0b\x0c\x1c\x1d\x1e\x85\u2028\u2029]")


def blank(text: str, start: int, end: int) -> str:
    """text[start:end] replaced by spaces, line breaks kept."""
    return text[:start] + _NOT_BREAK.sub(" ", text[start:end]) + text[end:]


def mask_hidden(body: str) -> str:
    """Body with comments, prompt blocks and Copilot's footer blanked."""
    m = _COPILOT_SUFFIX.search(body)
    if m:
        body = blank(body, m.start(), len(body))
    for m in list(_COMMENT.finditer(body)):
        body = blank(body, m.start(), m.end())
    for m in list(_DETAILS.finditer(body)):
        if _SKIP_SUMMARY.search(m.group("inner")):
            body = blank(body, m.start(), m.end())
    return body


def mask_code_and_quotes(body: str) -> list[str]:
    """Lines of the hidden-masked body with fenced code (fence lines
    included) and quoted lines emptied; an unclosed fence runs to the end, as
    GitHub renders it."""
    lines = mask_hidden(body).splitlines()
    fenced = False
    for i, line in enumerate(lines):
        if _FENCE.match(line):
            fenced = not fenced
            lines[i] = ""
        elif fenced or line.lstrip().startswith(">"):
            lines[i] = ""
    return lines
