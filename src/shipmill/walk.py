"""A gate tick's change check and its walk of the work tiers (spec 046, D-58).

The change check asks GitHub, in one GraphQL query and one read of each watched workflow's
newest runs, whether anything changed since the cursor of the last walk (cursor.json in the gate's state
directory). Only on a change does the tick read the state, and then tier by tier, in order,
stopping at the first item no session was handed within retry_hours (handed.json); the timed
sections it reads from the last sweep (sweep.json), which runs once per [agents] sweep_hours,
at the repo's phase points, and backs off after a failure (spec 112).
"""

import datetime as dt
import functools
import json
import re
from collections.abc import Callable, Collection, Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

from shipmill import item_rules, label_registry, model, triage_states
from shipmill.domain.gate import gate_records
from shipmill.domain.gate.change_check import Changes, Marker, Pull, Source
from shipmill.domain.gate.claim import Claim
from shipmill.domain.gate.gate_records import BACKOFF as BACKOFF

# S-169-21: the gate's records are the core's, their types in `domain.gate.gate_records` and their codec in
# `store.gate_records`; kept here under their old names for the gate and every reader of the walk's
from shipmill.domain.gate.gate_records import CAUSED as CAUSED
from shipmill.domain.gate.gate_records import LANDED as LANDED
from shipmill.domain.gate.gate_records import NOT_TAKEN as NOT_TAKEN
from shipmill.domain.gate.gate_records import NOT_TAKEN_JOURNAL as NOT_TAKEN_JOURNAL
from shipmill.domain.gate.gate_records import NOT_TAKEN_NAMED as NOT_TAKEN_NAMED
from shipmill.domain.gate.gate_records import WAKE as WAKE
from shipmill.domain.gate.gate_records import Backoff as Backoff
from shipmill.domain.gate.gate_records import End as End
from shipmill.domain.gate.gate_records import Flight as Flight
from shipmill.domain.gate.gate_records import Hand as Hand
from shipmill.domain.gate.gate_records import Head as Head
from shipmill.domain.gate.gate_records import Landed as Landed
from shipmill.domain.gate.gate_records import NotTaken as NotTaken
from shipmill.domain.gate.gate_records import WaitedItem as WaitedItem
from shipmill.domain.gate.gate_records import Waits as Waits
from shipmill.domain.gate.item_identity import (
    candidate,
    cut,
    hand_subject,
    item_key,
    landing_number,
    subject_key,
    subjects,
)
from shipmill.domain.gate.start import (
    Candidate,
    Facts,
    Held,
    OpenPull,
    Room,
    blocker,
    clauses,
    gather,
    holds,
    stack_bases,
)
from shipmill.domain.gate.triage_line import waits_on as issue_waits_on
from shipmill.domain.gate.walk_records import (
    WAITING_TIER,
    ListedMark,
    Questions,
    Snapshot,
    SweepFailed,
    counted,
)
from shipmill.domain.gate.watch_row import AGENT_DRAFT, LAND_DUE
from shipmill.domain.grammar import SUBJECT_KEY as SUBJECT_KEY
from shipmill.domain.grammar import WAITED as WAITED
from shipmill.domain.grammar import WAITED_REPO as WAITED_REPO
from shipmill.domain.items.clause import Clause
from shipmill.errors import ReleaseError
from shipmill.findings import HELD_ISSUES, ISSUES, PRS_OPEN, Finding, in_progress, waiting_items
from shipmill.item_list import Listed as ListedItem
from shipmill.item_list import Listing
from shipmill.model import ItemRef
from shipmill.state import triage
from shipmill.store.gate_records import ENDS as ENDS
from shipmill.store.gate_records import HAND_EXTRA as HAND_EXTRA
from shipmill.store.gate_records import HAND_KEYS as HAND_KEYS
from shipmill.store.gate_records import HANDED as HANDED
from shipmill.store.gate_records import ITEMS as ITEMS
from shipmill.store.gate_records import NEXT as NEXT
from shipmill.store.gate_records import PULL_KEYS as PULL_KEYS
from shipmill.store.gate_records import hand_of as hand_of
from shipmill.store.gate_records import load_hands, save_hands
from shipmill.store.gate_records import malformed as malformed
from shipmill.store.gate_records import write as write
from shipmill.store.gate_snapshot import role_values
from shipmill.store.walk_records import Swept

CURSOR_OVERLAP = dt.timedelta(minutes=5)  # an update GitHub indexed late is seen next tick
# #853: a person's item, as triage_state.py's HUMAN_LABEL and ROLE_PREFIX read it (spec 017, spec 036)
HUMAN_LABEL = label_registry.HUMAN
ROLE_PREFIX = label_registry.ROLE
BASE_RED = "BASE_RED"  # spec 079: watch_state.py's row for a default branch base_red.py reads anything but GREEN
# land-stage items: a walk takes them only when land isn't observe
LANDING = frozenset({LAND_DUE, PRS_OPEN, AGENT_DRAFT})


def issue_kinds(states: Iterable[Any], tier: int) -> tuple[str, ...]:
    """S-127-4: the `ISSUES <state>` kinds of a tier, from triage_state.py's STATES: the rows
    the tier hands in the ISSUES row, in their place order. A row whose tier, place, or row isn't
    what the table allows, or two rows at one place, is refused"""
    placed: dict[int, str] = {}
    for r in states:
        if not isinstance(r.name, str) or not (r.tier is None or isinstance(r.tier, int)):
            raise ReleaseError(f"triage_state.py's STATES has a malformed row: {r!r}")
        if r.tier != tier or r.row != ISSUES:
            continue
        if not isinstance(r.place, int) or r.place < 1 or r.place in placed:
            raise ReleaseError(f"triage_state.py's STATES places {r.name} at {r.place!r} in tier {tier}")
        placed[r.place] = r.name
    return tuple(f"{ISSUES} {placed[p]}" for p in sorted(placed))


def tier_6(states: Iterable[Any]) -> tuple[str, ...]:
    """Tier 6's ISSUES kinds in place order, with SPEC_UNSPLIT (spec 053: watch_state.py's
    approved spec nobody split, triage's to split, a watch kind and no triage state) kept in its
    slot right after UNBLOCKED"""
    kinds = issue_kinds(states, 6)
    after = f"{ISSUES} UNBLOCKED"
    if after not in kinds:
        raise ReleaseError("triage_state.py's STATES places no UNBLOCKED in tier 6, SPEC_UNSPLIT's slot")
    cut = kinds.index(after) + 1
    return (*kinds[:cut], f"{ISSUES} SPEC_UNSPLIT", *kinds[cut:])


def tiers_from(states: Iterable[Any]) -> dict[int, tuple[str, ...]]:
    """The tiers a walk reads in order, each its kinds in the order a walk takes them: the
    state, or ISSUES and its triage state, tiers 4's and 6's from the state table's rows. A
    watch kind no tier names is read in tier 6 (S-046-12); every triage state a tier hands has
    its place (S-127-4)"""
    rows = list(states)
    return {
        1: ("INCIDENT_OPEN", "OPERATE_FAILED"),
        2: (BASE_RED, "BOT_FAILED", "NOT_PUBLISHED", "WORK_BRANCH_STALE", "BOT_STALLED"),  # BASE_RED first (spec 079)
        3: (LAND_DUE, PRS_OPEN, AGENT_DRAFT),
        4: ("VETOED", *issue_kinds(rows, 4)),
        5: ("UPGRADE_PENDING", "UPSTREAM_DUE"),
        6: tier_6(rows),
        # PLANS: the plan, project, and opportunity rows that read a reply, read without the
        # goal report (D-165); spec 074: an accepted opportunity for the spec gate, then the
        # requests handed to intake. DIRECTION_DUE is the weekly retro's, no gate's (D-165)
        7: ("DIRECTION_PENDING", "PLANS", "SPEC_DUE", "FEEDBACK_DUE"),
    }


class _Tiers(Mapping[int, tuple[str, ...]]):
    """TIERS, built from triage_state.py's STATES, the package's shipmill.state.triage (spec 127,
    S-148-5), on first read: it is read when a walk first asks, never at import"""

    @functools.cached_property
    def _built(self) -> dict[int, tuple[str, ...]]:
        return tiers_from(item_rules.STATES)

    def __getitem__(self, tier: int) -> tuple[str, ...]:
        return self._built[tier]

    def __iter__(self) -> Iterator[int]:
        return iter(self._built)

    def __len__(self) -> int:
        return len(self._built)


TIERS: Mapping[int, tuple[str, ...]] = _Tiers()
UNPLACED = 6  # the tier of a kind no tier names
READ = (1, 2, 3, 4, 6)  # the tiers a walk reads from GitHub; 5 and 7 come from the sweep
# the timed sections; D-69 (#921) retired UNANNOUNCED and D-165 (#2488) DIRECTION_DUE, so a
# sweep.json row of one of them, from an older sweep, is never an item
SWEPT = frozenset(
    {
        "BOT_STALLED",
        "UPGRADE_PENDING",
        "UPSTREAM_DUE",
        "DIRECTION_PENDING",
        "PLANS",  # read without the goal report since D-165
        "SPEC_DUE",
        "FEEDBACK_DUE",
    }
)
# S-149-8: the tier 7 read's rows of the goal plans waiting on the maintainer's accept, rows no tier
# hands: PLAN_OPEN names them, PLAN_STATE their answer dates; a walk reads them only in tier 7
PLAN_TIER = 7
PLAN_ROWS = frozenset({model.PLAN_ROW, "PLAN_STATE"})
DECISION_LABEL = label_registry.NEEDS_DECISION  # github-issue-triage's needs-decision.md
# spec 120: the build work a gate at its [agents] questions limit starts none of (S-120-2)
BUILD = frozenset({f"{ISSUES} NEEDS_PR", f"{ISSUES} UNBLOCKED"})
LISTED_TIERS = (WAITING_TIER, 6)  # spec 123: the tiers a walk reads only when its list read shows an item due


