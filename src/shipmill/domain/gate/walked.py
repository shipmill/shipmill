"""What a gate's walk goes by and what it found: the list read's choice of tiers (`Pick`, spec 123), the live
sessions whose work it never hands again (`Live`, spec 116), the items it holds (`Picked`), what it did with
each subject (`Met`, spec 141) and its result (`Walked`, S-046-4). The walk itself is `reconcile.walk`. Lifted
from `walk.py` (spec 173, slice 14)"""

import datetime as dt
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Protocol

from shipmill.domain.gate.claim import Claim
from shipmill.domain.gate.gate_records import Hand, Handed, WaitedItem
from shipmill.domain.gate.gate_session import GateSession
from shipmill.domain.gate.hands import freed_issue
from shipmill.domain.gate.item_identity import hand_subject
from shipmill.domain.gate.start import Held, Room
from shipmill.domain.gate.walk_order import listed_tier
from shipmill.domain.gate.walk_records import ListedMark, Questions
from shipmill.domain.gate.watch_row import ISSUES, WatchRow
from shipmill.domain.items.listing import Listing
from shipmill.domain.items.walk import Walk
from shipmill.domain.reference import ItemRef


@dataclass(frozen=True, slots=True)
class Pick:
    """Spec 123, in every repo (S-131-1): what a walk decides tiers 4 and 6 by. read: the list
    read, made once when the walk reaches tier 4; listed: listed.json; always: a sweep tick, a
    forced change check, or a lapsed claim, on which the walk reads both tiers"""

    read: Callable[[], Listing]
    listed: ListedMark | None
    always: bool = False
    whole: bool = False  # S-141-3: a dry run's listing walk reads tiers 4 and 6 whatever the list shows


def listed_hands(listing: Listing, handed: Handed) -> dict[str, tuple[int, Hand]]:
    """The hands of tier 4 and 6 subjects whose item is open on the list, by key"""
    found = {}
    for key, hand in handed.hands.items():
        subject = hand_subject(key)
        if subject is not None and listed_tier(subject[0]) and subject[1] in listing.items:
            found[key] = (subject[1], hand)
    return found


def printed_hands(handed: Handed) -> frozenset[str]:
    """The hands keyed by an item's fingerprint: a skip can't tell a tier 4 or 6 item's (one
    with no subjects, as SPEC_UNSPLIT) from a gone item's of a tier it read, so it keeps them"""
    return frozenset(k for k in handed.hands if hand_subject(k) is None)


def prints_due(handed: Handed, now: dt.datetime, retry: dt.timedelta) -> bool:
    """S-123-4: a hand keyed by fingerprint past retry_hours, which the walk would hand again"""
    return any(not handed.hands[k].within(now, retry) for k in printed_hands(handed))


def due_items(
    listing: Listing,
    pick: Pick,
    handed: Handed,
    now: dt.datetime,
    retry: dt.timedelta,
    idle_days: int,
    waited: Mapping[ItemRef, WaitedItem],
) -> tuple[int, ...]:
    """S-131-2: the items that make a walk read tiers 4 and 6, ascending: every open one without
    listed.json or when pick.always; else each written on at or after listed.json's at,
    whatever a labels.json holds; each listed.json read open that the list no longer names, as
    it closed; each issue a blocker of which closed at or after at; and
    each whose tier 4 or 6 subject's hand the walk would hand again or re-mark:
    past retry and not idle, an issue subject's not idle that what it depends on freed after the
    hand (spec 168, freed_issue), idle and due after idle_days, or idle and waiting on an item the
    change check didn't read or read as updated after the hand"""
    if pick.always or pick.listed is None:
        return tuple(sorted(listing.items))
    at = pick.listed.at
    found = set(pick.listed.open - listing.items.keys()) | {
        n for n, item in listing.items.items() if item.updated >= at or item.freed(at)
    }
    for key, (number, hand) in listed_hands(listing, handed).items():
        if not hand.idle:
            # spec 168: an issue subject's hand that what it depends on freed is handed again
            freed = key.startswith(f"{ISSUES} ") and freed_issue(hand, listing.items[number])
            moving = not hand.within(now, retry) or freed
        elif hand.waits is not None and ((seen := waited.get(hand.waits)) is None or seen.updated > hand.at):
            moving = True
        else:
            moving = hand.due(now, idle_days, waited)
        if moving:
            found.add(number)
    return tuple(sorted(found))


class Sweep(Protocol):
    """What a walk reads of the last sweep: when it started and the rows it read. `store.walk_records.Swept`
    is one, with what the sweep's two proposals did, which no walk reads"""

    @property
    def at(self) -> dt.datetime: ...
    @property
    def rows(self) -> tuple[WatchRow, ...]: ...


