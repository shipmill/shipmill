"""#4028: when, or on what event, the gate takes an item again that it handed out. `taken_again` is the one rule: the
walk (`reconcile.walk`) hands by its answer for now, and `status` and `factory` print its answer and add none. What a
reader doesn't know of the item makes the answer unknown, never a guess"""

import datetime as dt
from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from enum import StrEnum

from shipmill.domain.gate.change_check import Pull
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
    MAINTAINER = "maintainer"  # once the maintainer answers or acts: no hand says it, the item's row does
    PERSON = "person"  # once the person its row parks it with does
    UNKNOWN = "unknown"  # no read here says


@dataclass(frozen=True, slots=True)
class Again:
    on: AgainOn
    at: dt.datetime | None = None  # with TIME alone
    idle: bool = False  # a walk now finds its subject unchanged past its retry time (spec 061)
    waits: ItemRef | None = None  # the item the subject waits on (spec 092)
    held: dt.datetime | None = None  # the end of the hand's hold, before which a change alone frees nothing; None: past
    who: str | None = None  # with PERSON alone: the logins its row names

    def __post_init__(self) -> None:
        if (self.at is not None) != (self.on is AgainOn.TIME):
            raise ValueError(f"a time goes with {AgainOn.TIME} alone, got {self.on} at {self.at}")
        if (self.who is not None) != (self.on is AgainOn.PERSON):
            raise ValueError(f"a name goes with {AgainOn.PERSON} alone, got {self.on} and {self.who}")
        if self.held is not None and self.on in (AgainOn.NOW, AgainOn.MAINTAINER, AgainOn.PERSON):
            raise ValueError(f"a hand that holds its item is no {self.on}")

    @property
    def earliest(self) -> dt.datetime | None:
        """The time it is taken at, else the one before which it isn't; None when no time is known"""
        return self.held if self.at is None else self.at

    @property
    def said(self) -> str:
        """The answer in words, after "taken again". The only ones, which every reader prints"""
        what = "it" if self.waits is None else f"it or {self.waits}"
        since = None if self.held is None else minute(self.held)
        match self.on:
            case AgainOn.NOW:
                return "on the next walk"
            case AgainOn.MAINTAINER:
                return "once the maintainer answers or acts"
            case AgainOn.PERSON:
                return f"once {self.who} answers or acts"
            case AgainOn.CHANGE:
                return f"once {what} changes" + ("" if since is None else f", but not before {since}")
            case AgainOn.UNKNOWN:
                when = "on the next walk" if since is None else f"after {since}"
                return f"{when} if it changed since, else at a time not known here"
        if self.at is None:
            raise ValueError("taken again at a time with no time")
        if self.held == self.at:
            return f"after {minute(self.at)}"
        early = f"once {what} changes" + ("" if since is None else f" and {since} is past")
        return f"after {minute(self.at)}, or {early}"


def minute(at: dt.datetime) -> str:
    """A time to the minute in UTC, as `status` prints every time (#4032)"""
    return f"{at.astimezone(dt.UTC):%Y-%m-%d %H:%M}Z"


@dataclass(frozen=True, slots=True)
class Seen:
    """What a reader knows of a hand's subject. unchanged: nothing moved on it since the hand (`hands.idle`, and not
    `hands.woken`), None when that wasn't read"""

    unchanged: bool | None = None
    ends: bool = False  # what it waited on closed, or a push finished its checks (`released`, `freed_issue`)
    waits: ItemRef | None = None  # the item its newest waits-on marker names (spec 092)
    waits_read: bool = True  # False: it may have such a marker, and nobody read which item it names
    read: Mapping[ItemRef, WaitedItem] = field(default_factory=dict)  # the waited items as read


def taken_again(hand: Hand, now: dt.datetime, retry: dt.timedelta, idle_days: int, seen: Seen) -> Again:
    """A hand holds its subject until its retry time. Past it the walk takes the subject again, unless its session
    ended ok and nothing changed on it: that one is idle (spec 061), and is taken once it changes or, naming nothing
    it waits on, once after idle_days (spec 092). So a hand whose subject hasn't changed is never one the gate tries
    again at its retry time. Whose step the item is isn't asked here: the walk meets only what an agent's row names,
    and a reader takes it from the same rows (`hand_items`)"""
    if seen.ends:
        return Again(AgainOn.NOW)
    at = hand.retried(retry)
    past = now >= at
    held = None if past else at

    def by(when: dt.datetime, parked: bool = False) -> Again:
        return Again(AgainOn.NOW, idle=parked) if now >= when else Again(AgainOn.TIME, when, parked, seen.waits, held)

    if hand.ended not in (None, End.OK):  # S-089-3: never idle
        return by(at)
    if seen.unchanged is None:
        return Again(AgainOn.UNKNOWN, held=held)
    if not seen.unchanged:
        return by(at)
    if not seen.waits_read:
        return Again(AgainOn.UNKNOWN, held=held)
    due = replace(hand, idle=True, waits=seen.waits).due_at(idle_days, seen.read)
    return Again(AgainOn.CHANGE, None, past, seen.waits, held) if due is None else by(max(at, due), past)


def unread(hand: Hand, changed: bool = False) -> Seen:
    """#4032: a hand's subject as a reader that read nothing of it since the hand has it: a hand marked idle was found
    unchanged by a walk, and of any other nothing is known, save that it changed (changed: a whole item's hand,
    never idle, a dead session's, or a new head whose checks run, S-137-11)"""
    return Seen(unchanged=False if changed else True if hand.idle else None, waits=hand.waits)


def held_again(hand: Hand, retry: dt.timedelta, idle_days: int, changed: bool = False) -> Again:
    """#4028, #4032: when the walk takes a subject again, by its own rule at the moment that decided what it met: a
    hand that holds its subject read nothing of it yet, and one marked idle is past its hold and unchanged. The gate's
    log, which has no clock of its own, says this"""
    now = hand.retried(retry) if hand.idle and not changed else hand.at
    return taken_again(hand, now, retry, idle_days, unread(hand, changed))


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