def tier_of(finding: Finding) -> int:
    kind = finding.kind
    return next((n for n, kinds in TIERS.items() if kind in kinds), UNPLACED)


EXPEDITED = frozenset({3, 6})  # spec 070: the tiers whose expedite rows come before the standard ones
WEIGHED = frozenset({4, 6})  # spec 086: the tiers whose rows go by their highest held first


def order(findings: Iterable[Finding]) -> list[Finding]:
    """A walk's fixed order (S-046-12): the tier, the kind's place in it, then the subject. In
    tiers 3 and 6 an expedite row comes before every standard row (S-070-4), and each group
    keeps that order; tiers 1 and 2 still come first. In tiers 4 and 6 a row whose issues hold
    more open issues comes first within its group (spec 086), a row without impact reading 0,
    so with no impact the order is S-046-12's"""

    def key(f: Finding) -> tuple[int, bool, int, int, int, str, str]:
        tier = tier_of(f)
        kinds = TIERS.get(tier, ())
        place = kinds.index(f.kind) if f.kind in kinds else len(kinds)
        number = int(f.subject[1:]) if re.fullmatch(r"#\d+", f.subject) else 0  # #9 before #10
        weight = -f.held if tier in WEIGHED else 0
        return tier, not (f.expedite and tier in EXPEDITED), weight, place, number, f.subject, f.detail

    return sorted(findings, key=key)


def span(tiers: Sequence[int]) -> str:
    """The tiers a walk read, ascending, as the decision line names them: each run of consecutive
    tiers as `1-3`, a lone tier as `5`, a gap as `, ` (#2665): `1-3, 5, 7` when the walk skipped
    tiers 4 and 6 by its list read (D-154)"""
    if not tiers:
        return "none"
    runs: list[list[int]] = []
    for tier in tiers:
        if runs and tier == runs[-1][-1] + 1:
            runs[-1].append(tier)
        else:
            runs.append([tier])
    return ", ".join(str(run[0]) if len(run) == 1 else f"{run[0]}-{run[-1]}" for run in runs)


# -- the records ------------------------------------------------------------------------------


def sweep_due(
    known: Swept | None, failed: SweepFailed | None, now: dt.datetime, hours: int, repo: str
) -> tuple[bool, Backoff | None]:
    """Spec 112: whether a sweep is due by the phase rule (S-112-12) and the back-off of a failed
    one (S-112-14), and the back-off when the rule holds but the wait hasn't passed"""
    if known is not None and not known.due(now, hours, repo):
        return False, None
    if failed is None:
        return True, None
    until = failed.until(hours)
    return (True, None) if now >= until else (False, Backoff(until, failed.count))


# -- the change check --------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Handed(gate_records.Handed):
    """handed.json's hands (`domain.gate.gate_records.Handed`, which says what it holds) with what
    judges the walk's items by them"""

    @classmethod
    def load(cls, path: Path) -> Handed:
        return cls(load_hands(path))

    def save(self, path: Path) -> None:
        save_hands(path, self.hands)

    def taken(self, item: Finding, now: dt.datetime, retry: dt.timedelta) -> Hand | None:
        """The hand of an item handed within retry with the same fingerprint, or None"""
        hand = self.hands.get(item_key(item))
        return hand if hand is not None and hand.within(now, retry) else None

    def found(self, rows: Iterable[Finding]) -> Handed:
        """The hands of items a walk that read every tier still found (#926): one gone, as a
        pull request whose needs-decision question waits, loses its hand, so when it returns
        with the same fingerprint, the answer in, it is handed on the next tick; a subject the
        walk no longer finds, closed or out of its triage state, loses its own (spec 061)"""
        keys = set()
        for row in rows:
            keys.add(item_key(row))
            keys.update(subject_key(row, n) for n in subjects(row) or ())
        return Handed({k: h for k, h in self.hands.items() if k in keys})

    def unasked(self, session: str, pulls: Mapping[int, Pull]) -> Handed:
        """#1447: an ended session's hands of pull request subjects the change check reads
        labelled needs-decision and updated since the hand come off: it asked there, so the next
        walk meets the pull request as waiting, or, the answer already in, hands it at once
        instead of after retry_hours. So does the hand of one whose label came off since the
        hand: the question was answered while the session ran, and the answer's relay took the
        label off; the hand that follows is later than that, so it drops once. Every other hand
        stays as it is (D-87): one whose pull request nobody wrote on since the hand (a labelled
        one the session left untouched would otherwise be handed after every session), an idle
        one, another session's, an issue subject's, and an item's fingerprint"""

        def asked(key: str, hand: Hand) -> bool:
            if hand.session != session or hand.idle or SUBJECT_KEY.fullmatch(key) is None:
                return False
            pull = pulls.get(int(key.rsplit("#", 1)[1]))
            if pull is None:
                return False
            if pull.answered is not None and pull.answered >= hand.at:
                return True
            return pull.asked and not untouched(hand, pull.updated)

        return Handed({k: h for k, h in self.hands.items() if not asked(k, h)})

    def handing(
        self,
        item: Finding,
        session: str,
        now: dt.datetime,
        pulls: Mapping[int, Pull] | None = None,
        woke: Collection[int] = (),
    ) -> Handed:
        """A launch's hands: one per subject of the (cut) item, a pull request's with its head
        from the change check (S-061-1), else the item's fingerprint; each carries the run of
        error ends of the hand it replaces (S-089-11). A subject in woke, handed because its idle
        hand was due, gets a hand with wake (S-092-5); every other one a hand without (S-092-7)"""
        numbers = subjects(item)
        if numbers is None:
            key = item_key(item)
            return Handed({**self.hands, key: Hand(session, now, errors=self.errors(key))})
        found = pulls or {}
        new = {}
        for n in numbers:
            pull = found.get(n)
            key = subject_key(item, n)
            head = None if pull is None else pull.head
            new[key] = Hand(session, now, head, errors=self.errors(key), wake=n in woke)
        return Handed({**self.hands, **new})


# spec 089: a session that leaves a subject unchanged because it waits on another item names it
# in a comment on the subject the `waits-on` pair opens (spec 160, `command_marks`), posted as the
# --bot-login; a turn's wait (`turn=yes`) wakes the subject alike


# -- the list read (spec 123) ----------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Pick:
    """Spec 123, in every repo (S-131-1): what a walk decides tiers 4 and 6 by. read: the list
    read, made once when the walk reaches tier 4; listed: listed.json; always: a sweep tick, a
    forced change check, or a lapsed claim, on which the walk reads both tiers"""

    read: Callable[[], Listing]
    listed: ListedMark | None
    always: bool = False
    whole: bool = False  # S-141-3: a dry run's listing walk reads tiers 4 and 6 whatever the list shows


def listed_tier(kind: str) -> bool:
    """A kind of tier 4 or 6, or one no tier names, which tier 6 reads (S-046-12)"""
    tier = next((n for n, kinds in TIERS.items() if kind in kinds), UNPLACED)
    return tier in LISTED_TIERS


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


# -- the walk ----------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Rows:
    """A source of rows read whole, as a test hands them: every tick is a change, a tier is its
    rows (with NEEDS_DECISION in the waiting tier), and the sweep the timed sections' rows; it
    knows no subject's updatedAt, so none reads idle, and no marker"""

    rows: tuple[Finding, ...]

    def changes(self, since: dt.datetime | None) -> Changes:
        return Changes("rows", forced=True)

    def issues(self, numbers: Sequence[int]) -> Mapping[int, dt.datetime]:
        return {}

    def waited(self, numbers: Sequence[int]) -> Mapping[int, Marker]:
        return {}

    def waited_items(self, items: Sequence[ItemRef]) -> Mapping[ItemRef, WaitedItem]:
        return {}

    def tier(self, number: int, changes: Changes) -> list[Finding]:
        found = [r for r in self.rows if r.state not in SWEPT and tier_of(r) == number]
        waiting = [r for r in self.rows if r.state == "NEEDS_DECISION"] if number == WAITING_TIER else []
        return found + waiting

    def sweep(self, changes: Changes) -> list[Finding]:
        return [r for r in self.rows if r.state in SWEPT]


# -- the candidates the start predicate held (spec 130) ------------------------------------------

# -- the open issues a walk can't take (#2486) ---------------------------------------------------


@dataclass(frozen=True, slots=True)
class Live:
    """Spec 116 (S-116-7): the gate's live sessions, whose work a walk under [agents]
    max_sessions never hands again while they live, whatever retry_hours says: at, each
    session's launch by its id; items, the session each launch's fingerprint went to;
    numbers, the session whose claims (spec 102) hold each subject. Empty: no live session"""

    at: Mapping[str, dt.datetime] = field(default_factory=dict)
    items: Mapping[str, str] = field(default_factory=dict)
    numbers: Mapping[int, str] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not set(self.items.values()) <= set(self.at) or not set(self.numbers.values()) <= set(self.at):
            raise ValueError("live: every item and claimed number must name a live session")

    def hand(self, session: str) -> Hand:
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

    item: Finding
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

    item: Finding | None
    tier: int | None
    taken: Finding | None
    hand: Hand | None
    tiers: tuple[int, ...]
    rows: tuple[Finding, ...]
    swept: Swept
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

    walk: model.Walk
    row: Finding
    tier: int
    hand: Hand | None = None
    claim: Claim | None = None
    held: tuple[Held, ...] = ()


