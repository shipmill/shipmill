"""The gate's walk of the work tiers (spec 046, D-58): it reads them in order and stops at the first item no
session was handed within retry_hours, by the hands of `handed.json`, the live sessions, the claims of others
and the start predicate. It reads the state through the port `Source` alone and writes nothing. Lifted from
`walk.py` (spec 173, slice 14)"""

import datetime as dt
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from functools import partial

from shipmill.domain.gate import watch_tiers
from shipmill.domain.gate.change_check import Changes, Marker, Source
from shipmill.domain.gate.claim import Claim
from shipmill.domain.gate.gate_records import End, Hand, Handed, WaitedItem
from shipmill.domain.gate.gate_session import GateSession
from shipmill.domain.gate.hands import (
    checking,
    freed_issue,
    idle,
    past_issues,
    past_subjects,
    released,
    taken_by,
    unmet,
    woken,
)
from shipmill.domain.gate.item_identity import (
    candidate,
    cut,
    hand_subject,
    item_key,
    landing_number,
    subject_key,
    subjects,
    whole_number,
)
from shipmill.domain.gate.row_lists import in_progress, waiting_items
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
from shipmill.domain.gate.taken_again import Seen
from shipmill.domain.gate.walk_order import (
    BUILD,
    KINDS,
    LANDING,
    LISTED_TIERS,
    PLAN_ROWS,
    PLAN_TIER,
    READ,
    order,
    tier_of,
)
from shipmill.domain.gate.walk_records import WAITING_TIER, Questions
from shipmill.domain.gate.walked import (
    Live,
    Met,
    Pick,
    Picked,
    Sweep,
    Walked,
    due_items,
    listed_hands,
    printed_hands,
    prints_due,
)
from shipmill.domain.gate.watch_row import HELD_ISSUES, ISSUES, PRS_OPEN, WatchRow
from shipmill.domain.items.clause import Clause
from shipmill.domain.items.walk import Walk
from shipmill.domain.reference import ItemRef
from shipmill.reconcile.walk_state import FirstTaken, TakenBy, WalkState


@dataclass(frozen=True, slots=True)
class WalkInput:
    """What a walk goes by: the port it reads the state through, what the tick read before it, and the
    settings. A field left out reads as the tick having none of it: no list read, limit, claim or live session"""

    source: Source
    changes: Changes
    swept: Sweep  # the last sweep's rows, a row of a kind no longer swept (UNANNOUNCED, before D-69) never an item
    handed: Handed
    now: dt.datetime
    retry: dt.timedelta
    lands: bool  # [autonomy] land isn't observe: a land-stage row (walk_order.LANDING) is an item
    dead: GateSession | None = None  # a capped dead session: its hands stay, and are never idle (spec 061)
    idle_days: int = 0  # [agents] idle_days: an idle hand this old is handed once more (S-092-5), 0 never
    waited: Mapping[ItemRef, WaitedItem] = field(default_factory=dict)  # the change check's read of what hands wait on
    # spec 102: the live claims of holders other than the gate's own sessions, by number, read once, when a
    # subject would be handed and not before (S-102-10)
    claimed: Callable[[], Mapping[int, Claim]] | None = None
    questions: int | None = None  # [agents] questions (spec 120), None: no limit
    pick: Pick | None = None  # the list read tiers 4 and 6 are chosen by (spec 123), None: both are read
    room: int = 1  # the sessions the gate may still start (S-116-8)
    one_each: bool = False  # [agents] max_sessions above 1: each subject its own item (S-116-9)
    live: Live = field(default_factory=Live)  # the gate's live sessions, whose work is taken (S-116-7)
    # spec 137: each open pull request's latest close of the items it depends on, when every one closed
    cleared: Mapping[int, dt.datetime] = field(default_factory=dict)
    wip: int | None = None  # [agents] wip (S-130-9), None: no limit

    def __post_init__(self) -> None:
        if self.room < 1:
            raise ValueError(f"room must be at least 1, got {self.room}")


