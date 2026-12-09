"""Draw the study sample of agent PRs.

GitHub search returns at most 1,000 hits per query and lists newest first,
so it cannot enumerate 100,000 PRs or draw from them uniformly. Instead the
study window is cut into equal time slots and slots are drawn at random
without replacement; every PR in a drawn slot joins the pool. Slot length is
set per stratum so a slot holds about TARGET_PER_SLOT PRs on average, which
keeps most slots under the 100-hit page (a fuller slot yields only its 100
newest PRs; the count of such slots is recorded).

Then: PRs from mirror repositories (which re-create other projects' PRs) are
dropped, each owner (user or organisation) keeps at most PER_OWNER PRs
(chosen at random), and the final sample is a random draw from what remains.
The cap is per owner, not per repository: one owner running an agent across
many repositories shares one setup, and v2 of the sample had single owners
with 19-25 PRs under a per-repository cap (DEVLOG Dec 8). The owner is also
the cluster for the statistics. A partial slot at the
end of the window is never drawn (at most one slot length of time).
"""

from __future__ import annotations

import math
import random
from collections import defaultdict
from collections.abc import Iterator
from datetime import datetime, timedelta
from typing import Any

PER_OWNER = 5
TARGET_PER_SLOT = 5  # small slots spread the sample over many days (v1 used 50: 13-19 days)
MIN_SLOT = timedelta(minutes=5)
# Owners whose repositories re-create other projects' PRs (DEVLOG Dec 8).
MIRROR_OWNERS = frozenset({"review-bench"})


def owner(repo: str) -> str:
    """The owner of "owner/name", lower-cased (GitHub logins ignore case)."""
    return repo.split("/", 1)[0].lower()


def is_mirror(repo: str) -> bool:
    return owner(repo) in MIRROR_OWNERS


def slot_length(start: datetime, end: datetime, total: int) -> timedelta:
    """Slot length so a slot holds about TARGET_PER_SLOT of `total` PRs."""
    span = end - start
    if total <= TARGET_PER_SLOT:
        return span
    length = span * (TARGET_PER_SLOT / total)
    return max(timedelta(seconds=int(length.total_seconds())), MIN_SLOT)


def slots(
    start: datetime, end: datetime, length: timedelta, rng: random.Random
) -> Iterator[tuple[datetime, datetime]]:
    """Whole slots of `length` inside [start, end), in random order, each once.

    Each slot is returned as an inclusive (first, last) pair one second
    apart from the next slot, the form GitHub's `created:a..b` takes.
    """
    n = math.floor((end - start) / length)
    order = list(range(n))
    rng.shuffle(order)
    for i in order:
        lo = start + i * length
        yield lo, lo + length - timedelta(seconds=1)


def cap_per_owner(rows: list[dict[str, Any]], k: int, rng: random.Random) -> list[dict[str, Any]]:
    """At most k rows per owner, chosen at random; output sorted by URL."""
    by_owner: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for r in sorted(rows, key=lambda r: r["url"]):
        by_owner[owner(r["repo"])].append(r)
    kept: list[dict[str, Any]] = []
    for name in sorted(by_owner):
        group = by_owner[name]
        kept.extend(group if len(group) <= k else rng.sample(group, k))
    return sorted(kept, key=lambda r: r["url"])


def draw(rows: list[dict[str, Any]], n: int, rng: random.Random) -> list[dict[str, Any]]:
    """A random n of the rows (all of them if there are fewer), sorted by URL."""
    ordered = sorted(rows, key=lambda r: r["url"])
    if len(ordered) <= n:
        return ordered
    return sorted(rng.sample(ordered, n), key=lambda r: r["url"])


def take_capped(
    rows: list[dict[str, Any]],
    n: int,
    counts: dict[str, int],
    k: int,
    rng: random.Random,
    skip_owners: frozenset[str] = frozenset(),
) -> list[dict[str, Any]]:
    """Up to n rows taken in random order, skipping owners in `skip_owners`
    and owners that already hold k rows. `counts` (rows held per owner) is
    updated in place, so successive calls share one cap. Output sorted by URL.
    """
    order = sorted(rows, key=lambda r: r["url"])
    rng.shuffle(order)
    out: list[dict[str, Any]] = []
    for r in order:
        if len(out) >= n:
            break
        o = owner(r["repo"])
        if o in skip_owners or counts.get(o, 0) >= k:
            continue
        counts[o] = counts.get(o, 0) + 1
        out.append(r)
    return sorted(out, key=lambda r: r["url"])


def one_per_owner(rows: list[dict[str, Any]], n: int, rng: random.Random) -> list[dict[str, Any]]:
    """n owners drawn at random, one random row from each (all owners if
    fewer). Output sorted by URL."""
    by_owner: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for r in sorted(rows, key=lambda r: r["url"]):
        by_owner[owner(r["repo"])].append(r)
    names = sorted(by_owner)
    chosen = names if len(names) <= n else rng.sample(names, n)
    return sorted((rng.choice(by_owner[o]) for o in chosen), key=lambda r: r["url"])


def allocate(n: int, totals: dict[str, int]) -> dict[str, int]:
    """Split n across strata in proportion to their totals (largest remainder)."""
    whole = sum(totals.values())
    if whole <= 0:
        raise ValueError("strata are empty")
    exact = {k: n * v / whole for k, v in totals.items()}
    out = {k: math.floor(x) for k, x in exact.items()}
    by_remainder = sorted(totals, key=lambda k: (-(exact[k] - out[k]), k))
    for k in by_remainder[: n - sum(out.values())]:
        out[k] += 1
    return out