def idle(
    hand: Hand,
    number: int,
    pulls: Mapping[int, Pull],
    issues: Mapping[int, dt.datetime],
) -> bool:
    """Nothing changed on a subject since its hand (spec 061): its raw updatedAt earlier than
    the hand's at less CURSOR_OVERLAP (S-131-2), and an open pull request's head and rollup the
    hand's. One whose updatedAt the gate couldn't read reads changed: one more session, never a
    missed one. A pull request that conflicts with its base reads changed too (D-168): it is
    handed again once retry_hours pass, whatever happened on it, never read idle"""
    pull = pulls.get(number)
    if pull is not None:
        return not pull.conflicting and hand.head == pull.head and untouched(hand, pull.updated)
    updated = issues.get(number)
    return updated is not None and untouched(hand, updated)


def woken(hand: Hand, marker: Marker | None) -> bool:
    """Spec 089 (S-089-12): the item the subject's newest waits-on marker by the bot names was
    updated after the hand, so the subject is no longer idle; False with no such marker, or one
    whose item GitHub answered null for"""
    return marker is not None and marker.read is not None and marker.read.updated > hand.at


FINISHED = frozenset({"SUCCESS", "FAILURE", "ERROR"})  # spec 137: a head's rollup once its checks ended


def pushed(hand: Hand, pull: Pull | None) -> bool:
    """S-137-10: the hand's session ended ok and the change check reads a head other than the
    hand's whose check rollup finished; a session still running, or one that ended any other
    way, never"""
    return (
        hand.ended is End.OK
        and pull is not None
        and hand.head is not None
        and pull.head.sha != hand.head.sha
        and pull.head.rollup in FINISHED
    )


def checking(hand: Hand, pull: Pull | None) -> str | None:
    """S-137-11: the first seven hex digits of the new head a hand whose session ended ok waits
    on while its checks run (a rollup of PENDING, EXPECTED, or none); None otherwise"""
    if hand.ended is not End.OK or pull is None or hand.head is None or pull.head.sha == hand.head.sha:
        return None
    return None if pull.head.rollup in FINISHED else pull.head.sha[:7]


def released(hand: Hand, number: int, pulls: Mapping[int, Pull], cleared: Mapping[int, dt.datetime]) -> bool:
    """Spec 137: a PRS_OPEN subject's hand stops holding it, within retry_hours or past them,
    when every item it depends on (S-160-23) closed with the latest close after the
    hand's at (cleared, S-137-7, S-137-8), or when a push to it finished its checks after its
    session ended ok (S-137-10)"""
    closed = cleared.get(number)
    return (closed is not None and closed > hand.at) or pushed(hand, pulls.get(number))


def freed_issue(hand: Hand, listed: ListedItem | None) -> bool:
    """Spec 168 (S-168-4): an ISSUES subject's hand stops holding it, within retry_hours or past
    them, when every item it depends on (S-160-23: its blocked-by relations and waits-on pairs, the
    list read's blockers of it) closed, with the latest close after the hand's at, as spec 137
    ends a pull request's (released). One the list read doesn't name, with no blocker, with one
    still open, or whose last blocker closed at or before the hand stays held (S-168-5, S-061-3)"""
    if listed is None or not listed.blockers:
        return False
    closes = [b.closed_at for b in listed.blockers if b.closed and b.closed_at is not None]
    return len(closes) == len(listed.blockers) and max(closes) > hand.at


def untouched(hand: Hand, updated: dt.datetime) -> bool:
    """A subject's updatedAt earlier than its hand's at less CURSOR_OVERLAP: nobody wrote on it
    since the hand"""
    return updated < hand.at - CURSOR_OVERLAP


