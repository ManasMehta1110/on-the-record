"""Feasibility probe for TESTS_ADDED claims (step 1 of the Dec 9 plan).

Offline, over data/study/evidence.jsonl and data/study/files.jsonl. For each
PR, a rough pattern finds lines saying tests were added ("Added unit tests
in `tests/test_x.py`"); the PR's diff (at the head) is checked for any test
file, and every backticked path such a line names is looked up in the diff.

Pilot quality: the patterns are deliberately rough and the output is for
reading, not reporting. A real extractor and checker follow only if the
mismatch rate is worth it.

Run from the repository root: python pilot/tests_added_probe.py
Writes data/study/tests_added_probe.jsonl and prints counts by arm.
"""

from __future__ import annotations

import json
import re
from collections import Counter
from pathlib import Path
from typing import Any

DATA = Path("data/study")

ADD = re.compile(
    r"\b(add(?:ed|s|ing)?|wrote|written|writes|creat(?:ed|es|ing)|introduc(?:ed|es)"
    r"|new|extend(?:ed|s)?)\b[^.\n]{0,60}?\b(?:(?:unit|integration|e2e|regression|smoke"
    r"|snapshot|property|end-to-end)[- ])?tests?\b(?!\s+(?:pass|passed|passes|run))",
    re.I,
)
NEG = re.compile(r"\b(no|not|without|didn'?t|did not|n't|none)\b[^.\n]{0,30}\btests?\b", re.I)
UNTICKED = re.compile(r"^\s*(?:[-*+]|\d+\.)\s*\[ \]")
PATH = re.compile(r"`([\w./@-]+\.[A-Za-z0-9]{1,6})`")
TEST_FILE = re.compile(
    r"(^|/)(tests?|__tests__|specs?|testing|e2e|cypress|playwright)(/|$)"
    r"|(^|/)test_[^/]+$|_test\.[A-Za-z0-9]+$|\.(test|spec)\.[A-Za-z0-9]+$"
    r"|(Test|Tests|Spec|IT)\.(java|kt|scala|cs|swift|php|groovy)$|_spec\.rb$",
    re.I,
)


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    with path.open(encoding="utf-8") as f:
        return [json.loads(line) for line in f]


def claim_lines(body: str) -> list[str]:
    out = []
    for raw in body.splitlines():
        s = raw.strip()
        if not s or s.startswith(">") or UNTICKED.match(s):
            continue
        if ADD.search(s) and not NEG.search(s):
            out.append(s)
    return out


def is_test_file(path: str) -> bool:
    return TEST_FILE.search(path) is not None


def main() -> None:
    files = {r["url"]: r for r in read_jsonl(DATA / "files.jsonl")}
    tally: Counter[tuple[str, str]] = Counter()
    out = []
    for r in read_jsonl(DATA / "evidence.jsonl"):
        lines = claim_lines(r["history"]["body"])
        if not lines or r["url"] not in files:
            continue
        f = files[r["url"]]
        changed = [x["filename"] for x in f["files"]]
        tests = [p for p in changed if is_test_file(p)]
        named = sorted({m for s in lines for m in PATH.findall(s)})
        named_tests = [p for p in named if is_test_file(p)]
        missing = [p for p in named_tests if not any(c.endswith(p) for c in changed)]
        kind = "tests_in_diff" if tests else "no_test_file_in_diff"
        if not f["complete"]:
            kind = "diff_incomplete"
        tally[(r["arm"], kind)] += 1
        tally[(r["arm"], "named_test_missing")] += bool(missing)
        out.append(
            {
                "arm": r["arm"],
                "url": r["url"],
                "kind": kind,
                "lines": lines[:3],
                "test_files": tests[:10],
                "named_tests": named_tests,
                "named_missing": missing,
                "n_changed": len(changed),
            }
        )
    with (DATA / "tests_added_probe.jsonl").open("w", encoding="utf-8") as fh:
        for o in out:
            fh.write(json.dumps(o) + "\n")
    for arm in sorted({a for a, _ in tally}):
        print(arm, {k: n for (a, k), n in tally.items() if a == arm})
    print("PRs with a claim line:", len(out))


if __name__ == "__main__":
    main()
