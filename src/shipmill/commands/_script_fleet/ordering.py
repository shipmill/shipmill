"""The queue's order (S-069-7, spec 086): oldest first, or by how many open issues wait on each item"""

import json
from collections.abc import Mapping, Sequence
from dataclasses import replace
from enum import StrEnum

from shipmill.commands._script_fleet.steps import RepoError, StepFailed
from shipmill.commands._script_fleet.waiting import Item
from shipmill.domain.grammar import CHAIN_REF

IMPACT_STEP = "chains.py impact"


class Order(StrEnum):
    """How the queue is ordered: oldest first, or most open issues held first, then oldest"""

    AGE = "age"
    IMPACT = "impact"


def gathered(found: Sequence[tuple[Item, ...] | RepoError]) -> tuple[tuple[Item, ...], tuple[RepoError, ...]]:
    """The repos' reads, in the fleet file's order, as the rows oldest first (a tie to the fleet file's order,
    then the number) and the failed repos' errors"""
    errors = tuple(read for read in found if isinstance(read, RepoError))
    items = [(i, item) for i, read in enumerate(found) if not isinstance(read, RepoError) for item in read]
    items.sort(key=lambda placed: (placed[1].since, placed[0], placed[1].number))
    return tuple(item for _, item in items), errors


def impact_counts(text: str) -> dict[tuple[str, int], int]:
    """How many open issues wait on each item, by its repo in lower case and its number, from what
    `script chains impact --json` printed; anything but its rows fails the walk"""
    try:
        found = json.loads(text)
    except json.JSONDecodeError:
        raise StepFailed(IMPACT_STEP, f"{IMPACT_STEP} printed {text[:200]!r}, not JSON") from None
    if not isinstance(found, dict) or not isinstance(found.get("rows"), list):
        raise StepFailed(IMPACT_STEP, f'{IMPACT_STEP} printed {text[:200]!r}, not {{"rows": [...]}}')
    counts: dict[tuple[str, int], int] = {}
    for row in found["rows"]:
        ref = CHAIN_REF.match(str(row.get("ref"))) if isinstance(row, dict) else None
        held = row.get("held") if isinstance(row, dict) else None
        if ref is None or not isinstance(held, int) or isinstance(held, bool) or held < 1:
            said = f"{IMPACT_STEP} printed {json.dumps(row)[:200]}, not a row with its ref and held"
            raise StepFailed(IMPACT_STEP, said)
        counts[ref["repo"].lower(), int(str(row["ref"]).rsplit("#", 1)[1])] = held
    return counts


def by_impact(items: Sequence[Item], counts: Mapping[tuple[str, int], int]) -> tuple[Item, ...]:
    """The rows, each with its holds (0 for an item the walk lists no row for), most first; a tie keeps the
    order they came in"""
    held = [(counts.get((item.repo.lower(), item.number), 0), item) for item in items]
    held.sort(key=lambda pair: -pair[0])
    return tuple(replace(item, holds=count) for count, item in held)