def walk(
    source: Source,
    changes: Changes,
    swept: Swept,
    handed: Handed,
    now: dt.datetime,
    retry: dt.timedelta,
    lands: bool,
    dead: str | None = None,
    idle_days: int = 0,
    waited_read: Mapping[ItemRef, WaitedItem] | None = None,
    claimed: Callable[[], Mapping[int, Claim]] | None = None,
    questions: int | None = None,
    pick: Pick | None = None,
    *,
    room: int = 1,
    one_each: bool = False,
    live: Live | None = None,
    cleared: Mapping[int, dt.datetime] | None = None,
    wip: int | None = None,
    trace: dict[int, Met] | None = None,
) -> Walked:
    """Read the tiers in order and stop at the first item not handed within retry: tiers 1, 3,
    4, and 6 from their own read, tier 2 from its read and the sweep's BOT_STALLED, 5 and 7
    from the sweep; a sweep row of a kind no longer swept (an UNANNOUNCED written before D-69)
    is never an item.
    An item is a row that needs an agent, but a land-stage one (LAND_DUE, the land window's queue
    head, spec 056; PRS_OPEN; and AGENT_DRAFT, whose session marks a draft ready, #914) only when
    land isn't observe.
    An item with subjects (spec 061) is taken whole when its fingerprint was handed within
    retry, as a handed.json from before spec 061 holds it; else it is the item cut to its
    subjects not taken, a subject taken when handed within retry or idle past it, and no item
    when every one is; a hand of the dead session (dead, a capped one whose hands handed keeps)
    is never idle (spec 061), nor is one whose session ended anything but ok (S-089-3), nor one
    whose newest waits-on marker by the bot names an item updated since the hand (S-089-12). The
    updatedAt of a tier's issue subjects past retry, and the markers of its subjects past retry,
    are each read once for the tier, in one query per PAGE, and not at all when it has none. A
    hand marked idle records the item its subject's marker names, if any, as waits (S-092-2).
    A subject whose hand reads idle and is due after idle_days (Hand.due, 0 never) is not taken:
    it is handed again as a changed one is, and named in Walked.idle (S-092-5); whether its
    waits names a closed item is read from waited_read, the change check's read, and the markers'.
    Spec 102: claimed gives the live claims of holders other than the gate's own sessions, by
    number, read once, when a subject would be handed and not before (S-102-10); a subject with
    one is taken as a handed subject is (S-102-4), its hand past retry dropped, since another
    holder works it now and only its claim's lapse, cursor.json's claims_until, is a change.
    Spec 120: questions, [agents] questions (None: no limit). Once the waiting tier is read, with
    that many items or more in the NEEDS_DECISION rows read so far, a row of a BUILD kind is no
    item: it is neither handed nor taken, an expedite one too, and Walked.questions names the
    limit, the waiting items, and the issues of the rows held back (S-120-2). A held subject's
    idle hand keeps its mark, save one due after idle_days, which drops: the subject is handed
    once the limit frees it, and until then its hand is no change.
    Spec 123: with pick, the walk reads the list once on reaching tier 4, and reads tiers 4 and
    6 only when due_items names an item; else it reads neither, names neither in its tiers, meets
    the hands of their subjects of open items, which keep their marks (Walked.kept), and with
    questions counts the open items labelled needs-decision as waiting (S-123-3, S-123-5).
    Spec 116: room, the sessions the gate may still start, is how many untaken items the walk
    holds before it stops (S-116-8): the first is Walked.item, the others Walked.more, in walk
    order, and a walk that holds fewer reads on until the tiers end; room 1 stops at the first,
    as D-58 says. one_each, with [agents] max_sessions above 1, cuts an item with subjects to
    its first untaken subject and hands each next one as its own item (S-116-9); without it
    the cut item keeps every untaken subject (spec 061). live, the gate's live sessions: a
    subject or an item one of them was handed, or a subject one of their claims holds, is
    taken in whichever tier names it, whatever retry_hours says, never idle, and no change
    (S-116-7). A subject an earlier item of the same walk holds is met and skipped. A LAND_DUE
    row, which has no subjects, is taken and skipped by the pull request it names (landing_number).
    Spec 137: a PRS_OPEN subject's hand that released reads ends, by cleared (each open pull
    request's latest close of the items it depends on, when every one closed) or by a
    push whose checks finished after its session ended ok, holds it neither within retry nor
    as idle: it is handed as a changed subject is. One that waits on a new head's checks names
    that head in Walked.checks when it is the first taken.
    Spec 168: an ISSUES subject's hand ends as a pull request's does, read from the list read once
    the walk made it: when every blocker the list read gives it closed, the latest after the hand's
    at (freed_issue); without the list read, or with no such close, it holds as before (S-061-3).
    Spec 130: a build row's subject (a candidate) is handed only when start.holds holds nothing
    for it (S-130-12): the questions limit above, its open blockers on the list read and its
    start record's holds are read once its tier is, and a held subject is no item, never handed
    nor taken, its idle hand kept or dropped as a subject the questions limit holds. Its claim
    clause is read where a subject would be handed (S-102-10), and a claimed candidate is taken
    as spec 102 says. Walked.held names every held candidate, tier 6's BLOCKED ones too, with
    its clauses. A BLOCKED candidate whose only open blockers are stack bases (start.stack_bases:
    a base pull request the change check read with a ref-safe head branch) is the build row
    `ISSUES UNBLOCKED #N stack on #P`, read by the predicate as any build row (S-130-6). wip,
    [agents] wip (None: no limit): the tier 6 read's ISSUES_IN_PROGRESS row and the build
    subjects the walk already holds count in progress, so it hands at most the room left, the
    rest held by the wip clause (S-130-9); Walked.wip names the room when that clause held every
    candidate met and no build row is handed (S-130-13).
    Spec 141: trace, a listing's record (S-141-2), gets each subject's Met the first time the walk
    meets it in a tier's row, as it decides it; the walk decides as it would without it"""
    if room < 1:
        raise ValueError(f"room must be at least 1, got {room}")
    alive = Live() if live is None else live
    live_hands = {k: h for k, h in handed.hands.items() if h.session in alive.at}
    live_subjects: dict[int, Hand] = {}
    for key, live_hand in live_hands.items():
        if (named := hand_subject(key)) is not None:
            live_subjects.setdefault(named[1], live_hand)
    for n, session in alive.numbers.items():
        live_subjects.setdefault(n, alive.hand(session))

    def live_item(item: Finding) -> Hand | None:
        key = item_key(item)
        if key in live_hands:
            return live_hands[key]
        session = alive.items.get(key)
        return None if session is None else alive.hand(session)

    def meet(n: int, status: model.Walk, row: Finding, tier: int, **how: Any) -> None:
        """S-141-2: a listing's record of the subject, the first time the walk met it; a row that
        would hand it replaces what an earlier row read, since the tick hands it there"""
        if trace is not None and (n not in trace or (status is model.Walk.HAND and trace[n].walk is not status)):
            trace[n] = Met(status, row, tier, **how)

    def taken_as(given: Hand) -> model.Walk:
        """S-141-2: a hand that holds its subject: running while a live session holds it, backoff
        past an end other than ok, else handed (it ended ok, or its session is gone with no end)"""
        if given.session in alive.at:
            return model.Walk.RUNNING
        return model.Walk.HANDED if given.ended in (None, End.OK) else model.Walk.BACKOFF

    picks: list[Picked] = []  # spec 116: the untaken items held so far, in walk order
    picked: set[int] = set()  # and the subjects they hold
    read: list[int] = []
    skip = False  # spec 123: the list read shows no item due, so tiers 4 and 6 aren't read
    skipped: frozenset[str] = frozenset()
    opened: frozenset[int] | None = None  # the numbers the list read open, once read
    waited = dict(waited_read or {})
    rows: list[Finding] = []
    taken: tuple[Finding, Hand | None, str | None, Claim | None] | None = None
    marked: dict[str, ItemRef | None] = {}
    met: set[str] = set()  # the subjects this walk met
    found_claims: list[Mapping[int, Claim]] = []  # spec 102: the claims, once read
    holding: dict[str, Claim] = {}  # spec 102: the subjects a claim took, by key
    asked: tuple[int, ...] | None = None  # spec 120: the waiting items, once the limit is reached
    back: set[int] = set()  # and the issues of the build rows held back for it
    freed: set[str] = set()  # and the held subjects whose idle hand was due, by key: their hands drop
    ended_waits = dict(cleared or {})  # spec 137: each pull request's latest close of what it waited on
    checks: dict[str, str] = {}  # S-137-11: the held subjects waiting on a new head's checks, by key
    held: dict[int, tuple[Held, ...]] = {}  # spec 130: the candidates the start predicate held
    listing_read: Listing | None = None  # spec 123: the list read, once read: the blocker clause's waits
    flying: tuple[int, ...] | None = None  # S-130-9: the agents' issues in progress, once tier 6 is read
    # spec 130: the open pull requests as the clauses read them: a stack base's, and the items asked
    open_pulls = tuple(OpenPull(n, p.branch, p.fork, p.asked) for n, p in changes.pulls.items())

    def building() -> int:
        """S-130-9: the build subjects the walk already holds to hand, which count in progress"""
        return sum(len(subjects(p.item) or ()) for p in picks if p.item.kind in BUILD)

    def wip_room(more: int = 0) -> Room | None:
        if wip is None:
            return None
        if flying is None:
            raise ReleaseError(
                "watch_state.py's tier 6 read printed no ISSUES_IN_PROGRESS row while [agents] wip is set;"
                " the gate and its watch_state.py read the config differently"
            )
        return Room(wip, flying, building() + more)

    def facts(item: Finding, claim: Claim | None = None, more: int = 0) -> Facts:
        """Spec 130: what the predicate reads beside a candidate's record: the list read's waits,
        the questions limit once reached, a claim the walk read, the stack bases' pull requests,
        the items labelled needs-decision, and the wip room with more build subjects held"""
        listed = {} if listing_read is None else {n: i.blockers for n, i in listing_read.items.items()}
        # without a list read, the waiting tier's NEEDS_DECISION rows read so far name the items asked
        listed_asked = (
            frozenset(waiting_items(rows))
            if listing_read is None
            else {n for n, i in listing_read.items.items() if i.asked}
        )
        # asked is set once the limit is reached, so the limit reads reached exactly then
        return gather(
            item.subject,
            open_pulls,
            listed_asked,
            blockers=listed,
            claim=claim,
            questions=questions,
            waiting=asked or (),
            wip=wip_room(more),
        )

    def stacks(row: Finding) -> list[Finding]:
        """S-130-6: each of tier 6's BLOCKED candidates whose only open blockers are stack bases,
        as the build row `ISSUES UNBLOCKED #N stack on #P`"""
        found = []
        for n, record in row.start:
            asked_of = Candidate(n, record)
            base = stack_bases(asked_of, facts(row))
            if not base or blocker(asked_of, facts(row)):
                continue
            notes = "".join(f" stack on #{pr}" for pr in dict.fromkeys(h.pr for h in base))
            fix = f"/shipmill:github-issue-triage {row.subject}"  # watch_state.py's ISSUES row's fix
            found.append(Finding(ISSUES, row.subject, f"UNBLOCKED #{n}{notes}", True, (), fix, start=((n, record),)))
        return found

    def hold(item: Finding, n: int, found: tuple[Held, ...]) -> None:
        """A held build subject (S-130-12): named with its clauses; its idle hand keeps its mark,
        save one due after idle_days, whose hand drops (as S-120-2 says)"""
        held[n] = found
        meet(n, model.Walk.HELD, item, tier_of(item), held=found)
        if Clause.QUESTIONS in clauses(found):
            back.add(n)
        key = subject_key(item, n)
        given = handed.hands.get(key)
        # an idle hand due after idle_days would be handed (S-092-5): held, its hand drops, as
        # a claimed subject's does, or its being due would make every tick walk; any other
        # subject stays met, so an idle hand of one keeps its mark
        if given is not None and given.due(now, idle_days, waited):
            freed.add(key)
        else:
            met.add(key)

    def wip_held() -> Room | None:
        """S-130-13: the wip room when its clause held every candidate the walk met and the walk
        holds no build row to hand"""
        found = wip_room() if wip is not None and flying is not None else None
        if found is None or not held or any(p.item.kind in BUILD for p in picks):
            return None
        return found if all(Clause.WIP in clauses(h) for h in held.values()) else None

    def predicate(item: Finding) -> Finding | None:
        """Spec 130: a build row less the subjects the start predicate holds, None when it holds
        every one; each held subject's idle hand keeps its mark, save one due after idle_days,
        whose hand drops (S-130-12, as S-120-2 says)"""
        numbers = subjects(item)
        if not numbers:  # a build row naming no issue: none can be asked, so none starts
            return None
        free = []
        for n in numbers:
            found = holds(candidate(item, n), facts(item), now)
            if not found:
                free.append(n)
                continue
            hold(item, n, found)
        if len(free) == len(numbers):
            return item
        return cut(item, free) if free else None

    def limit() -> Questions | None:
        return None if questions is None or asked is None else Questions(questions, asked, tuple(sorted(back)))

    def claim_on(number: int) -> Claim | None:
        if claimed is None:
            return None
        if not found_claims:
            found_claims.append(claimed())
        return found_claims[0].get(number)

    def ending(handed_now: Handed) -> Handed:
        """The walk's hands less those of the subjects a claim took (spec 102), and of the held
        build subjects whose idle hand was due (spec 120)"""
        return Handed({k: h for k, h in handed_now.hands.items() if k not in holding and k not in freed})

    def lapse() -> dt.datetime | None:
        return min((c.until.value for c in holding.values()), default=None)

    def stop_here() -> Walked:
        """The walk stopped at the items it holds: the first is the item it hands (spec 116)"""
        first, *rest = picks
        return Walked(
            first.item,
            first.tier,
            None,
            None,
            tuple(read),
            tuple(rows),
            swept,
            cut=first.cut,
            handed=ending(handed.marked(marked).unmarked(unmet(handed, met, changes))),
            idle=first.idle,
            claims_until=lapse(),
            questions=limit(),
            kept=skipped,
            listed=opened,
            more=tuple(rest),
            held=tuple(held.items()),
            wip=wip_held(),
        )

    for number in TIERS:
        if pick is not None and number == WAITING_TIER:
            listing = pick.read()
            listing_read = listing
            opened = frozenset(listing.items)
            skip = (
                not pick.whole
                and not due_items(listing, pick, handed, now, retry, idle_days, waited)
                and not prints_due(handed, now, retry)
            )
            if skip:
                skipped = frozenset(listed_hands(listing, handed))
                met.update(skipped)
                skipped |= printed_hands(handed)  # S-123-5
                if (
                    questions is not None
                    and len(waiting := sorted(n for n, i in listing.items.items() if i.asked)) >= questions
                ):
                    asked = tuple(waiting)  # S-123-5: no build row is read, so none is held back
        if skip and number in LISTED_TIERS:
            continue
        found: list[Finding] = []
        own: list[Finding] = []  # this tier's own read, which may hold an earlier tier's kind
        if number in READ:
            own = source.tier(number, changes)
            found += own
            flying = in_progress(own) if flying is None else flying
        found += [r for r in swept.rows if r.state in SWEPT and tier_of(r) == number]
        if number == PLAN_TIER:  # S-149-8: the plans waiting on the maintainer, in no tier's kinds: no item
            found += [r for r in swept.rows if r.state in PLAN_ROWS]
        read.append(number)
        rows += found
        # A tier's read may name an earlier tier's kind (tier 6's DECIDED, relayed with the label
        # off, which tier 4 never reads): it is taken here; the sweep's rows only in their own tier
        mine = [f for f in found if tier_of(f) == number or (f in own and tier_of(f) < number)]
        if questions is not None and number == WAITING_TIER and len(waiting := waiting_items(rows)) >= questions:
            asked = tuple(waiting)
        # spec 130: a build row is an item only for the subjects the start predicate holds nothing
        # for (S-130-12), the questions limit's S-120-2 among its clauses
        mine += [s for f in own if f.state == HELD_ISSUES for s in stacks(f)]  # S-130-6: a stack is a build row
        mine = [kept for f in mine if (kept := predicate(f) if f.kind in BUILD else f) is not None]
        for f in own:  # tier 6's BLOCKED candidates, no item: named with what holds them
            if f.state == HELD_ISSUES:
                for n, record in f.start:
                    if by_record := holds(Candidate(n, record), facts(f), now):
                        held.setdefault(n, by_record)
                        meet(n, model.Walk.HELD, f, number, held=by_record)
        items = order(f for f in mine if (f.agent and f.state not in LANDING) or (lands and f.state in LANDING))
        issues = source.issues(past) if (past := past_issues(items, changes, handed, now, retry)) else {}
        woke = source.waited(late) if (late := past_subjects(items, handed, now, retry)) else {}
        waited |= {m.item: m.read for m in woke.values() if m.read is not None}
        for item in items:
            hand = handed.taken(item, now, retry) or live_item(item)
            numbers = subjects(item)
            if hand is not None:
                taken = taken or (item, hand, None, None)
                for n in numbers if numbers is not None else whole_number(item):
                    meet(n, taken_as(hand), item, number, hand=hand)
                continue
            if numbers is None:
                if any(p.item == item for p in picks):  # spec 116: a row two tiers print, held once
                    continue
                if (landing := landing_number(item)) is not None:  # #3383: held as a PRS_OPEN row's subject is
                    if landing in picked:
                        continue
                    if (busy := live_subjects.get(landing)) is not None:  # S-116-7
                        taken = taken or (item, busy, None, None)
                        meet(landing, model.Walk.RUNNING, item, number, hand=busy)
                        continue
                    if (claimed_by := claim_on(landing)) is not None:  # S-102-4
                        key = subject_key(item, landing)
                        holding[key] = claimed_by
                        taken = taken or (item, None, key, claimed_by)
                        meet(landing, model.Walk.CLAIMED, item, number, claim=claimed_by)
                        continue
                    picked.add(landing)
                picks.append(Picked(item, number))
                for n in whole_number(item):  # S-141-2: a whole item named by its subject, as #N
                    meet(n, model.Walk.HAND, item, number)
                if len(picks) >= room:
                    return stop_here()
                continue
            left: list[int] = []
            due: list[tuple[int, int]] = []
            first: tuple[str, Hand | None, Claim | None] | None = None
            for n in numbers:
                key = subject_key(item, n)
                met.add(key)
                if n in picked:  # spec 116: an earlier item of this walk holds it
                    continue
                if (busy := live_subjects.get(n)) is not None:  # S-116-7: a live session holds it
                    first = first or (key, busy, None)
                    meet(n, model.Walk.RUNNING, item, number, hand=busy)
                    continue
                given = handed.hands.get(key)
                days: int | None = None  # spec 092: a due idle hand's whole days
                # spec 137: a pull request's hand ends when what it waited on closed, or a push finished its checks;
                # spec 168: an issue's when what it depends on closed after the hand, as the list read gives it
                ends = given is not None and (
                    released(given, n, changes.pulls, ended_waits)
                    if item.state == PRS_OPEN
                    else item.state == ISSUES
                    and listing_read is not None
                    and freed_issue(given, listing_read.items.get(n))
                )
                if given is None or ends:
                    pass
                elif given.within(now, retry):
                    first = first or (key, given, None)
                    meet(n, taken_as(given), item, number, hand=given)
                    if item.state == PRS_OPEN and (sha := checking(given, changes.pulls.get(n))) is not None:
                        checks[key] = sha
                    continue
                elif (
                    given.ended in (None, End.OK)
                    and given.session != dead
                    and idle(given, n, changes.pulls, issues)
                    and not woken(given, woke.get(n))
                ):
                    waits = None if (marker := woke.get(n)) is None else marker.item
                    parked = replace(given, idle=True, waits=waits)
                    if not parked.due(now, idle_days, waited):
                        marked[key] = waits
                        first = first or (key, parked, None)
                        meet(n, model.Walk.IDLE, item, number, hand=parked)
                        continue
                    days = (now - given.at).days  # spec 092: handed once more, on time
                # else changed since its hand: handed again, its hand replaced
                claimed_by = claim_on(n)
                if item.kind in BUILD and claimed_by is not None:
                    # S-130-8: the start predicate's claim clause, read where a subject would be handed
                    by_claim = holds(candidate(item, n), facts(item, claimed_by), now)
                    claimed_by = claimed_by if Clause.CLAIM in clauses(by_claim) else None
                    if claimed_by is not None:
                        held[n] = by_claim
                if claimed_by is not None:  # S-102-4: another holder works it
                    holding[key] = claimed_by
                    first = first or (key, None, claimed_by)
                    # S-141-2: claimed until the claim lapses, a build subject's claim clause too (S-130-8)
                    meet(n, model.Walk.CLAIMED, item, number, claim=claimed_by)
                    continue
                left.append(n)
                if days is not None:
                    due.append((n, days))
            if item.kind in BUILD and (space := wip_room()) is not None:
                # S-130-9: the build subjects past the room left under wip are held by its clause
                over = left[space.left :]
                left = left[: space.left]
                for n in over:
                    hold(item, n, holds(candidate(item, n), facts(item, more=len(left)), now))
            # S-116-9: one subject per session with max_sessions above 1, each next one its own item
            for chosen in [[n] for n in left] if one_each else [left] if left else []:
                whole = len(chosen) == len(numbers)
                shown = tuple((n, d) for n, d in due if n in chosen)
                handing = item if whole else cut(item, chosen)
                picks.append(Picked(handing, number, () if whole else tuple(chosen), shown))
                picked.update(chosen)
                for n in chosen:
                    meet(n, model.Walk.HAND, item, number)
                if len(picks) >= room:
                    return stop_here()
            if first is not None and not left:
                taken = taken or (item, first[1], first[0], first[2])
    if picks:  # spec 116: the tiers ended before the walk held room items
        return stop_here()
    first_item, hand, taken_key, claim = (None, None, None, None) if taken is None else taken
    # a walk that read every tier met every item: an idle hand it didn't meet is no item's now
    marks = handed.marked(marked)
    ending_hands = ending(Handed({k: h for k, h in marks.hands.items() if not h.idle or k in met}))
    return Walked(
        None,
        None,
        first_item,
        hand,
        tuple(read),
        tuple(rows),
        swept,
        taken_key,
        (),
        ending_hands,
        (),
        claim,
        lapse(),
        limit(),
        skipped,
        opened,
        checks=None if taken_key is None else checks.get(taken_key),
        held=tuple(held.items()),
        wip=wip_held(),
    )


