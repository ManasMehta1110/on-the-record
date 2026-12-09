"""Sampling tests (all constructed; no network)."""

from __future__ import annotations

import random
from collections import Counter
from datetime import UTC, datetime, timedelta

import pytest

from receipts import sample as s

START = datetime(2026, 10, 9, tzinfo=UTC)
END = datetime(2026, 12, 8, tzinfo=UTC)  # exclusive: the window ends Dec 7


def rows(spec: dict[str, int]) -> list[dict[str, str]]:
    return [
        {"repo": repo, "url": f"https://github.com/{repo}/pull/{i}"}
        for repo, n in spec.items()
        for i in range(n)
    ]


def test_is_mirror() -> None:
    assert s.is_mirror("review-bench/konturio_disaster-ninja-fe")
    assert s.is_mirror("Review-Bench/x")
    assert not s.is_mirror("review-bench-fan/x")
    assert not s.is_mirror("octo/review-bench")


def test_slot_length() -> None:
    assert s.TARGET_PER_SLOT == 5
    # 60 days, 60,000 PRs: 5 per slot -> 1/12,000 of the span = 7.2 minutes.
    assert s.slot_length(START, END, 60_000) == timedelta(seconds=432)
    # 1,200 PRs -> 1/240 of the span = 6 hours
    assert s.slot_length(START, END, 1_200) == timedelta(hours=6)
    assert s.slot_length(START, END, 3) == END - START  # fewer than one slot's worth
    assert s.slot_length(START, END, 5) == END - START
    assert s.slot_length(START, END, 10**9) == s.MIN_SLOT
    # whole seconds, so search qualifiers stay exact
    assert s.slot_length(START, END, 7_717).microseconds == 0


def test_slots_cover_without_overlap() -> None:
    length = timedelta(hours=7)
    got = list(s.slots(START, END, length, random.Random(1)))
    assert len(got) == (60 * 24) // 7  # 205 whole slots; the partial one is dropped
    assert len(set(got)) == len(got)
    for lo, hi in got:
        assert lo >= START and hi < END
        assert hi - lo == length - timedelta(seconds=1)
        assert (lo - START) % length == timedelta(0)
    # consecutive slots touch: last second of one + 1 s = first of the next
    firsts = sorted(lo for lo, _ in got)
    assert firsts[1] - firsts[0] == length


def test_slots_are_shuffled_and_seeded() -> None:
    length = timedelta(hours=1)
    a = list(s.slots(START, END, length, random.Random(7)))
    b = list(s.slots(START, END, length, random.Random(7)))
    assert a == b
    assert a != sorted(a)


def test_slots_span_shorter_than_length() -> None:
    short = START + s.MIN_SLOT - timedelta(seconds=1)
    assert list(s.slots(START, short, s.MIN_SLOT, random.Random(1))) == []
    exact = list(s.slots(START, START + s.MIN_SLOT, s.MIN_SLOT, random.Random(1)))
    assert exact == [(START, START + s.MIN_SLOT - timedelta(seconds=1))]


def test_owner() -> None:
    assert s.owner("CatCorner22/site") == "catcorner22"
    assert s.owner("a/b/c") == "a"


def test_cap_per_owner() -> None:
    got = s.cap_per_owner(rows({"a/x": 9, "b/y": 5, "c/z": 2}), 5, random.Random(3))
    assert Counter(r["repo"] for r in got) == {"a/x": 5, "b/y": 5, "c/z": 2}
    assert [r["url"] for r in got] == sorted(r["url"] for r in got)


def test_cap_is_per_owner_across_repos() -> None:
    # One owner spreading an agent over many repos (v2: 19-25 PRs per owner).
    data = rows({"org/a": 3, "org/b": 3, "ORG/c": 3, "solo/d": 2})
    got = s.cap_per_owner(data, 5, random.Random(1))
    per_owner = Counter(s.owner(r["repo"]) for r in got)
    assert per_owner == {"org": 5, "solo": 2}


def test_cap_per_owner_is_random_and_seeded() -> None:
    data = rows({"a/x": 40})
    one = s.cap_per_owner(data, 5, random.Random(1))
    assert one == s.cap_per_owner(list(reversed(data)), 5, random.Random(1))  # input order
    picks = {tuple(r["url"] for r in s.cap_per_owner(data, 5, random.Random(i))) for i in range(5)}
    assert len(picks) > 1
    # not just the first five
    assert one != sorted(data, key=lambda r: r["url"])[:5]