@dataclass(frozen=True, slots=True)
class Rows:
    """A source of rows read whole, as a test hands them: every tick is a change, a tier is its
    rows (with NEEDS_DECISION in the waiting tier), and the sweep the timed sections' rows; it
    knows no subject's updatedAt, so none reads idle, and no marker"""

    rows: tuple[WatchRow, ...]

    def changes(self, since: dt.datetime | None) -> Changes:
        return Changes("rows", forced=True)

    def issues(self, numbers: Sequence[int]) -> Mapping[int, dt.datetime]:
        return {}

    def waited(self, numbers: Sequence[int]) -> Mapping[int, Marker]:
        return {}

    def waited_items(self, items: Sequence[ItemRef]) -> Mapping[ItemRef, WaitedItem]:
        return {}

    def tier(self, number: int, changes: Changes) -> list[WatchRow]:
        found = [r for r in self.rows if r.state not in watch_tiers.SWEPT and tier_of(r) == number]
        waiting = [r for r in self.rows if r.state == "NEEDS_DECISION"] if number == WAITING_TIER else []
        return found + waiting

    def sweep(self, changes: Changes) -> list[WatchRow]:
        return [r for r in self.rows if r.state in watch_tiers.SWEPT]


@dataclass(frozen=True, slots=True)
class TierRows:
    """One tier's rows, as read_tier reads them (issue 3824). own: the tier's own read, none for a tier the sweep
    alone gives; found: own and the sweep's rows of the tier (tier 7 with the plans waiting on the maintainer,
    S-149-8); mine: the rows whose items the tier takes"""

    own: tuple[WatchRow, ...]
    found: tuple[WatchRow, ...]
    mine: tuple[WatchRow, ...]


def read_tier(number: int, source: Source, changes: Changes, swept: Sweep) -> TierRows:
    """Tier number's rows: its own read from the source when it is a tier a walk reads from GitHub (READ), with the
    sweep's rows of the tier; a sweep row of a kind no longer swept is never one. A tier's read may name an earlier
    tier's kind (tier 6's DECIDED, relayed with the label off, which tier 4 never reads): it is taken here; the
    sweep's rows only in their own tier"""
    own = tuple(source.tier(number, changes)) if number in READ else ()
    found = own + tuple(r for r in swept.rows if r.state in watch_tiers.SWEPT and tier_of(r) == number)
    if number == PLAN_TIER:  # S-149-8: the plans waiting on the maintainer, in no tier's kinds: no item
        found += tuple(r for r in swept.rows if r.state in PLAN_ROWS)
    mine = tuple(f for f in found if tier_of(f) == number or (f in own and tier_of(f) < number))
    return TierRows(own, found, mine)


def unrecorded(n: int, row: WatchRow, tier: int, held: tuple[Held, ...]) -> None:
    """A walk without a trace records no held subject"""


