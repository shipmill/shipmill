"""A tick's items (spec 149, section 4): the record of each open item tick.json keeps, built from the tick's own
walk and reads as the listing's readings are (`listing`), and those of a tick that didn't walk. Lifted from
`walk.py` (spec 173, slice 15)"""

import datetime as dt
import json
from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace

from shipmill.domain.gate.change_check import Changes
from shipmill.domain.gate.item_status import parse_issues
from shipmill.domain.gate.listing import (
    ListingReads,
    Verdicts,
    handed_subjects,
    iso,
    listing,
    reading_record,
    row_names,
)
from shipmill.domain.gate.triage_line import waits_on as issue_waits_on
from shipmill.domain.gate.walk_order import LISTED_TIERS, PLAN_TIER
from shipmill.domain.gate.walk_records import Snapshot
from shipmill.domain.gate.walked import Met, Walked
from shipmill.domain.items.holder import Holder
from shipmill.domain.items.item import Item, ItemFacts
from shipmill.domain.items.item_rules import Roles, held_by
from shipmill.domain.items.kind import Kind
from shipmill.domain.items.state import PLAN_ROW, waiting_holder
from shipmill.domain.items.triage_states import states
from shipmill.domain.items.walk import Next, Placement, Reading, chain
from shipmill.domain.reference import ItemRef

NO_WALK = "no walk this tick"  # S-149-10: the reason of every record of a tick that didn't walk
PULL_TIER = 3  # S-149-10: the first tier whose read names an open pull request (PRS_OPEN)

ITEMS = "items"  # tick.json's key beside not_taken (S-149-10)
NEXT = "next"  # the listing's --json and a walking tick's tick.json key (S-149-9)
# S-149-10: the keys only the listing's record has: a tick runs no pr_gate.py for them
LISTING_ONLY = ("verdict", "verdict_error")


def tick_record_of(reading: Reading, placement: Placement, read_at: str | None) -> dict[str, object]:
    """S-149-10: one open item's record in a tick's `items`: the listing's record less the keys only
    the listing has, with when the readings it was built from were read"""
    found = reading_record(reading, placement)
    for key in LISTING_ONLY:
        del found[key]
    return found | {"read_at": read_at}


@dataclass(frozen=True, slots=True)
class TickItems:
    """S-149-10: a tick's records of the open items, built from its own reads: each reading, its
    placing by chain over that set, when the readings it was built from were read, and, for
    a walking tick, what the walk takes and an answer frees (S-149-9)"""

    readings: tuple[Reading, ...]
    placed: Mapping[int, Placement]
    read_at: Mapping[int, str | None]
    next: Next | None

    def record(self) -> dict[str, object]:
        """tick.json's `items`, ascending by number, and a walking tick's `next`"""
        found: dict[str, object] = {
            ITEMS: [tick_record_of(r, self.placed[r.number], self.read_at[r.number]) for r in self.readings]
        }
        if self.next is not None:
            found[NEXT] = self.next.record()
        return found


def natural_tier(item: Item) -> int | None:
    """S-149-10: the tier whose read would name an item the walk didn't meet: an issue's state's
    tier (None for a state no tier hands), a pull request's PRS_OPEN tier"""
    if item.kind is Kind.PULL:
        return PULL_TIER
    state = states().get(item.state or "")
    return None if state is None else state.tier


def unreached_by(found: Walked) -> Callable[[Item], str | None]:
    """S-149-10: why a walking tick didn't reach an item its walk didn't meet: `not reached: the
    tick handed #N` behind the item it handed (D-58), for an agent's row it stopped before or a
    tier after the one it stopped in; `tier <n> skipped by the list read` for a tier the list
    read showed nothing due in (D-154). None for an item the tick's rows name otherwise, or whose
    state no tier hands: it reads waiting, as the listing reads it"""
    handed = handed_subjects(found)
    # stopped before its last tier: a walk that read every tier and held fewer picks than its room
    # (max_sessions above 1) reached every item; it stopped in the last tier it read
    stopped = found.item is not None and PLAN_TIER not in found.tiers
    last = found.tiers[-1] if found.tiers else None
    shown = f"#{handed[0]}" if handed else "" if found.item is None else found.item.kind
    passed = f"not reached: the tick handed {shown}"
    agents = {n for row in found.rows if row.agent for n in row_names(row)}
    named = {n for row in found.rows for n in row_names(row)}

    def why(item: Item) -> str | None:
        if stopped and item.number in agents:
            return passed
        if item.number in named:
            return None
        tier = natural_tier(item)
        if tier is None:
            return None
        if stopped and last is not None and tier > last:  # the tier it stopped in was read whole
            return passed
        if tier not in found.tiers and tier in LISTED_TIERS:
            return f"tier {tier} skipped by the list read"
        return None

    return why


def tick_items(
    repo: str,
    found: Walked,
    trace: Mapping[int, Met],
    changes: Changes,
    snapshot: Snapshot | None,
    roles: Roles | None,
    pull_waits: Mapping[int, tuple[ItemRef, ...]],
    lands: bool,
    retry: dt.timedelta,
    idle_days: int,
    now: dt.datetime,
) -> TickItems:
    """S-149-10: a walking tick's items: the listing's readings built from the tick's own walk and
    reads alone (the open issues of snapshot.json, the open pull requests of its list read, and
    the plans of its tier 7 read when it reached tier 7), chained with chain over that set,
    each item it didn't reach read walk None with why; no pr_gate.py run and no read of its own.
    read_at is the tick's time for a pull request, the sweep's that printed a plan's rows, and
    snapshot.json's read time for an issue; roles are those of the flags snapshot.json was read with"""
    triage = {} if snapshot is None else snapshot.triage
    reads = ListingReads("", triage, roles, pull_waits, Verdicts({}))
    walked = listing(repo, found, found, trace, changes, reads, lands, retry, idle_days, unreached_by(found))
    at, swept_at = iso(now), iso(found.swept.at)
    issue_at = None if snapshot is None else snapshot.at
    read_at = {
        r.number: at if r.item.kind is Kind.PULL else swept_at if r.item.row == PLAN_ROW else issue_at
        for r in walked.readings
    }
    readings = tuple(replace(r, verdict=None, verdict_error=None) for r in walked.readings)
    return TickItems(readings, walked.placed, read_at, walked.next)


def still_items(repo: str, snapshot: Snapshot | None, roles: Roles | None) -> TickItems | None:
    """S-149-10: the items of a tick that didn't walk: the issues of snapshot.json alone, each walk
    None and reason `no walk this tick`, own its state's held_by, chained with chain over
    that set; None when snapshot.json keeps no readings"""
    if snapshot is None:
        return None
    issues = parse_issues("\n".join(json.dumps(dict(r)) for r in snapshot.triage.values()))
    readings = []
    for issue in sorted(issues, key=lambda i: i.number):
        held = Holder(held_by(dict(snapshot.triage[issue.number]), roles))
        updated = snapshot.triage[issue.number].get("updated")
        facts = ItemFacts(
            ItemRef(repo, issue.number),
            Kind.ISSUE,
            title=issue.title,
            updated_at=updated if isinstance(updated, str) else None,
            waits_on=issue_waits_on(repo, issue),
            parent=issue.parent,
        )
        item = Item(facts, held, None, None, NO_WALK, NO_WALK, None, (), state=issue.state, note=issue.note)
        readings.append(Reading(item, waiting_holder(item, held_by=held), None, NO_WALK))
    placed = chain(readings, repo)
    return TickItems(tuple(readings), placed, {r.number: snapshot.at for r in readings}, None)