def unmet(handed: Handed, met: set[str], changes: Changes) -> list[str]:
    """The idle hands a walk that stopped at an item didn't meet, whose subject the change check
    shows changed since the cursor (updated, or a pull request's head moved), or a pull request
    that conflicts with its base, never idle (D-168): their mark comes off, so they count as past
    retry_hours again and the next walk reads them, since the next change check, from the new
    cursor, no longer shows that change. With a source that can't tell (forced), every one"""
    found = []
    for key, hand in handed.hands.items():
        if not hand.idle or key in met:
            continue
        number = int(key.rsplit("#", 1)[1])
        pull = changes.pulls.get(number)
        moved = pull is not None and (pull.head != hand.head or pull.conflicting)
        if changes.forced or number in changes.updated or moved:
            found.append(key)
    return found


def past_subjects(items: Sequence[Finding], handed: Handed, now: dt.datetime, retry: dt.timedelta) -> list[int]:
    """The subjects, issues and pull requests, of a tier's items whose hands are past retry and
    could read idle (their session ended ok, or has no end), not taken whole: the ones whose
    waits-on marker the walk reads (spec 089)"""
    found = set()
    for item in items:
        if handed.taken(item, now, retry) is not None:
            continue
        for n in subjects(item) or ():
            hand = handed.hands.get(subject_key(item, n))
            if hand is not None and not hand.within(now, retry) and hand.ended in (None, End.OK):
                found.add(n)
    return sorted(found)


def past_issues(
    items: Sequence[Finding], changes: Changes, handed: Handed, now: dt.datetime, retry: dt.timedelta
) -> list[int]:
    """The issue subjects of a tier's items whose hands are past retry, not taken whole: the
    ones whose updatedAt the walk reads; a pull request's comes from the change check"""
    found = set()
    for item in items:
        if handed.taken(item, now, retry) is not None:
            continue
        for n in subjects(item) or ():
            hand = handed.hands.get(subject_key(item, n))
            if hand is not None and not hand.within(now, retry) and n not in changes.pulls:
                found.add(n)
    return sorted(found)


# -- the listing (spec 141) -------------------------------------------------------------------