@dataclass(frozen=True, slots=True)
class Predicate:
    """Spec 130, issue 3824: whether a build row may start, as the walk asks start.holds: the questions limit
    (spec 120), the stack bases (S-130-6), the claim clause (S-130-8) and the room under wip (S-130-9), read from
    what the walk has read so far (state). pulls: the open pull requests as the clauses read them; handed: the hands
    the walk began with, a held subject's idle hand among them; met: how a held subject is recorded in the walk's
    trace (S-141-2), by its number, row and tier and what holds it. It changes state alone: the candidates it held,
    the issues the questions limit held back, and the held subjects' hands kept or dropped"""

    state: WalkState
    pulls: tuple[OpenPull, ...] = ()
    handed: Handed = field(default_factory=Handed)
    met: Callable[[int, WatchRow, int, tuple[Held, ...]], None] = unrecorded

    def facts(self, item: WatchRow, claim: Claim | None = None, more: int = 0) -> Facts:
        """Spec 130: what the predicate reads beside a candidate's record: the list read's waits,
        the questions limit once reached, a claim the walk read, the stack bases' pull requests,
        the items labelled needs-decision, and the wip room with more build subjects held"""
        state = self.state
        listing_read = state.listing
        listed = {} if listing_read is None else {n: i.blockers for n, i in listing_read.items.items()}
        # without a list read, the waiting tier's NEEDS_DECISION rows read so far name the items asked
        listed_asked = (
            frozenset(waiting_items(state.rows))
            if listing_read is None
            else {n for n, i in listing_read.items.items() if i.asked}
        )
        # asked is set once the limit is reached, so the limit reads reached exactly then
        return gather(
            item.subject,
            self.pulls,
            listed_asked,
            blockers=listed,
            claim=claim,
            questions=state.questions,
            waiting=state.asked or (),
            wip=state.wip_room(more),
        )

    def stacks(self, row: WatchRow) -> list[WatchRow]:
        """S-130-6: each of tier 6's BLOCKED candidates whose only open blockers are stack bases,
        as the build row `ISSUES UNBLOCKED #N stack on #P`"""
        found = []
        for n, record in row.start:
            asked_of = Candidate(n, record)
            base = stack_bases(asked_of, self.facts(row))
            if not base or blocker(asked_of, self.facts(row)):
                continue
            notes = "".join(f" stack on #{pr}" for pr in dict.fromkeys(h.pr for h in base))
            fix = f"/shipmill:github-issue-triage {row.subject}"  # watch_state.py's ISSUES row's fix
            found.append(WatchRow(ISSUES, row.subject, f"UNBLOCKED #{n}{notes}", True, (), fix, start=((n, record),)))
        return found

    def hold(self, item: WatchRow, n: int, found: tuple[Held, ...]) -> None:
        """A held build subject (S-130-12): named with its clauses; its idle hand keeps its mark,
        save one due after idle_days, whose hand drops (as S-120-2 says)"""
        state = self.state
        state.held[n] = found
        self.met(n, item, tier_of(item), found)
        if Clause.QUESTIONS in clauses(found):
            state.back.add(n)
        key = subject_key(item, n)
        had = self.handed.hands.get(key)
        # an idle hand due after idle_days would be handed (S-092-5): held, its hand drops, as
        # a claimed subject's does, or its being due would make every tick walk; any other
        # subject stays met, so an idle hand of one keeps its mark
        if had is not None and had.due(state.now, state.idle_days, state.waited):
            state.freed.add(key)
        else:
            state.met.add(key)

    def starts(self, item: WatchRow) -> WatchRow | None:
        """Spec 130: a build row less the subjects the start predicate holds, None when it holds
        every one; each held subject's idle hand keeps its mark, save one due after idle_days,
        whose hand drops (S-130-12, as S-120-2 says)"""
        numbers = subjects(item)
        if not numbers:  # a build row naming no issue: none can be asked, so none starts
            return None
        free = []
        for n in numbers:
            found = holds(candidate(item, n), self.facts(item), self.state.now)
            if not found:
                free.append(n)
                continue
            self.hold(item, n, found)
        if len(free) == len(numbers):
            return item
        return cut(item, free) if free else None

    def blocked(self, row: WatchRow, tier: int) -> None:
        """Tier 6's BLOCKED candidates, no item: each named with what holds it"""
        for n, record in row.start:
            if by_record := holds(Candidate(n, record), self.facts(row), self.state.now):
                self.state.held.setdefault(n, by_record)
                self.met(n, row, tier, by_record)

    def rows(self, tier: TierRows, number: int) -> list[WatchRow]:
        """A tier's rows whose items the walk may hand: a build row only for the subjects the start predicate
        holds nothing for (S-130-12), the questions limit's S-120-2 among its clauses, and each stack of tier 6's
        BLOCKED candidates a build row (S-130-6); the BLOCKED candidates are named with what holds them"""
        mine = [*tier.mine, *(s for f in tier.own if f.state == HELD_ISSUES for s in self.stacks(f))]
        kept = [k for f in mine if (k := self.starts(f) if f.kind in BUILD else f) is not None]
        for f in tier.own:
            if f.state == HELD_ISSUES:
                self.blocked(f, number)
        return kept

    def claim_of(self, item: WatchRow, n: int) -> Claim | None:
        """Another holder's claim on a subject; a build subject's only when the start predicate's
        claim clause holds it (S-130-8), read where a subject would be handed, and then held"""
        state = self.state
        claimed_by = state.claim_on(n)
        if item.kind in BUILD and claimed_by is not None:
            by_claim = holds(candidate(item, n), self.facts(item, claimed_by), state.now)
            claimed_by = claimed_by if Clause.CLAIM in clauses(by_claim) else None
            if claimed_by is not None:
                state.held[n] = by_claim
        return claimed_by

    def under_wip(self, item: WatchRow, left: list[int]) -> list[int]:
        """S-130-9: a build row's free subjects that fit the room left under wip; the rest are held by its clause"""
        if item.kind not in BUILD or (space := self.state.wip_room()) is None:
            return left
        kept = left[: space.left]
        for n in left[space.left :]:
            self.hold(item, n, holds(candidate(item, n), self.facts(item, more=len(kept)), self.state.now))
        return kept

    def wip_held(self) -> Room | None:
        """S-130-13: the wip room when its clause held every candidate the walk met and the walk
        holds no build row to hand"""
        state = self.state
        found = state.wip_room() if state.wip is not None and state.flying is not None else None
        if found is None or not state.held or state.holds_build():
            return None
        return found if all(Clause.WIP in clauses(h) for h in state.held.values()) else None


