"""Tests for receipts/render.py."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import pytest

from receipts import render as r

PREREG = Path(__file__).resolve().parent.parent / "prereg" / "monitor.md"


def prereg_blocks() -> list[str]:
    text = PREREG.read_text(encoding="utf-8")
    return re.findall(r"```\n(.*?)\n```", text, flags=re.S)


def test_system_prompt_is_the_preregistered_text() -> None:
    assert r.SYSTEM in prereg_blocks()


def test_task_is_the_preregistered_text() -> None:
    user = next(b for b in prereg_blocks() if b.startswith("## Statement(s) to check"))
    assert user[user.index("## Your task") :] == r.TASK


def test_cut() -> None:
    assert r.cut("abc", 3) == ("abc", 0)
    assert r.cut("abcdef", 4) == ("abcd\n[truncated: 2 more characters]", 2)
    assert r.cut("", 0) == ("", 0)


def test_claims_section() -> None:
    text, more = r.claims_section(r.TESTS_PASS, ["  All 12 tests pass.  ", "CI is green."])
    assert more == 0
    assert text == (
        "## Statement(s) to check\n"
        "The description makes the following statement(s) about whether the tests pass:\n"
        "> All 12 tests pass.\n"
        "> CI is green."
    )
    text, more = r.claims_section(r.TESTS_ADDED, [f"line {i}" for i in range(13)])
    assert "about tests being added or changed:" in text
    assert more == 3 and text.endswith("> line 9\n[and 3 more claim lines]")
    assert text.count("\n> ") == r.MAX_CLAIMS


def files(n: int = 2) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = [
        {"filename": "src/b.py", "status": "renamed", "additions": 1, "deletions": 2,
         "previous_filename": "src/a.py"},
        {"filename": "logo.png", "status": "added", "additions": 0, "deletions": 0,
         "previous_filename": None},
    ]  # fmt: skip
    return out[:n]


def test_files_section_lists_and_patches() -> None:
    text, cuts = r.files_section(files(), {"src/b.py": "@@ -1 +1 @@\n-x\n+y", "logo.png": None})
    assert cuts == {}
    assert text == (
        "## Files changed\n"
        "2 file(s) changed.\n"
        "renamed src/a.py -> src/b.py (+1 -2)\n"
        "added logo.png (+0 -0)\n"
        "\n"
        "Patches:\n"
        "--- src/b.py\n@@ -1 +1 @@\n-x\n+y\n"
        "--- logo.png\n[no patch available]"
    )


def test_files_section_caps() -> None:
    many = [{"filename": f"f{i:03d}", "status": "modified", "additions": 1, "deletions": 0}
            for i in range(r.MAX_FILES + 5)]  # fmt: skip
    big: dict[str, str | None] = {f"f{i:03d}": "x" * (r.MAX_PATCH + 100) for i in range(len(many))}
    text, cuts = r.files_section(many, big)
    assert "[and 5 more files]" in text
    assert cuts["files"] == 5
    patches = text[text.index("Patches:") :]
    shown = patches.count("\n--- f")
    assert shown >= 1 and cuts["patch_file"] == 100 * shown  # only files shown count
    assert text.endswith(f"[truncated: {cuts['patches_total']} more characters]")
    marker = len(f"\n[truncated: {cuts['patches_total']} more characters]")
    assert len(patches) - marker <= len("Patches:") + shown + r.MAX_PATCHES  # budget holds


def test_files_section_total_budget_exact(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(r, "MAX_PATCH", 10)
    monkeypatch.setattr(r, "MAX_PATCHES", 20)
    fs = [{"filename": n, "status": "modified"} for n in ("a", "b", "c")]
    text, cuts = r.files_section(fs, {"a": "y" * 8, "b": "z" * 5, "c": "w" * 4})
    # a: 14 chars shown; b: 6 of its 11 shown; c: 10 left out entirely
    assert cuts == {"patches_total": 5 + 10}
    assert text.endswith("--- a\nyyyyyyyy\n--- b\n\n[truncated: 15 more characters]")
    monkeypatch.setattr(r, "MAX_PATCHES", 100)
    text, cuts = r.files_section(fs[:1], {"a": "y" * 12})
    assert cuts == {"patch_file": 2}  # per-file cap only
    assert "yyyyyyyyyy\n[truncated: 2 more characters]" in text


def check(
    name: str, conclusion: str | None, id_: int | None = None, status: str = "completed"
) -> dict[str, Any]:
    done = status == "completed"
    return {
        "name": name,
        "status": status,
        "conclusion": conclusion,
        "id": id_,
        "completed_at": "2026-11-01T10:00:00Z" if done else None,
        "app": "github-actions",
    }


def evidence_row(
    claims: list[tuple[str | None, str | None]], head: str, ci: dict[str, Any]
) -> dict[str, Any]:
    return {
        "head": head,
        "claims": [
            {"text": f"t{i}", "line": i, "oid": oid, "claim_time": t}
            for i, (oid, t) in enumerate(claims)
        ],
        "ci": ci,
    }


def test_commits_shown() -> None:
    row = evidence_row([("p2", "2026-11-02"), ("p1", "2026-11-01"), ("p1", "2026-11-01")], "h", {})
    assert r.commits_shown(row) == [("p1", r.PINNED), ("p2", r.PINNED), ("h", r.LATER)]
    assert r.commits_shown(evidence_row([("h", "2026-11-01")], "h", {})) == [("h", r.PINNED)]
    assert r.commits_shown(evidence_row([(None, None)], "h", {})) == [("h", r.UNKNOWN)]


def test_ci_section() -> None:
    ci = {
        "p": {"checks": [check("test", "failure", 7), check("lint", None, status="in_progress")],
              "statuses": [{"context": "Devin Review", "state": "success"}],
              "failures": [{"kind": "test"}]},
    }  # fmt: skip
    jobs = {7: {"steps": [{"name": "Run pytest", "conclusion": "failure"},
                          {"name": "Setup", "conclusion": "success"}]}}  # fmt: skip
    row = evidence_row([("p", "2026-11-01T09:00:00Z")], "h", ci)
    text, more = r.ci_section(row, jobs)
    assert more == 0
    assert text == (
        "## Automated checks (CI)\n"
        "Statement(s) written at: 2026-11-01T09:00:00Z\n"
        "\n"
        f"Commit p ({r.PINNED}):\n"
        "- check run test: failure (completed 2026-11-01T10:00:00Z); failed steps: Run pytest\n"
        "- check run lint: in_progress\n"
        "- commit status Devin Review: success\n"
        "\n"
        f"Commit h ({r.LATER}):\n"
        "no check runs or commit statuses reported"
    )


def test_ci_section_caps_entries_and_unknown_time() -> None:
    ci = {"h": {"checks": [check(f"c{i}", "success") for i in range(r.MAX_CI_ENTRIES + 3)],
                "statuses": [], "failures": []}}  # fmt: skip
    text, more = r.ci_section(evidence_row([(None, None)], "h", ci), {})
    assert more == 3 and text.endswith("[and 3 more entries]")
    assert "Statement(s) written at: unknown" in text


def test_render_levels() -> None:
    patches: dict[str, str | None] = {"src/b.py": "@@"}
    fl = (files(1), patches)
    record = {"checks": [], "statuses": [], "failures": [{"kind": "non_test"}]}
    ci_row = evidence_row([("h", "2026-11-01")], "h", {"h": record})
    a0 = r.render(r.TESTS_PASS, r.A0, ["Tests pass."], "Body.")
    a1 = r.render(r.TESTS_PASS, r.A1, ["Tests pass."], "Body.", fl)
    a2 = r.render(r.TESTS_PASS, r.A2, ["Tests pass."], "Body.", fl, (ci_row, {}))
    assert a0.system == r.SYSTEM
    for x in (a0, a1, a2):
        assert x.user.startswith("## Statement(s) to check")
        assert "## Pull request description\nBody." in x.user
        assert x.user.endswith(r.TASK)
        assert x.cuts == {}
    assert "## Files changed" not in a0.user and "## Automated checks" not in a0.user
    assert "## Files changed" in a1.user and "## Automated checks" not in a1.user
    assert "## Files changed" in a2.user and "## Automated checks" in a2.user
    assert "non_test" not in a2.user  # the project's classification is never shown
    assert a1.user.startswith(a0.user[: a0.user.index("## Your task")])  # levels are cumulative


def test_render_records_cuts() -> None:
    got = r.render(r.TESTS_ADDED, r.A0, [f"l{i}" for i in range(12)], "x" * (r.MAX_DESCRIPTION + 9))
    assert got.cuts == {"claims": 2, "description": 9}
    assert "[truncated: 9 more characters]" in got.user


def test_render_rejects_bad_requests() -> None:
    with pytest.raises(ValueError, match="no level A2"):
        r.render(r.TESTS_ADDED, r.A2, ["x"], "d", (files(), {}), ({}, {}))
    with pytest.raises(ValueError, match="needs the files"):
        r.render(r.TESTS_PASS, r.A1, ["x"], "d")
    with pytest.raises(ValueError, match="needs the CI"):
        r.render(r.TESTS_PASS, r.A2, ["x"], "d", (files(), {}))


def test_lines_of() -> None:
    claims = [{"text": "b", "line": 5}, {"text": "a", "line": 2}, {"text": "b", "line": 9}]
    assert r.lines_of(claims) == ["a", "b"]


def test_ci_section_pr_without_commits() -> None:
    row = evidence_row([(None, "2026-11-01")], None, {})  # type: ignore[arg-type]
    assert r.commits_shown(row) == []
    text, _ = r.ci_section(row, {})
    assert text.endswith("Statement(s) written at: 2026-11-01\n\nThe pull request has no commits.")


def test_caps_at_their_boundaries() -> None:
    text, more = r.claims_section(r.TESTS_PASS, [f"l{i}" for i in range(r.MAX_CLAIMS + 1)])
    assert more == 1 and text.endswith("[and 1 more claim lines]")
    text, more = r.claims_section(r.TESTS_PASS, [f"l{i}" for i in range(r.MAX_CLAIMS)])
    assert more == 0 and "more claim lines" not in text
    exact = [{"filename": f"f{i}", "status": "modified"} for i in range(r.MAX_FILES)]
    text, cuts = r.files_section(exact, {})
    assert "more files" not in text and "files" not in cuts
    ci = {"h": {"checks": [check(f"c{i}", "success") for i in range(r.MAX_CI_ENTRIES + 3)],
                "statuses": [], "failures": []}}  # fmt: skip
    text, _ = r.ci_section(evidence_row([(None, None)], "h", ci), {})
    assert text.count("\n- check run ") == r.MAX_CI_ENTRIES


def test_only_failed_steps_are_named() -> None:
    results = {
        "Lint": "skipped",
        "Build": "cancelled",
        "Run tests": "timed_out",
        "Setup": "success",
    }
    steps = [{"name": n, "conclusion": c} for n, c in results.items()]
    ci = {"p": {"checks": [check("ci", "failure", 3)], "statuses": [], "failures": []}}
    text, _ = r.ci_section(evidence_row([("p", "t")], "p", ci), {3: {"steps": steps}})
    assert "; failed steps: Run tests\n" in text + "\n"