LISTING_SCHEMA = 2  # S-141-1: `gate --dry-run --walk --json`'s listing keys, raised from queue's 1
LISTING_ROOM = 1_000_000  # S-141-3: a listing's walk holds every untaken item, so it reads every tier to its end
VIEWS = ("holder", "tier")  # S-141-6: the text's views, the first the default
ROW_PART = re.compile(r"#(\d+)(?: \(([^)]*)\))?")  # a report row's `#N` or `#N (...)` part
REF_IN = re.compile(rf"({WAITED_REPO})#[1-9]\d*")  # an owner/name#N a WAITS_ON part names
NUMBERED = re.compile(r"#(\d+)")
REPORT_ROWS = frozenset(
    {"NEEDS_DECISION", "UNTRUSTED", "AGENT_DRAFT_HELD", "VETOED", model.PLAN_ROW}
)  # S-149-8: a plan
ROLE_MAINTAINER = f"{ROLE_PREFIX}maintainer"  # D-153's label


@dataclass(frozen=True, slots=True)
class GateVerdict:
    """S-141-5: pr_gate.py's verdict of one pull request as the merge reads it: its word, the full
    head its line names (None without one), and its lines as printed, the verdict line first"""

    word: str
    head: str | None
    lines: tuple[str, ...]

    def record(self) -> dict[str, object]:
        return {"verdict": self.word, "head": self.head, "lines": list(self.lines)}


@dataclass(frozen=True, slots=True)
class Verdicts:
    """S-141-5: the listing's one pr_gate.py run: each pull request's verdict it printed, and the
    first line of what it said when it exited 2 or left a pull request out"""

    read: Mapping[int, GateVerdict]
    error: str | None = None


@dataclass(frozen=True, slots=True)
class ListingReads:
    """S-141-1: what a listing reads beside its walks, each a read the tick already made: the
    checkout it ran in, tier 6's triage_state.py reading of every open issue (snapshot.json's,
    by number) and the flags it was read with, each open pull request's not-closed dependency
    targets, and the pr_gate.py run"""

    checkout: str
    triage: Mapping[int, Mapping[str, Any]]
    flags: tuple[str, ...]
    pull_waits: Mapping[int, tuple[model.ItemRef, ...]]
    verdicts: Verdicts


def row_names(row: Finding) -> dict[int, tuple[str, str]]:
    """S-141-1: the open items a watch row names, each with the row as the listing names it (an
    ISSUES row by its triage state, a PRS_PARKED row by its part) and its part of the detail"""
    numbers = subjects(row)
    if numbers is not None:
        return {n: (row.kind, row.detail) for n in numbers}
    if row.state == "PRS_PARKED":
        found: dict[int, tuple[str, str]] = {}
        for part in row.detail.split("; "):
            word, _, rest = part.partition(" ")
            for m in ROW_PART.finditer(rest):
                found.setdefault(int(m[1]), (f"PRS_PARKED {word}", f"{word} {m[0]}"))
        return found
    if row.state in REPORT_ROWS:
        return {int(m[1]): (row.state, m[0]) for m in ROW_PART.finditer(row.detail)}
    if (own := NUMBERED.fullmatch(row.subject)) is not None:
        return {int(own[1]): (row.kind, row.detail)}
    return {}


def whole_number(item: Finding) -> tuple[int, ...]:
    """S-141-2: the open item a whole item (one subjects() splits into none) names, when its
    subject is `#N`, such as LAND_DUE's or INCIDENT_OPEN's; none otherwise"""
    own = NUMBERED.fullmatch(item.subject)
    return () if own is None else (int(own[1]),)


def handed_subjects(found: Walked) -> tuple[int, ...]:
    """The subjects a walk's items hold, in walk order: its first item's, then its more's"""
    items = ([] if found.item is None else [found.item]) + [p.item for p in found.more]
    named = ((subjects(item), item) for item in items)
    return tuple(dict.fromkeys(n for found, item in named for n in (whole_number(item) if found is None else found)))


def utc(at: dt.datetime) -> str:
    """A time as a listing's reason names it: `2026-12-13 09:12`, before ` UTC`"""
    return at.astimezone(dt.UTC).strftime("%Y-%m-%d %H:%M")


def iso(at: dt.datetime | None) -> str | None:
    return None if at is None else at.astimezone(dt.UTC).isoformat()


@dataclass(frozen=True, slots=True)
class Status:
    """One item's walk status before its record: S-141-1's walk, reason, until, session, own
    holder, and a held one's clause; S-149-10: walk None for an item a tick didn't walk, its
    reason saying why"""

    walk: model.Walk | None
    reason: str
    own: model.Holder
    until: dt.datetime | None = None
    session: str | None = None
    clause: model.ClauseHold | None = None


def met_status(
    n: int, seen: Met, handing: Sequence[int], order: Sequence[int], repo: str, retry: dt.timedelta, idle_days: int
) -> Status | None:
    """S-141-2: the status of a subject a tier's row named, as the walk met it; None for a held
    one, whose holder the listing reads from the item"""
    hand = seen.hand
    if seen.walk is model.Walk.HAND:
        if n in handing:
            return Status(model.Walk.HAND, f"would hand: tier {seen.tier} {seen.row.kind}", model.Holder.AGENT)
        at = order.index(n)
        before = next((m for m in reversed(order[:at])), None)
        reason = "due" if before is None else f"due: after #{before}"
        return Status(model.Walk.DUE, reason, model.Holder.AGENT)
    if seen.walk is model.Walk.CLAIMED and seen.claim is not None:
        until = seen.claim.until.value
        reason = f"claimed by {seen.claim.holder} until {utc(until)} UTC"
        return Status(model.Walk.CLAIMED, reason, model.Holder.AGENT, until)
    if hand is None:
        return None
    given = f"handed to session {hand.session} at {utc(hand.at)} UTC"
    if seen.walk is model.Walk.RUNNING:
        return Status(
            model.Walk.RUNNING, f"running in session {hand.session}", model.Holder.AGENT, session=hand.session
        )
    if seen.walk is model.Walk.HANDED:
        retried = hand.retried(retry)
        ended = "" if hand.ended is None else f", ended {hand.ended.value}"
        reason = f"{given}{ended}; handed again after {utc(retried)} UTC, or when it changes"
        return Status(model.Walk.HANDED, reason, model.Holder.AGENT, retried, hand.session)
    if seen.walk is model.Walk.BACKOFF:
        retried = hand.retried(retry)
        end = "" if hand.ended is None else hand.ended.value
        reason = f"{given}, ended {end}; retried after {utc(retried)} UTC"
        return Status(model.Walk.BACKOFF, reason, model.Holder.ATTENTION, retried, hand.session)
    if seen.walk is model.Walk.IDLE:
        since = f"idle since {utc(hand.at)} UTC"
        if hand.waits is not None:
            other = hand.waits.repo.casefold() != repo.casefold()
            own = model.Holder.ELSEWHERE if other else model.Holder.NOBODY
            return Status(model.Walk.IDLE, f"{since}: waits on {hand.waits}", own, session=hand.session)
        due = None if idle_days == 0 or hand.wake else hand.at + dt.timedelta(days=idle_days)
        reason = f"{since}: handed again once it changes"
        return Status(model.Walk.IDLE, reason, model.Holder.NOBODY, due, hand.session)
    return None


def clause_of(held: Held, repo: str) -> model.ClauseHold:
    """S-149-1: a held reading's clause, with the open item of this repo its holder comes through
    when spec 130 names one: a clause whose holder is nobody by itself is held through its item, and
    one with a holder of its own (a stack's maintainer, another repo's elsewhere) through none"""
    if str(held.clause) in model.DIRECT_CLAUSES:
        return model.ClauseHold(held.clause)
    on = held.on
    if held.holder is model.Holder.NOBODY and on is not None and on.repo.casefold() == repo.casefold():
        return model.ClauseHold(held.clause, on.number)
    return model.ClauseHold(held.clause)


def held_status(held: tuple[Held, ...], waiting: model.Holder, questions: Questions | None, repo: str) -> Status:
    """S-141-2, S-149-1: a held candidate: its first clause, its reason (a questions limit as spec
    141 words it), and its own holder: a direct clause's, or the item's waiting one"""
    first = held[0]
    clause = clause_of(first, repo)
    if first.clause is Clause.QUESTIONS and questions is not None:
        reason = f"questions limit: {len(questions.waiting)} wait on you"
    else:
        reason = f"{first.clause}: {first.reason}"
    if str(first.clause) in model.DIRECT_CLAUSES:
        own = first.holder
    elif clause.on is None and first.holder is model.Holder.ELSEWHERE:
        own = model.Holder.ELSEWHERE
    else:
        own = waiting
    return Status(model.Walk.HELD, reason, own, clause=clause)