def finish(
    picks: Sequence[Picked],
    taken: FirstTaken | None,
    *,
    tiers: tuple[int, ...],
    rows: tuple[WatchRow, ...],
    swept: Sweep,
    handed: Handed,
    claims_until: dt.datetime | None,
    questions: Questions | None,
    kept: frozenset[str],
    listed: frozenset[int] | None,
    checks: Mapping[str, str],
    held: tuple[tuple[int, tuple[Held, ...]], ...],
    wip: Room | None,
) -> Walked:
    """What a walk found, built by field names in one place (issue 3824). A walk that stopped at
    the items it holds (picks, in walk order) hands the first and names the rest in more (spec 116);
    one that held none read every tier and names the first item it found taken, if any, with the
    new head whose checks that item's subject waits on (S-137-11). The rest of the fields are as
    the walk left them, handed with the hands the caller kept"""
    if picks:
        first, *rest = picks
        return Walked(
            item=first.item,
            tier=first.tier,
            taken=None,
            hand=None,
            tiers=tiers,
            rows=rows,
            swept=swept,
            cut=first.cut,
            handed=handed,
            idle=first.idle,
            claims_until=claims_until,
            questions=questions,
            kept=kept,
            listed=listed,
            more=tuple(rest),
            held=held,
            wip=wip,
        )
    item, hand, subject, claim = (None, None, None, None) if taken is None else taken
    return Walked(
        item=None,
        tier=None,
        taken=item,
        hand=hand,
        tiers=tiers,
        rows=rows,
        swept=swept,
        subject=subject,
        cut=(),
        handed=handed,
        idle=(),
        claim=claim,
        claims_until=claims_until,
        questions=questions,
        kept=kept,
        listed=listed,
        checks=None if subject is None else checks.get(subject),
        held=held,
        wip=wip,
    )


