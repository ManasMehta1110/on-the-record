"""receipts.text: masking keeps line numbers (constructed bodies)."""

from __future__ import annotations

from receipts import text as t

SEPS = [
    "\n",
    "\r\n",
    "\r",
    "\x0b",
    "\x0c",
    "\x1c",
    "\x1d",
    "\x1e",
    "\x85",
    chr(0x2028),
    chr(0x2029),
]


def test_blank_keeps_every_splitlines_break() -> None:
    for sep in SEPS:
        body = f"keep{sep}<!-- a{sep}b -->{sep}keep"
        masked = t.mask_hidden(body)
        assert len(masked.splitlines()) == len(body.splitlines()), repr(sep)
        assert masked.splitlines()[0] == "keep"
        assert masked.splitlines()[-1] == "keep"


def test_mask_hidden() -> None:
    body = "\n".join(
        [
            "a <!-- hidden --> b",
            "<details><summary>Original prompt</summary>task</details>",
            "<details><summary>Test output</summary>shown</details>",
            "<details>",
            "<summary>Conversation summary</summary>",
            "hidden",
            "</details>",
            "<!-- START COPILOT CODING AGENT SUFFIX -->",
            "footer",
        ]
    )
    lines = t.mask_hidden(body).splitlines()
    assert lines[0].split() == ["a", "b"]
    assert lines[1].strip() == ""
    assert "shown" in lines[2]
    assert all(not x.strip() for x in lines[3:])
    assert len(lines) == 9


def test_mask_code_and_quotes() -> None:
    body = "a\n```py\ncode\n```\n> quote\nb\n~~~\nunclosed\nrest"
    assert t.mask_code_and_quotes(body) == ["a", "", "", "", "", "b", "", "", ""]


def test_blank_bounds() -> None:
    assert t.blank("abcdef", 1, 3) == "a  def"
    assert t.blank("ab\ncd", 0, 5) == "  \n  "