@dataclass(frozen=True, slots=True)
class Listed:
    """S-141-1: the listing: the repo, the checkout it ran in, one reading per open item ascending
    by number, each reading's tier-and-row place in the walk's order (None for an item no tier's
    row names), and the open issue and pull request counts; S-149-5, S-149-6: each reading placed
    through its chain by model.chain, run once over the readings; S-149-9: what the walk takes and
    what an answer frees, by model.next_of"""

    repo: str
    checkout: str
    readings: tuple[model.Reading, ...]
    places: Mapping[int, tuple[int, int, int] | None]
    placed: Mapping[int, model.Placement]
    next: model.Next

    @property
    def issues(self) -> int:
        return sum(1 for r in self.readings if r.item.kind is model.Kind.ISSUE)

    @property
    def pulls(self) -> int:
        return sum(1 for r in self.readings if r.item.kind is model.Kind.PULL)

    def split(self) -> dict[str, dict[str, list[int]]]:
        """S-094-1's seven holders, each item on its record's holder, placed through its chain
        (spec 149, section 4)"""
        found: dict[str, dict[str, list[int]]] = {h.value: {"issues": [], "pulls": []} for h in model.Holder}
        for r in self.readings:
            holder = self.placed[r.number].holder
            found[holder.value]["issues" if r.item.kind is model.Kind.ISSUE else "pulls"].append(r.number)
        return found

    def record(self) -> dict[str, object]:
        """S-141-1: the keys `--json` prints beside the decision's, schema first"""
        return {
            "schema": LISTING_SCHEMA,
            "repo": self.repo,
            "checkout": self.checkout,
            "totals": {"issues": self.issues, "pulls": self.pulls},
            "split": self.split(),
            "items": [reading_record(r, self.placed[r.number]) for r in self.readings],
            "next": self.next.record(),  # S-149-9
        }

    def lines(self, view: str) -> list[str]:
        """S-141-6: the repo, its totals, and its open items, then the records by holder or by
        the walk's tier and row; S-149-9: what the walk takes and what an answer frees first,
        right after the decision's line; S-149-11: the holder view groups each record under its
        placed holder, and a line whose holder came through the chain ends ` via #<root>`"""
        if view not in VIEWS:
            raise ValueError(f"a listing's view is one of {', '.join(VIEWS)}, got {view!r}")
        found = [
            *self.next.lines(),
            f"{self.repo}: {counted(self.issues, 'open issue', 'open issues')},"
            f" {counted(self.pulls, 'pull request', 'pull requests')}",
            f"  open items: {len(self.readings)}",
        ]
        behind = {r.number: waiting_behind(r, self.repo) for r in self.readings}

        def shown(r: model.Reading) -> list[str]:
            return reading_lines(r, behind[r.number], self.placed[r.number])

        if view == "holder":
            for holder in model.PRECEDENCE:
                label = dict(model.LINES)[holder]
                held = [r for r in self.readings if self.placed[r.number].holder is holder]
                if not held:
                    found.append(f"  {label}: none")
                    continue
                found.append(f"  {label}")
                lead = sorted((r for r in held if behind[r.number]), key=lambda r: (-len(behind[r.number]), r.number))
                for r in [*lead, *(r for r in held if not behind[r.number])]:
                    found += shown(r)
            return found
        placed = sorted((r for r in self.readings if self.places[r.number] is not None), key=self.place)
        heading = None
        for r in placed:
            item = r.item
            if (item.tier, item.row) != heading:
                heading = (item.tier, item.row)
                found.append(f"  tier {item.tier} {item.row}")
            found += shown(r)
        rest = [r for r in self.readings if self.places[r.number] is None]
        if rest:
            found.append("  no tier")
            for r in rest:
                found += shown(r)
        return found

    def place(self, reading: model.Reading) -> tuple[int, int, int]:
        found = self.places[reading.number]
        if found is None:
            raise ValueError(f"#{reading.number} has no place in the walk's order")
        return found


def waiting_behind(reading: model.Reading, repo: str) -> tuple[str, ...]:
    """S-094-7: the issues that wait on an item, its blocks, this repo's as #N first"""
    refs = sorted((w.ref for w in reading.item.blocks), key=lambda r: (r.repo.casefold() != repo.casefold(), r.key))
    return tuple(r.shown(repo) for r in refs)


def reading_lines(reading: model.Reading, behind: Sequence[str], placement: model.Placement) -> list[str]:
    """S-141-6: `#N <kind> <walk>: <reason>` with S-094-7's waiters, ending ` via #<root>` when its
    holder came through its chain (S-149-11), and under a pull request whose verdict was read its
    merge gate line and the verdict's lines beneath"""
    waiting = f" [{len(behind)} wait{'s' if len(behind) == 1 else ''} behind it: {', '.join(behind)}]" if behind else ""
    walked = "" if reading.walk is None else f" {reading.walk.value}"
    via = f" via #{placement.root}" if placement.chain else ""
    found = [f"    #{reading.number} {reading.item.kind.value}{walked}: {reading.reason}{waiting}{via}"]
    verdict = reading.verdict
    if verdict is not None:
        head = verdict.get("head")
        sha = head[:7] if isinstance(head, str) else "an unnamed head"
        found.append(f"      merge gate: {verdict['verdict']} at {sha}")
        lines = verdict.get("lines")
        found += [f"        {line.strip()}" for line in (lines if isinstance(lines, list) else [])[1:]]
    return found


def reading_record(reading: model.Reading, placement: model.Placement) -> dict[str, object]:
    """S-141-1: one open item's record; S-149-5: its holder placed through its chain, beside its
    own, the chain, its root, and what clears the root; S-149-7: its last activity, its title, and
    a held reading's clause"""
    item = reading.item
    return {
        "number": item.number,
        "kind": item.kind.value,
        "row": item.row,
        "tier": item.tier,
        "state": item.state,
        "note": item.note if item.kind is model.Kind.ISSUE else None,
        "walk": None if reading.walk is None else reading.walk.value,
        "reason": reading.reason,
        "until": reading.until,
        "session": reading.session,
        "holder": placement.holder.value,
        "own": reading.own.value,
        "chain": list(placement.chain),
        "root": f"#{placement.root}",
        "clears": placement.clears,
        "verdict": None if reading.verdict is None else dict(reading.verdict),
        "verdict_error": reading.verdict_error,
        "waits_on": [str(r) for r in item.facts.waits_on],
        "accept": item.accept,
        "parent": None if item.facts.parent is None else str(item.facts.parent),
        "blocks": [w.record() for w in item.blocks],
        "answer_by": item.answer_by,
        "since": item.facts.since,
        "title": item.facts.title,
        "clause": None if reading.clause is None else str(reading.clause.clause),
    }


# S-149-10: the keys only the listing's record has: a tick runs no pr_gate.py for them
LISTING_ONLY = ("verdict", "verdict_error")


def tick_record_of(reading: model.Reading, placement: model.Placement, read_at: str | None) -> dict[str, object]:
    """S-149-10: one open item's record in a tick's `items`: the listing's record less the keys only
    the listing has, with when the readings it was built from were read"""
    found = reading_record(reading, placement)
    for key in LISTING_ONLY:
        del found[key]
    return found | {"read_at": read_at}


@dataclass(frozen=True, slots=True)
class RowsRead:
    """The walk's rows as item_status's row readers read them (S-141-1: accept, answer_by)"""

    rows: Sequence[Finding]


