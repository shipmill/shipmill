"""The change check's answer (spec 046, D-58), and what the tick makes of it: what `forge.change_check` read
of GitHub since the last walk (`Changes`, `Pull`, `Marker`), the port a walk reads the state through
(`Source`), and the rules on them. Lifted from `walk.py` (spec 173, slice 11)"""

import datetime as dt
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from enum import StrEnum
from typing import Protocol

from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.gate_records import Flight, Head, WaitedItem
from shipmill.domain.gate.watch_row import BASE_RED, WatchRow
from shipmill.domain.items.item import Rollup
from shipmill.domain.items.label import Labels
from shipmill.domain.reference import ItemRef

BASE_READ = "base_read"  # known.json's key: whether tier 2 runs base_red.py (spec 079)
BASE_GREEN = frozenset({None, Rollup.SUCCESS})  # a default head's rollups the signature leaves out (spec 079)
WAITS_ON_CI = frozenset({None, Rollup.PENDING, Rollup.EXPECTED})  # a head with no checks yet waits on them too
LANDS = frozenset({Rollup.SUCCESS})
FAILS_CI = frozenset({Rollup.FAILURE, Rollup.ERROR})


class Mergeable(StrEnum):
    """A pull request's `mergeable`, as GitHub gives it (#2131), which `PullFacts.merge`, its
    `mergeStateStatus`, doesn't say: a draft that conflicts reads DRAFT there"""

    MERGEABLE = "MERGEABLE"
    CONFLICTING = "CONFLICTING"
    UNKNOWN = "UNKNOWN"  # not computed yet, no conflict


@dataclass(frozen=True, slots=True)
class Pull:
    """An open pull request as the change check read it: its head, when GitHub last updated it,
    whether it is labelled needs-decision (#1447), from the same query's labels, and whether it
    conflicts with its base, from the same query's mergeable state (#2131): one that does is
    never read idle (D-168). branch: its head branch, from the same query's headRefName (spec
    130), which a stack on it branches from; None from a source that reads none. fork: its head
    is in another repo (isCrossRepository), so no stack branches from it: its branch is neither
    on origin nor a name the gate trusts (D-16). answered: when the needs-decision label last came
    off it, from the same query's newest unlabelled events; None when none of them took it off"""

    head: Head
    updated: dt.datetime
    asked: bool = False
    conflicting: bool = False
    branch: str | None = None
    fork: bool = False
    answered: dt.datetime | None = None


@dataclass(frozen=True, slots=True)
class Changes:
    """What the change check found: the signature (everything but the updated items), the open
    issues and pull requests updated at or after the cursor, whether one of them is labelled
    needs-decision, the newest release's tag, and what watch_state.py --known reads. forced: a
    source that can't tell, so every tick is a change. flight: the work in flight, from the
    same query (spec 048); None from a source that reads no pull requests, as rows a test hands.
    window: with a pull request queued for the land window, the window opened or its spacing
    let the next held merge through since the cursor (spec 056, window_change). pulls: every
    open pull request the query read, by number, with its head and updatedAt (spec 061). stamps:
    each updated item's updatedAt as the query read it, by number (spec 117); empty from a
    source that reads none, as rows a test hands. closed: the repo's issues closed, or touched
    while closed, at or after the cursor (S-092-19); empty without a cursor"""

    signature: str
    updated: tuple[int, ...] = ()
    asked: bool = False
    tag: str | None = None
    known: Mapping[str, object] = field(default_factory=dict)
    forced: bool = False
    flight: Flight | None = None
    window: bool = False
    pulls: Mapping[int, Pull] = field(default_factory=dict)
    stamps: Mapping[int, dt.datetime] = field(default_factory=dict)
    closed: tuple[int, ...] = ()


@dataclass(frozen=True, slots=True)
class Marker:
    """A subject's newest waits-on marker by the bot (spec 089): the item it names, and that item
    as GitHub answered it, None when it answered null (gone, or a repo the token can't read)"""

    item: ItemRef
    read: WaitedItem | None


class Source(Protocol):
    """Where a walk reads the state: the change check, one tier, the sweep, the updatedAt of
    issue subjects past retry_hours (spec 061), for subjects past it the item each one's newest
    waits-on marker by the bot names and what GitHub says of it (waited, spec 089), and for the
    change check the items idle hands wait on (waited_items, spec 092)"""

    def changes(self, since: dt.datetime | None) -> Changes: ...
    def tier(self, number: int, changes: Changes) -> list[WatchRow]: ...
    def sweep(self, changes: Changes) -> list[WatchRow]: ...
    def issues(self, numbers: Sequence[int]) -> Mapping[int, dt.datetime]: ...
    def waited(self, numbers: Sequence[int]) -> Mapping[int, Marker]: ...
    def waited_items(self, items: Sequence[ItemRef]) -> Mapping[ItemRef, WaitedItem]: ...


def base_read(changes: Changes, last_red: bool | None) -> Changes:
    """The change check's answer with tier 2's base_red.py read asked for also when the last
    reading (last_red, the cursor's) wasn't GREEN, or isn't known (None: no cursor, or one written
    before spec 079), so a branch going green again reads once more and its question's `green again` row
    shows. A source without the key (rows a test hands) is left as it is"""
    if BASE_READ not in changes.known or last_red is False:
        return changes
    return replace(changes, known={**changes.known, BASE_READ: True})


def base_reading(tiers: Sequence[int], rows: Iterable[WatchRow], last_red: bool | None) -> bool | None:
    """The last reading for the next cursor: whether a walk that read tier 2 found a BASE_RED
    row; one that didn't read tier 2 keeps last_red, the cursor's"""
    if 2 not in tiers:
        return last_red
    return any(r.state == BASE_RED for r in rows)


def queued(changes: Changes, label: str) -> bool:
    """Whether an open non-draft pull request the change check read carries the land window's
    queued_label (spec 056): its labels are in the same query, so this reads nothing more"""
    prs = changes.known.get("prs", [])
    if not isinstance(prs, list):
        raise ShipmillError(f"the change check's pull requests are {str(prs)[:200]}, not a list")
    return any(not p["isDraft"] and label in Labels.of(x["name"] for x in p["labels"]) for p in prs)
