"""#4028: when, or on what event, the gate takes an item again that it handed out. `taken_again` is the one rule: the
walk (`reconcile.walk`) hands by its answer for now, and `status` and `factory` print its answer and add none. What a
reader doesn't know of the item makes the answer unknown, never a guess"""

import datetime as dt
from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from enum import StrEnum

from shipmill.domain.gate.change_check import Pull
from shipmill.domain.gate.depends import MAINTAINER_LABELS
from shipmill.domain.gate.gate_records import End, Hand, Head, WaitedItem
from shipmill.domain.gate.hands import freed_issue, idle, released, untouched
from shipmill.domain.gate.item_identity import hand_subject
from shipmill.domain.gate.watch_row import ISSUES
from shipmill.domain.items.kind import Kind
from shipmill.domain.items.listing import Listed, Listing
from shipmill.domain.reference import ItemRef


class AgainOn(StrEnum):
    NOW = "now"  # the next walk that meets it takes it
    TIME = "time"  # at a known time, whatever happens on it
    CHANGE = "change"  # once it changes, or the item it waits on does, and at no time
    MAINTAINER = "maintainer"  # once the maintainer answers or acts
    UNKNOWN = "unknown"  # no read here says


@dataclass(frozen=True, slots=True)
class Again:
    on: AgainOn
    at: dt.datetime | None = None  # with TIME alone
    idle: bool = False  # a walk now finds its subject unchanged past its retry time (spec 061)
    waits: ItemRef | None = None  # the item the subject waits on (spec 092)

    def __post_init__(self) -> None:
        if (self.at is not None) != (self.on is AgainOn.TIME):
            raise ValueError(f"a time goes with {AgainOn.TIME} alone, got {self.on} at {self.at}")


@dataclass(frozen=True, slots=True)
class Seen:
    """What a reader knows of a hand's subject. unchanged: nothing moved on it since the hand (`hands.idle`, and not
    `hands.woken`), None when that wasn't read"""

    unchanged: bool | None = None
    ends: bool = False  # what it waited on closed, or a push finished its checks (`released`, `freed_issue`)
    waits: ItemRef | None = None  # the item its newest waits-on marker names (spec 092)
    waits_read: bool = True  # False: it may have such a marker, and nobody read which item it names
    yours: bool = False  # it carries a question to the maintainer, or its merge is theirs (D-153)
    read: Mapping[ItemRef, WaitedItem] = field(default_factory=dict)  # the waited items as read


def taken_again(hand: Hand, now: dt.datetime, retry: dt.timedelta, idle_days: int, seen: Seen) -> Again:
    """A hand holds its subject until its retry time. Past it the walk takes the subject again, unless its session
    ended ok and nothing changed on it: that one is idle (spec 061), and is taken once it changes or, naming nothing
    it waits on, once after idle_days (spec 092). So a hand whose subject hasn't changed is never one the gate tries
    again at its retry time"""
    if seen.yours:
        return Again(AgainOn.MAINTAINER)
    if seen.ends:
        return Again(AgainOn.NOW)
    at = hand.retried(retry)

    def by(when: dt.datetime, parked: bool = False) -> Again:
        return Again(AgainOn.NOW, idle=parked) if now >= when else Again(AgainOn.TIME, when, parked, seen.waits)

    if hand.ended not in (None, End.OK):  # S-089-3: never idle
        return by(at)
    if seen.unchanged is None:
        return Again(AgainOn.UNKNOWN)
    if not seen.unchanged:
        return by(at)
    if not seen.waits_read:
        return Again(AgainOn.UNKNOWN)
    past = now >= at
    due = replace(hand, idle=True, waits=seen.waits).due_at(idle_days, seen.read)
    return Again(AgainOn.CHANGE, idle=past, waits=seen.waits) if due is None else by(max(at, due), past)


@dataclass(frozen=True, slots=True)
class KeptItems:
    """What this host keeps of the open items, for a reader that asks GitHub nothing: their list and when it was read,
    None without one, and when each was last updated by the newest facts kept of it, which can be newer"""

    listing: Listing | None = None
    read_at: dt.datetime | None = None
    updated: Mapping[int, dt.datetime] = field(default_factory=dict)

    def after(self, hand: Hand) -> Listing | None:
        """The list, when it was read after the hand: one read before says nothing of what came since"""
        return self.listing if self.read_at is not None and self.read_at > hand.at else None


def kept_seen(key: str, hand: Hand, listed: Listed | None, updated: dt.datetime | None) -> Seen:
    """A hand's subject as this host keeps it: listed by a list read after the hand. An update after the hand proves a
    change whenever it was read, and a hand marked idle was found unchanged by a walk"""
    moved = updated is not None and not untouched(hand, updated)
    if listed is None:
        return Seen(unchanged=False if moved else True if hand.idle else None, waits=hand.waits)
    subject = hand_subject(key)
    if listed.kind is Kind.PULL and listed.head is not None:
        rollup = None if listed.rollup is None else listed.rollup.value
        pull = Pull(Head(listed.head, rollup), listed.updated, conflicting=listed.conflicts is True)
        pulls, issues = {listed.number: pull}, {}
        ends = released(hand, listed.number, pulls, {})
    else:
        pulls, issues = {}, {listed.number: listed.updated}
        ends = subject is not None and subject[0].startswith(f"{ISSUES} ") and freed_issue(hand, listed)
    return Seen(
        unchanged=not moved and idle(hand, listed.number, pulls, issues),
        ends=ends,
        waits=hand.waits,
        waits_read=hand.idle or not listed.recorded,
        yours=listed.asked or (listed.kind is Kind.PULL and any(name in listed.labels for name in MAINTAINER_LABELS)),
    )


def hands_again(
    hands: Mapping[str, Hand], kept: KeptItems, now: dt.datetime, retry: dt.timedelta, idle_days: int
) -> dict[str, Again]:
    """When the gate takes each thing it handed out again, by its key in handed.json. The hand of an item the list no
    longer names, which closed, is left out. A hand of an item with no number, kept by its fingerprint, is never
    idle"""
    found = {}
    for key, hand in hands.items():
        subject = hand_subject(key)
        if subject is None:
            found[key] = taken_again(hand, now, retry, idle_days, Seen(unchanged=False))
            continue
        listing, number = kept.after(hand), subject[1]
        if listing is not None and number not in listing.items:
            continue
        listed = None if listing is None else listing.items[number]
        found[key] = taken_again(hand, now, retry, idle_days, kept_seen(key, hand, listed, kept.updated.get(number)))
    return found