def test_draw() -> None:
    data = rows({"a/x": 3, "b/y": 3})
    assert s.draw(data, 10, random.Random(1)) == sorted(data, key=lambda r: r["url"])
    got = s.draw(data, 4, random.Random(1))
    assert len(got) == 4 and len({r["url"] for r in got}) == 4
    assert got == s.draw(list(reversed(data)), 4, random.Random(1))
    # Input order must not matter, over many seeds (a small case can agree
    # by symmetry).
    big = rows({"a/x": 40})
    shuffled = big[:]
    random.Random(9).shuffle(shuffled)
    for seed in range(20):
        assert s.draw(big, 5, random.Random(seed)) == s.draw(shuffled, 5, random.Random(seed))


def test_allocate() -> None:
    assert s.allocate(300, {"bot": 29_604, "footer": 6_869}) == {
        "bot": 244,
        "footer": 56,
    }  # 243.501 / 56.499
    assert s.allocate(10, {"a": 1, "b": 1, "c": 1}) == {"a": 4, "b": 3, "c": 3}
    assert sum(s.allocate(7, {"a": 5, "b": 3, "c": 2}).values()) == 7
    assert s.allocate(5, {"a": 0, "b": 4}) == {"a": 0, "b": 5}
    with pytest.raises(ValueError):
        s.allocate(5, {"a": 0})


def test_take_capped_respects_existing_counts_and_skips() -> None:
    got = s.take_capped(
        rows({"a/x": 6, "b/y": 6, "c/z": 3, "d/w": 2}),
        100,
        counts={"a": 3, "b": 5},
        k=5,
        rng=random.Random(1),
        skip_owners=frozenset({"d"}),
    )
    held = Counter(s.owner(r["repo"]) for r in got)
    assert held == {"a": 2, "c": 3}  # a fills to 5; b is full; d is skipped
    assert [r["url"] for r in got] == sorted(r["url"] for r in got)


def test_take_capped_updates_counts_across_calls() -> None:
    counts: dict[str, int] = {}
    first = s.take_capped(rows({"a/x": 4}), 100, counts, 5, random.Random(1))
    second = s.take_capped(rows({"a/y": 4}), 100, counts, 5, random.Random(1))
    assert (len(first), len(second), counts) == (4, 1, {"a": 5})


def test_take_capped_stops_at_n_and_is_random_and_seeded() -> None:
    pool = rows({f"o{i}/r": 1 for i in range(50)})
    a = s.take_capped(pool, 10, {}, 5, random.Random(3))
    b = s.take_capped(pool, 10, {}, 5, random.Random(3))
    c = s.take_capped(pool, 10, {}, 5, random.Random(4))
    assert len(a) == 10 and a == b and a != c
    assert a != sorted(pool, key=lambda r: r["url"])[:10]  # not the first n


def test_one_per_owner() -> None:
    pool = rows({"a/x": 3, "a/y": 2, "b/x": 4, "c/x": 1, "d/x": 2})
    got = s.one_per_owner(pool, 3, random.Random(5))
    assert len(got) == 3
    assert len({s.owner(r["repo"]) for r in got}) == 3
    assert got == s.one_per_owner(pool, 3, random.Random(5))
    picks = {r["url"] for i in range(30) for r in s.one_per_owner(pool, 3, random.Random(i))}
    assert len(picks) > 4  # rows within an owner vary, not always the first
    assert len(s.one_per_owner(pool, 10, random.Random(5))) == 4  # fewer owners than n


def test_take_capped_and_one_per_owner_ignore_input_order() -> None:
    pool = rows({"a/x": 3, "b/x": 2, "c/x": 4, "d/x": 1, "e/x": 2})
    mixed = list(reversed(pool))
    assert s.take_capped(pool, 5, {}, 2, random.Random(2)) == s.take_capped(
        mixed, 5, {}, 2, random.Random(2)
    )
    assert s.one_per_owner(pool, 3, random.Random(2)) == s.one_per_owner(mixed, 3, random.Random(2))


def test_one_per_owner_draws_owners_at_random() -> None:
    pool = rows({f"o{i:02d}/r": 1 for i in range(20)})
    owners = {
        frozenset(s.owner(r["repo"]) for r in s.one_per_owner(pool, 3, random.Random(i)))
        for i in range(10)
    }
    assert len(owners) > 1  # not always the first three owners