def listing(
    repo: str,
    decided: Walked,
    listed: Walked,
    trace: Mapping[int, Met],
    changes: Changes,
    reads: ListingReads,
    lands: bool,
    retry: dt.timedelta,
    idle_days: int,
    unreached: Callable[[model.Item], str | None] | None = None,
) -> Listed:
    """S-141-1 to S-141-5: one reading per open issue (tier 6's triage_state.py readings) and
    open pull request (the change check's), ascending: the status the listing's walk gave it as
    it met it (trace; the items the tick's own walk, decided, hands read hand, the rest it would
    hand due), observe for a land row under land observe, else waiting with the holder of
    model.WAITING; each pull request with pr_gate.py's verdict, or the run's error. Its facts that
    decide no holder come from the rows and readings the walks read, with no read of their own.
    S-149-8: a goal plan the walk's tier 7 read names on its PLAN_OPEN row is a reading too, an
    issue on that row. S-149-10: unreached, a tick's, gives an item its walk didn't meet the reason
    it didn't reach it, which reads walk None"""
    from shipmill import item_status, status  # they import modules that import this one
    from shipmill.item_links import local_holds, waiters

    script = triage
    values = role_values(list(reads.flags))
    roles = script.parse_roles(values) if values else None
    mine = set() if roles is None else {name.casefold() for name in (*roles["maintainer"][0], *roles["maintainer"][1])}
    readings = {int(n): dict(r) for n, r in reads.triage.items()}
    issues = {i.number: i for i in status.parse_issues("\n".join(json.dumps(r) for r in readings.values()))}
    held_by = {n: model.Holder(script.held_by(r, roles)) for n, r in readings.items()}
    known = changes.known.get("prs", [])
    prs = {int(p["number"]): p for p in (known if isinstance(known, list) else []) if isinstance(p, dict)}
    handing = handed_subjects(decided)
    order = handed_subjects(listed)
    rows = listed.rows
    named: dict[int, tuple[Finding, str, str]] = {}  # the first row naming each item, its row name and part
    for row in rows:
        for n, (name, part) in row_names(row).items():
            named.setdefault(n, (row, name, part))
    plans = {n for row in rows if row.state == model.PLAN_ROW for n in row_names(row)}  # S-149-8
    kinds = {n: model.Kind.ISSUE for n in (*issues, *plans)} | {n: model.Kind.PULL for n in changes.pulls}
    observed = {} if lands else {n: r for r in rows if r.state in LANDING for n in row_names(r)}
    walk_rows = {r.kind: at for at, r in reversed(list(enumerate(rows)))}  # each row name's first place
    answer_dates = item_status.answer_dates(RowsRead(rows))

    def pull_row(n: int) -> model.PullRow:
        found = named.get(n)
        name = None if found is None or found[1] not in model.WAITING else found[1]
        node = prs.get(n, {})
        labels = {str(label.get("name")) for label in node.get("labels", []) if isinstance(label, dict)}
        assigned = {str(a.get("login")).casefold() for a in node.get("assignees", []) if isinstance(a, dict)}
        refs = [] if found is None else REF_IN.findall(found[2])
        return model.PullRow(
            name,
            draft=node.get("isDraft") is True and name is None,
            maintainers=ROLE_MAINTAINER in labels and bool(assigned & mine),
            elsewhere=any(r.casefold() != repo.casefold() for r in refs),
        )

    def base(n: int) -> model.Item:
        kind = kinds[n]
        issue = issues.get(n)
        reading = readings.get(n, {})
        pull = changes.pulls.get(n)
        seen = trace.get(n)
        land = observed.get(n)
        row_name = None
        tier = None
        if seen is not None:
            row_name, tier = seen.row.kind, seen.tier
        elif land is not None:
            row_name, tier = land.kind, tier_of(land)
        elif n in named:
            row_name = named[n][1]
        if n in plans:  # S-149-8: a plan reads its PLAN_OPEN row, whatever row met or named it first
            row_name = model.PLAN_ROW
        waits = issue_waits_on(repo, issue) if issue is not None else reads.pull_waits.get(n, ())
        since = reading.get("updated") if kind is model.Kind.ISSUE else None if pull is None else iso(pull.updated)
        facts = model.ItemFacts(
            model.ItemRef(repo, n),
            kind,
            title=None if issue is None else issue.title,
            updated_at=since if isinstance(since, str) else None,
            waits_on=tuple(dict.fromkeys(waits)),
            parent=None if issue is None else issue.parent,
        )
        return model.Item(
            facts,
            model.Holder.NOBODY,
            None,
            None if issue is None else item_status.accepts(RowsRead(rows), issue),
            "",
            "",
            None,
            (),
            answer_by=answer_dates.get(n) if kind is model.Kind.ISSUE else None,
            state=None if issue is None else issue.state,
            note=None if issue is None else issue.note,
            row=row_name,
            tier=tier,
        )

    def waiting(n: int, item: model.Item) -> Status:
        if item.kind is model.Kind.ISSUE:
            own = model.waiting_holder(item, held_by=held_by.get(n))
            if item.row == model.PLAN_ROW:  # S-149-8: a goal plan waits on the maintainer's accept
                return Status(model.Walk.WAITING, f"{model.PLAN_ROW}: {model.plan_waits(item.answer_by)}", own)
            note = f": {item.note}" if item.note else ""
            return Status(model.Walk.WAITING, f"{item.state}{note}", own)
        pull = pull_row(n)
        own = model.waiting_holder(item, pull=pull)
        found = named.get(n)
        if found is not None:
            reason = f"{found[1]}: {found[2]}"
        else:
            reason = "a person's draft, in no row" if pull.draft else "in no row"
        return Status(model.Walk.WAITING, reason, own)

    statuses: dict[int, Status] = {}
    items: dict[int, model.Item] = {}
    for n in sorted(kinds):
        item = base(n)
        items[n] = item
        seen = trace.get(n)
        found = None
        if seen is not None and seen.walk is model.Walk.HELD:
            found = held_status(seen.held, waiting(n, item).own, listed.questions, repo)
        elif seen is not None:
            found = met_status(n, seen, handing, order, repo, retry, idle_days)
        elif n in observed:
            found = Status(model.Walk.OBSERVE, "land is observe", model.Holder.MAINTAINER)
        elif unreached is not None and (why := unreached(item)) is not None:  # S-149-10: a tick's
            found = Status(None, why, waiting(n, item).own)
        statuses[n] = found if found is not None else waiting(n, item)
    holds = local_holds(
        repo, [(n, i.state or "", i.note or "", i.facts.title) for n, i in items.items() if i.kind is model.Kind.ISSUE]
    )
    # S-149-5, S-149-6: model.chain, run once, places every reading; a waiter's bucket is the
    # holder its record reads, its placed one (chain reads no reading's blocks)
    placed = model.chain([reading_of(n, items[n], statuses[n], reads) for n in items], repo)
    buckets = {n: p.holder.value for n, p in placed.items()}
    result = []
    places: dict[int, tuple[int, int, int] | None] = {}
    for n, item in items.items():
        blocks = waiters(model.ItemRef(repo, n), holds, buckets.get)
        result.append(reading_of(n, replace(item, blocks=blocks), statuses[n], reads))
        at = order.index(n) if n in order else len(order) + n
        places[n] = None if item.tier is None else (item.tier, walk_rows.get(item.row or "", len(rows)), at)
    return Listed(repo, reads.checkout, tuple(result), places, placed, model.next_of(result, placed, handing))


def reading_of(n: int, item: model.Item, state: Status, reads: ListingReads) -> model.Reading:
    """S-141-1, S-149-1: the listing's reading of one open item: its facts filled with its own
    holder and reason, its walk status, and a pull request's verdict or the run's error"""
    filled = replace(item, holder=state.own, why=state.reason, clears=state.reason)
    verdict = None
    error = None
    if item.kind is model.Kind.PULL:
        read = reads.verdicts.read.get(n)
        verdict = None if read is None else read.record()
        error = None if read is not None else reads.verdicts.error or "pr_gate.py printed no verdict for it"
    return model.Reading(
        filled, state.own, state.walk, state.reason, iso(state.until), state.session, state.clause, verdict, error
    )


# -- a tick's items (spec 149, section 4) ------------------------------------------------------

NO_WALK = "no walk this tick"  # S-149-10: the reason of every record of a tick that didn't walk
PULL_TIER = 3  # S-149-10: the first tier whose read names an open pull request (PRS_OPEN)


@dataclass(frozen=True, slots=True)
class TickItems:
    """S-149-10: a tick's records of the open items, built from its own reads: each reading, its
    placing by model.chain over that set, when the readings it was built from were read, and, for
    a walking tick, what the walk takes and an answer frees (S-149-9)"""

    readings: tuple[model.Reading, ...]
    placed: Mapping[int, model.Placement]
    read_at: Mapping[int, str | None]
    next: model.Next | None

    def record(self) -> dict[str, object]:
        """tick.json's `items`, ascending by number, and a walking tick's `next`"""
        found: dict[str, object] = {
            ITEMS: [tick_record_of(r, self.placed[r.number], self.read_at[r.number]) for r in self.readings]
        }
        if self.next is not None:
            found[NEXT] = self.next.record()
        return found


def natural_tier(item: model.Item) -> int | None:
    """S-149-10: the tier whose read would name an item the walk didn't meet: an issue's state's
    tier (None for a state no tier hands), a pull request's PRS_OPEN tier"""
    if item.kind is model.Kind.PULL:
        return PULL_TIER
    state = triage_states.states().get(item.state or "")
    return None if state is None else state.tier


def unreached_by(found: Walked) -> Callable[[model.Item], str | None]:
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

    def why(item: model.Item) -> str | None:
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
    pull_waits: Mapping[int, tuple[ItemRef, ...]],
    lands: bool,
    retry: dt.timedelta,
    idle_days: int,
    now: dt.datetime,
) -> TickItems:
    """S-149-10: a walking tick's items: the listing's readings built from the tick's own walk and
    reads alone (the open issues of snapshot.json, the open pull requests of its list read, and
    the plans of its tier 7 read when it reached tier 7), chained with model.chain over that set,
    each item it didn't reach read walk None with why; no pr_gate.py run and no read of its own.
    read_at is the tick's time for a pull request, the sweep's that printed a plan's rows, and
    snapshot.json's read time for an issue"""
    triage = {} if snapshot is None else snapshot.triage
    flags = () if snapshot is None else snapshot.flags
    reads = ListingReads("", triage, flags, pull_waits, Verdicts({}))
    walked = listing(repo, found, found, trace, changes, reads, lands, retry, idle_days, unreached_by(found))
    at, swept_at = iso(now), iso(found.swept.at)
    issue_at = None if snapshot is None else snapshot.at
    read_at = {
        r.number: at if r.item.kind is model.Kind.PULL else swept_at if r.item.row == model.PLAN_ROW else issue_at
        for r in walked.readings
    }
    readings = tuple(replace(r, verdict=None, verdict_error=None) for r in walked.readings)
    return TickItems(readings, walked.placed, read_at, walked.next)


def still_items(repo: str, snapshot: Snapshot | None) -> TickItems | None:
    """S-149-10: the items of a tick that didn't walk: the issues of snapshot.json alone, each walk
    None and reason `no walk this tick`, own its state's held_by, chained with model.chain over
    that set; None when snapshot.json keeps no readings"""
    from shipmill import status  # it imports modules that import this one

    if snapshot is None:
        return None
    values = role_values(list(snapshot.flags))
    roles = triage.parse_roles(values) if values else None
    issues = status.parse_issues("\n".join(json.dumps(dict(r)) for r in snapshot.triage.values()))
    readings = []
    for issue in sorted(issues, key=lambda i: i.number):
        held = model.Holder(item_rules.held_by(dict(snapshot.triage[issue.number]), roles))
        updated = snapshot.triage[issue.number].get("updated")
        facts = model.ItemFacts(
            model.ItemRef(repo, issue.number),
            model.Kind.ISSUE,
            title=issue.title,
            updated_at=updated if isinstance(updated, str) else None,
            waits_on=issue_waits_on(repo, issue),
            parent=issue.parent,
        )
        item = model.Item(facts, held, None, None, NO_WALK, NO_WALK, None, (), state=issue.state, note=issue.note)
        readings.append(model.Reading(item, model.waiting_holder(item, held_by=held), None, NO_WALK))
    placed = model.chain(readings, repo)
    return TickItems(tuple(readings), placed, {r.number: snapshot.at for r in readings}, None)