@dataclass(frozen=True, slots=True)
class Live:
    """Spec 116 (S-116-7): the gate's live sessions, whose work a walk under [agents]
    max_sessions never hands again while they live, whatever retry_hours says: at, each
    session's launch by its id; items, the session each launch's fingerprint went to;
    numbers, the session whose claims (spec 102) hold each subject. Empty: no live session"""

    at: Mapping[GateSession, dt.datetime] = field(default_factory=dict)
    items: Mapping[str, GateSession] = field(default_factory=dict)
    numbers: Mapping[int, GateSession] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not set(self.items.values()) <= set(self.at) or not set(self.numbers.values()) <= set(self.at):
            raise ValueError("live: every item and claimed number must name a live session")

    def hand(self, session: GateSession) -> Hand:
        """The hand a live session holds its work by, as of its launch"""
        return Hand(session, self.at[session])

    def without(self, handed: Handed) -> Handed:
        """handed less the hands of the live sessions"""
        return Handed({k: h for k, h in handed.hands.items() if h.session not in self.at})

    def kept(self, handed: Handed, after: Handed) -> Handed:
        """after, with every hand of a live session handed holds put back: a walk's ending drops
        a hand past retry_hours, but a live session's hand is its subject's taken mark"""
        return Handed({**after.hands, **{k: h for k, h in handed.hands.items() if h.session in self.at}})


@dataclass(frozen=True, slots=True)
class Picked:
    """Spec 116 (S-116-8): an item a walk with room for more than one session holds after its
    first, in walk order: the item, cut to the subjects it hands, its tier, the subjects it was
    cut to (() for one handed whole), and those of them whose idle hand was due (spec 092)"""

    item: WatchRow
    tier: int
    cut: tuple[int, ...] = ()
    idle: tuple[tuple[int, int], ...] = ()


@dataclass(frozen=True, slots=True)
class Walked:
    """What a walk found (S-046-4): the item it hands, with its tier, or the first item it
    found handed; the tiers it read in order, every row they printed, and the sweep record as
    the walk left it. subject: the key of the first handed item's first subject when it has
    subjects (spec 061), hand being that subject's hand. cut: the subjects of an item cut to
    those not taken, () for an item handed whole. handed: handed.json with the hands this walk
    found idle marked so. idle: the item's subjects handed because their idle hand was due
    (spec 092), each with the whole days since that hand, digits the gate computed (D-16).
    claim: the claim that took the first taken item's first subject, when a claim took it (spec
    102), hand then None. claims_until: the earliest until of the claims that took a subject
    this walk met (S-102-7), None when none did. questions: the [agents] questions limit, when
    the walk read the waiting tier and found it reached (spec 120), with the build work it held.
    held: each candidate the start predicate held (spec 130), by number, with the clauses that
    hold it, in walk order. wip: the [agents] wip room when its clause held every candidate the
    walk met and it holds no build row to hand (S-130-13), None otherwise.
    kept: the hand keys of tier 4 and 6 subjects of open items, and those keyed by fingerprint,
    when the walk skipped those tiers (spec 123), which a tick keeps as they are. listed: the
    numbers the walk's list read open, None when it read no list. more: the items after the
    first a walk with room above one holds, in walk order (spec 116)"""

    item: WatchRow | None
    tier: int | None
    taken: WatchRow | None
    hand: Hand | None
    tiers: tuple[int, ...]
    rows: tuple[WatchRow, ...]
    swept: Sweep
    subject: str | None = None
    cut: tuple[int, ...] = ()
    handed: Handed = Handed()
    idle: tuple[tuple[int, int], ...] = ()
    claim: Claim | None = None
    claims_until: dt.datetime | None = None
    questions: Questions | None = None
    kept: frozenset[str] = frozenset()  # spec 123: the hands of the tiers a walk skipped, kept as they are
    listed: frozenset[int] | None = None  # spec 123: the numbers its list read open, when it read one
    more: tuple[Picked, ...] = ()  # spec 116: the items after the first, when the walk had room for more
    checks: str | None = None  # S-137-11: the new head (sha7) whose checks the first taken subject waits on
    held: tuple[tuple[int, tuple[Held, ...]], ...] = ()  # spec 130: the held candidates, by number
    wip: Room | None = None  # S-130-13: the [agents] wip room, when the wip clause held every candidate met


@dataclass(frozen=True, slots=True)
class Met:
    """S-141-2: what a listing's walk did with one subject when it first met it: the row and tier
    it met it in, and its status, HAND for one it would hand (the listing tells hand from due),
    RUNNING, HANDED, BACKOFF, IDLE, CLAIMED, or HELD, with the hand or the claim that took it or
    the clauses that hold it. A real tick's own walk records it too, for tick.json's items (S-149-10)"""

    walk: Walk
    row: WatchRow
    tier: int
    hand: Hand | None = None
    claim: Claim | None = None
    held: tuple[Held, ...] = ()