def walk(given: WalkInput, trace: dict[int, Met] | None = None) -> Walked:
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
    source, changes, swept, handed = given.source, given.changes, given.swept, given.handed
    now, retry, room, alive = given.now, given.retry, given.room, given.live
    questions, wip, pick = given.questions, given.wip, given.pick
    live_hands = {k: h for k, h in handed.hands.items() if h.session in alive.at}
    live_subjects: dict[int, Hand] = {}
    for key, live_hand in live_hands.items():
        if (named := hand_subject(key)) is not None:
            live_subjects.setdefault(named[1], live_hand)
    for n, session in alive.numbers.items():
        live_subjects.setdefault(n, alive.hand(session))
    state = WalkState(
        now,
        retry,
        given.idle_days,
        questions,
        wip,
        live=live_subjects,
        claimed=given.claimed,
        waited=dict(given.waited),
    )

    def live_item(item: WatchRow) -> Hand | None:
        key = item_key(item)
        if key in live_hands:
            return live_hands[key]
        session = alive.items.get(key)
        return None if session is None else alive.hand(session)

    def meet(
        n: int,
        status: Walk,
        row: WatchRow,
        tier: int,
        *,
        hand: Hand | None = None,
        claim: Claim | None = None,
        held: tuple[Held, ...] = (),
    ) -> None:
        """S-141-2: a listing's record of the subject, the first time the walk met it; a row that
        would hand it replaces what an earlier row read, since the tick hands it there"""
        if trace is not None and (n not in trace or (status is Walk.HAND and trace[n].walk is not status)):
            trace[n] = Met(status, row, tier, hand, claim, held)

    def taken_as(had: Hand) -> Walk:
        """S-141-2: a hand that holds its subject: running while a live session holds it, backoff
        past an end other than ok, else handed (it ended ok, or its session is gone with no end)"""
        if had.session in alive.at:
            return Walk.RUNNING
        return Walk.HANDED if had.ended in (None, End.OK) else Walk.BACKOFF

    skip = False  # spec 123: the list read shows no item due, so tiers 4 and 6 aren't read
    skipped: frozenset[str] = frozenset()
    opened: frozenset[int] | None = None  # the numbers the list read open, once read
    ended_waits = dict(given.cleared)  # spec 137: each pull request's latest close of what it waited on

    def met_held(n: int, row: WatchRow, tier: int, held: tuple[Held, ...]) -> None:
        meet(n, Walk.HELD, row, tier, held=held)

    # spec 130: whether a build row may start; the open pull requests as the clauses read them: a stack base's,
    # and the items asked
    starts = Predicate(
        state, tuple(OpenPull(n, p.branch, p.fork, p.asked) for n, p in changes.pulls.items()), handed, met_held
    )

    def seen_of(
        item: WatchRow, n: int, issues: Mapping[int, dt.datetime], marker: Marker | None
    ) -> Callable[[Hand], Seen]:
        """What the walk knows of a subject handed before: idle past retry (unless the dead session's,
        or woken by its marker), and whether its hand ended by what it waited on (#4028)"""

        def seen(had: Hand) -> Seen:
            # spec 137: a pull request's hand ends when what it waited on closed, or a push finished its checks;
            # spec 168: an issue's when what it depends on closed after the hand, as the list read gives it
            ends = (
                released(had, n, changes.pulls, ended_waits)
                if item.state == PRS_OPEN
                else item.state == ISSUES and state.listing is not None and freed_issue(had, state.listing.items.get(n))
            )
            still = had.session != given.dead and idle(had, n, changes.pulls, issues) and not woken(had, marker)
            return Seen(
                None if had.within(now, retry) else still,
                ends,
                None if marker is None else marker.item,
                read=state.waited,
            )

        return seen

    def stop_here() -> Walked:
        """The walk stopped at the items it holds: the first is the item it hands (spec 116)"""
        return finish(
            state.picks,
            None,
            tiers=tuple(state.read),
            rows=tuple(state.rows),
            swept=swept,
            handed=state.ending(handed.marked(state.marked).unmarked(unmet(handed, state.met, changes))),
            claims_until=state.lapse(),
            questions=state.limit(),
            kept=skipped,
            listed=opened,
            checks={},
            held=tuple(state.held.items()),
            wip=starts.wip_held(),
        )

    for number in KINDS:
        if pick is not None and number == WAITING_TIER:
            listing = pick.read()
            state.listing = listing
            opened = frozenset(listing.items)
            skip = (
                not pick.whole
                and not due_items(listing, pick, handed, now, retry, given.idle_days, state.waited)
                and not prints_due(handed, now, retry)
            )
            if skip:
                skipped = frozenset(listed_hands(listing, handed))
                state.met.update(skipped)
                skipped |= printed_hands(handed)  # S-123-5
                if (
                    questions is not None
                    and len(waiting := sorted(n for n, i in listing.items.items() if i.asked)) >= questions
                ):
                    state.asked = tuple(waiting)  # S-123-5: no build row is read, so none is held back
        if skip and number in LISTED_TIERS:
            continue
        tier = read_tier(number, source, changes, swept)
        if number in READ and state.flying is None:
            state.flying = in_progress(tier.own)
        state.read.append(number)
        state.rows += tier.found
        if questions is not None and number == WAITING_TIER and len(waiting := waiting_items(state.rows)) >= questions:
            state.asked = tuple(waiting)
        mine = starts.rows(tier, number)
        items = order(f for f in mine if (f.agent and f.state not in LANDING) or (given.lands and f.state in LANDING))
        issues = source.issues(past) if (past := past_issues(items, changes, handed, now, retry)) else {}
        woke = source.waited(late) if (late := past_subjects(items, handed, now, retry)) else {}
        state.waited |= {m.item: m.read for m in woke.values() if m.read is not None}
        for item in items:
            hand = taken_by(handed, item, now, retry) or live_item(item)
            numbers = subjects(item)
            if hand is not None:
                state.found_taken(item, hand, None, None)
                for n in numbers if numbers is not None else whole_number(item):
                    meet(n, taken_as(hand), item, number, hand=hand)
                continue
            if numbers is None:
                if state.holds_row(item):  # spec 116: a row two tiers print, held once
                    continue
                landing = landing_number(item)
                if landing is not None:  # #3383: held as a PRS_OPEN row's subject is, though it has no hand of its own
                    got = state.take(landing, None)
                    if got.by is TakenBy.PICKED:
                        continue
                    if got.by is TakenBy.RUNNING:  # S-116-7
                        state.found_taken(item, got.hand, None, None)
                        meet(landing, Walk.RUNNING, item, number, hand=got.hand)
                        continue
                    if got.by is TakenBy.CLAIMED and got.claim is not None:  # S-102-4
                        key = subject_key(item, landing)
                        state.claim_holds(key, got.claim)
                        state.found_taken(item, None, key, got.claim)
                        meet(landing, Walk.CLAIMED, item, number, claim=got.claim)
                        continue
                state.pick(Picked(item, number), () if landing is None else (landing,))
                for n in whole_number(item):  # S-141-2: a whole item named by its subject, as #N
                    meet(n, Walk.HAND, item, number)
                if state.full(room):
                    return stop_here()
                continue
            left: list[int] = []
            due: list[tuple[int, int]] = []
            first: tuple[str, Hand | None, Claim | None] | None = None
            for n in numbers:
                key = subject_key(item, n)
                state.met.add(key)
                # #4028: the one rule, which `status` and `factory` print; the markers read only past retry
                got = state.take(
                    n,
                    handed.hands.get(key),
                    seen_of(item, n, issues, woke.get(n)),
                    partial(starts.claim_of, item),
                )
                if got.by is TakenBy.PICKED:  # spec 116: an earlier item of this walk holds it
                    continue
                if got.by is TakenBy.RUNNING and got.hand is not None:  # S-116-7: a live session holds it
                    first = first or (key, got.hand, None)
                    meet(n, Walk.RUNNING, item, number, hand=got.hand)
                    continue
                if got.by is TakenBy.HANDED and got.hand is not None:
                    first = first or (key, got.hand, None)
                    meet(n, taken_as(got.hand), item, number, hand=got.hand)
                    if item.state == PRS_OPEN and (sha := checking(got.hand, changes.pulls.get(n))) is not None:
                        state.checks[key] = sha
                    continue
                if got.by is TakenBy.IDLE and got.hand is not None:
                    state.park(key, got.hand)
                    first = first or (key, got.hand, None)
                    meet(n, Walk.IDLE, item, number, hand=got.hand)
                    continue
                if got.by is TakenBy.CLAIMED and got.claim is not None:  # S-102-4: another holder works it
                    state.claim_holds(key, got.claim)
                    first = first or (key, None, got.claim)
                    # S-141-2: claimed until the claim lapses, a build subject's claim clause too (S-130-8)
                    meet(n, Walk.CLAIMED, item, number, claim=got.claim)
                    continue
                # free, or changed since its hand: handed again, its hand replaced
                left.append(n)
                if got.days is not None:
                    due.append((n, got.days))
            left = starts.under_wip(item, left)  # S-130-9: the build subjects past the room left are held
            # S-116-9: one subject per session with max_sessions above 1, each next one its own item
            for chosen in [[n] for n in left] if given.one_each else [left] if left else []:
                whole = len(chosen) == len(numbers)
                shown = tuple((n, d) for n, d in due if n in chosen)
                handing = item if whole else cut(item, chosen)
                state.pick(Picked(handing, number, () if whole else tuple(chosen), shown), tuple(chosen))
                for n in chosen:
                    meet(n, Walk.HAND, item, number)
                if state.full(room):
                    return stop_here()
            if first is not None and not left:
                state.found_taken(item, first[1], first[0], first[2])
    if state.picks:  # spec 116: the tiers ended before the walk held room items
        return stop_here()
    # a walk that read every tier met every item: an idle hand it didn't meet is no item's now
    marks = handed.marked(state.marked)
    return finish(
        (),
        state.first,
        tiers=tuple(state.read),
        rows=tuple(state.rows),
        swept=swept,
        handed=state.ending(Handed({k: h for k, h in marks.hands.items() if not h.idle or k in state.met})),
        claims_until=state.lapse(),
        questions=state.limit(),
        kept=skipped,
        listed=opened,
        checks=state.checks,
        held=tuple(state.held.items()),
        wip=starts.wip_held(),
    )
