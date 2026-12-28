"""A tick's change check, its sweep and its walk (spec 173, slice 16): whether anything changed since the last
walk, the two writes due before a sweep reads (D-171), the sweep at its phase point (spec 112), and the walk
with what each file keeps of it. A tick with no change and no sweep due reads nothing more (S-046-1)"""

import datetime as dt
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field, replace
from functools import cache
from typing import Protocol

from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.change_check import Changes, Marker, Source, base_read, base_reading
from shipmill.domain.gate.claim import Claim
from shipmill.domain.gate.decision import WalkDecision, WalkSaid, walk_decided
from shipmill.domain.gate.depends import ListedPull, by_number, cleared_pulls, held_items, pull_waits
from shipmill.domain.gate.gate_records import Action, End, Hand, Handed, WaitedItem, WalkRun
from shipmill.domain.gate.gate_session import GateSession
from shipmill.domain.gate.hands import pushed, still_found, unasked
from shipmill.domain.gate.launch import Launch
from shipmill.domain.gate.limit_refusal import limit_refusal
from shipmill.domain.gate.listing import LISTING_ROOM
from shipmill.domain.gate.session_launch import Session
from shipmill.domain.gate.session_state import Dead
from shipmill.domain.gate.sweep_writes import Notice, Proposals
from shipmill.domain.gate.walk_order import LISTED_TIERS
from shipmill.domain.gate.walk_records import (
    CURSOR_OVERLAP,
    Cursor,
    ListedMark,
    Questions,
    SweepFailed,
    Swept,
    sweep_due,
)
from shipmill.domain.gate.walked import Live, Met, Pick, Walked
from shipmill.domain.gate.watch_row import PRS_OPEN, WatchRow
from shipmill.domain.items.listing import Listing
from shipmill.domain.reference import ItemRef
from shipmill.ops.limit_report import first_line
from shipmill.reconcile.walk import WalkInput, walk


class WalkRecords(Protocol):
    """The state files a walk goes by, each read when it is asked, so a malformed one fails only the tick
    that needs it"""

    def cursor(self) -> Cursor | None: ...

    def handed(self) -> Handed | None:
        """None without the file"""
        ...

    def swept(self) -> Swept | None: ...

    def sweep_failed(self) -> SweepFailed | None: ...

    def listed(self) -> ListedMark | None: ...

    def questions(self) -> Questions | None: ...

    def linked(self) -> frozenset[int]:
        """The numbers the open issues' kept tier 6 readings link (S-092-19)"""
        ...

    def died(self, hand: Hand) -> dt.datetime:
        """When a hand's session wrote its log last"""
        ...


class Proposal[T](Protocol):
    """What one of a tick's two writes did: what sweep.json keeps, and its part of the line"""

    @property
    def stored(self) -> T | None: ...
    @property
    def line(self) -> str | None: ...


class DueWrites(Protocol):
    """D-171: the upgrade proposal and the permission notice, each None when its own trigger didn't fire"""

    def upgrades(self, sweeping: bool) -> Proposal[Proposals] | None: ...

    def permissions(self, sweeping: bool) -> Proposal[Notice] | None: ...


class SweepError(ShipmillError):
    """A sweep's failed read (S-112-13), which fails the tick, with the sweep-failed.json it leaves"""

    def __init__(self, exc: ShipmillError, failed: SweepFailed) -> None:
        super().__init__(str(exc), exc.fix)
        self.failed = failed


@dataclass(frozen=True, slots=True)
class Limits:
    """The settings a walk goes by"""

    retry: dt.timedelta
    sweep_hours: int
    lands: bool  # [autonomy] land isn't observe
    idle_days: int = 0
    questions: int | None = None
    wip: int | None = None
    one_each: bool = False  # [agents] max_sessions above 1 (S-116-9)


@dataclass(frozen=True, slots=True)
class Before:
    """What the tick settled before its change check. dead: the last session, when it ended dead, held: at its
    streak, so its hands stay (S-046-15). ends: how a hand's session ended; None at an interactive gate, whose
    sessions leave no log"""

    last: Launch | None = None
    dead: Dead | None = None
    capped: bool = False
    ends: Callable[[str], End | None] | None = None
    live: Live = field(default_factory=Live)
    room: int = 1
    sessions: tuple[Session, ...] = ()


@dataclass(frozen=True, slots=True)
class Asked:
    """The flags a person gave: --walk, --sweep, and a dry run's --walk, which lists every item"""

    walk: bool = False
    sweep: bool = False
    listing: bool = False


@dataclass(frozen=True, slots=True)
class WalkMet:
    """S-141-1: a walk beside the tick's own, decided, and what it met of each subject"""

    decided: Walked
    listed: Walked
    trace: Mapping[int, Met]
    changes: Changes
    pull_waits: Mapping[int, tuple[ItemRef, ...]]


@dataclass(frozen=True, slots=True)
class WalkedTick:
    """A change check and its walk: the decision, and what each state file becomes if the tick stands.
    cursor None: it didn't walk. swept None: sweep.json stays. unlisted: listed.json goes (spec 123)"""

    decision: WalkDecision
    changes: Changes
    handed: Handed
    cursor: Cursor | None = None
    swept: Swept | None = None
    rows: tuple[WatchRow, ...] = ()
    hand: Hand | None = None
    sweep_rows: tuple[WatchRow, ...] = ()
    listed: ListedMark | None = None
    unlisted: bool = False
    own: WalkMet | None = None
    listing: WalkMet | None = None
    pulls: tuple[ListedPull, ...] = ()

    def waits_outside(self, repo: str) -> bool:
        """#2483: a wait on another repo's item, whose close moves no pre-check read (D-135)"""
        items = (*held_items(self.pulls, self.changes.pulls, repo), *self.handed.waiting())
        return any(w.repo.lower() != repo.lower() for w in items)


class KeptTiers:
    """S-141-1: a source whose tiers are each read once, for a tick that walks twice"""

    def __init__(self, source: Source) -> None:
        self._source = source
        self._tiers: dict[int, list[WatchRow]] = {}

    def changes(self, since: dt.datetime | None) -> Changes:
        return self._source.changes(since)

    def tier(self, number: int, changes: Changes) -> list[WatchRow]:
        if number not in self._tiers:
            self._tiers[number] = self._source.tier(number, changes)
        return list(self._tiers[number])

    def sweep(self, changes: Changes) -> list[WatchRow]:
        return self._source.sweep(changes)

    def issues(self, numbers: Sequence[int]) -> Mapping[int, dt.datetime]:
        return self._source.issues(numbers)

    def waited(self, numbers: Sequence[int]) -> Mapping[int, Marker]:
        return self._source.waited(numbers)

    def waited_items(self, items: Sequence[ItemRef]) -> Mapping[ItemRef, WaitedItem]:
        return self._source.waited_items(items)


@dataclass(frozen=True, slots=True)
class Hands:
    """handed.json as the tick reads it once each ended session's end is on its hands. fresh: the hands whose
    end this tick records. ended: one of them dropped, or never reached GitHub (S-095-9). unseen: an
    interactive session died and its hand is still there, a change until a walk drops it"""

    handed: Handed
    fresh: frozenset[str] = frozenset()
    ended: bool = False
    unseen: bool = False


def hands_now(records: WalkRecords, before: Before, now: dt.datetime, retry: dt.timedelta) -> Hands:
    kept, last, dead = records.handed(), before.last, before.dead
    handed = Handed() if kept is None else kept
    unseen = (
        before.ends is None
        and dead is not None
        and not before.capped
        and any(h.session == dead.session for h in handed.hands.values())
    )
    if kept is None and last is not None and now - last.at < retry:  # one before handed.json: gate.json's launch
        handed = Handed({**handed.hands, last.fingerprint: Hand(GateSession(last.session), last.at)})
    if before.ends is None:
        gone = dead is not None and not before.capped
        return Hands(handed.without(dead.session) if dead is not None and gone else handed, unseen=unseen)
    if dead is not None:  # the run gate.json held before this end, which the hands carry on (S-089-11)
        handed = handed.carrying(dead.session, dead.deaths.count - 1)
    ends = before.ends
    recorded = handed.ending(lambda session: None if session in before.live.at else ends(session))
    # an error or ok end acts on this tick alone; a limit or auth hand drops whenever it was saved (#1602)
    fresh = frozenset(k for k, h in handed.hands.items() if h.ended is None)
    settled = recorded.settled([k for k in handed.hands if k in fresh], records.died, retry)
    unreached = any(recorded.hands[k].ended is End.NO_GITHUB for k in fresh)
    return Hands(settled, fresh, len(settled.hands) < len(recorded.hands) or unreached)


@dataclass(frozen=True, slots=True)
class Read:
    """The change check and what the hands and pull requests wait on, in one read (S-092-17). asked, stirred,
    moved: a question an ended session left (#1447), an item an idle hand waits on that was updated, one an
    open pull request depends on that was"""

    changes: Changes
    handed: Handed
    waited: Mapping[ItemRef, WaitedItem]
    asked: bool
    stirred: bool
    moved: bool
    pulls: tuple[ListedPull, ...]


def read_changes(reads: Reads, cursor: Cursor | None, hands: Hands, before: Before, repo: str) -> Read:
    since = None if cursor is None else cursor.at
    changes = base_read(reads.source.changes(since), None if cursor is None else cursor.base_red)
    handed = hands.handed
    if before.last is not None and before.dead is None:
        handed = unasked(handed, GateSession(before.last.session), changes.pulls)
    asked = len(handed.hands) < len(hands.handed.hands)
    pulls = reads.pulls(changes)
    holds = held_items(pulls, changes.pulls, repo)
    items = sorted({*handed.waiting(), *holds}, key=by_number)
    waited = reads.source.waited_items(items) if items else {}
    moved = since is not None and any(h in waited and waited[h].updated > since for h in holds)
    stirred = handed.stirred(waited)
    return Read(changes, handed.unmarked(stirred), waited, asked, bool(stirred), moved, pulls)


def changed(
    read: Read, hands: Hands, cursor: Cursor | None, freed: bool, before: Before, limits: Limits, now: dt.datetime
) -> bool:
    """S-046-2: whether the tick walks, the first reason that holds being enough"""
    changes, handed = read.changes, read.handed

    def reasons() -> Iterator[bool]:
        yield changes.forced
        yield cursor is None or changes.signature != cursor.signature or cursor.lapsed(now)  # S-102-7
        yield bool(changes.updated)
        yield changes.window  # the land window opened with a queue (spec 056)
        yield before.live.without(handed).expired(now, limits.retry)
        yield hands.unseen or hands.ended
        yield read.asked or read.stirred or read.moved
        yield any(  # S-137-10: a push finished its checks while the session that ended ok ran
            key.startswith(f"{PRS_OPEN} #") and pushed(hand, changes.pulls.get(int(key.rsplit("#", 1)[1])))
            for key, hand in handed.hands.items()
            if key in hands.fresh
        )
        yield freed
        yield handed.due(now, limits.idle_days, read.waited)  # S-092-5

    return any(reasons())


@dataclass(frozen=True, slots=True)
class SweepRead:
    """The sweep a walk reads. keep: what sweep.json becomes, None to leave it"""

    read: Swept
    keep: Swept | None


@dataclass(frozen=True, slots=True)
class Wrote:
    """The two due writes: their parts of the line, and what sweep.json holds of them after this tick"""

    upgrades: str | None
    permissions: str | None
    stored: tuple[Proposals | None, Notice | None]
    ran: bool


def write_due(due: DueWrites | None, sweeping: bool, known: Swept | None) -> Wrote:
    """The proposal, then the notice, before the sweep's read, whose rows then see the issue (S-047-1)"""
    proposal = None if due is None else due.upgrades(sweeping)
    notice = None if due is None else due.permissions(sweeping)
    before = (None, None) if known is None else (known.upgrades, known.permissions)
    return Wrote(
        None if proposal is None else proposal.line,
        None if notice is None else notice.line,
        (before[0] if proposal is None else proposal.stored, before[1] if notice is None else notice.stored),
        proposal is not None or notice is not None,
    )


def swept_now(
    source: Source,
    changes: Changes,
    sweeping: bool,
    known: Swept | None,
    failed: SweepFailed | None,
    wrote: Wrote,
    now: dt.datetime,
) -> SweepRead:
    upgrades, permissions = wrote.stored
    if sweeping:
        try:
            rows = tuple(source.sweep(changes))
        except ShipmillError as exc:  # S-112-13: sweep.json stays the last good sweep's
            if limit_refusal(exc) is not None:  # S-155-12: the limit's refusal is no failed sweep
                raise
            line = first_line(exc)
            raise SweepError(exc, SweepFailed(now, 1, line) if failed is None else failed.after(now, line)) from exc
        swept = Swept(now, rows, changes.tag, upgrades, permissions)
        return SweepRead(swept, swept)
    if known is None:  # backing off before any good sweep: no rows, and nothing to keep
        return SweepRead(Swept(now, (), changes.tag), None)
    noted = replace(known, upgrades=upgrades, permissions=permissions) if wrote.ran else known
    return SweepRead(noted, noted if noted != known else None)


@dataclass(frozen=True, slots=True)
class Reads:
    """What a walk may read of GitHub, each at most once and only when it is asked"""

    source: Source
    pulls: Callable[[Changes], tuple[ListedPull, ...]]
    claimed: Callable[[], Mapping[int, Claim]] | None = None
    listing: Callable[[], Listing] | None = None

    def twice(self) -> Reads:
        """For a tick that walks a second time over the same reads (S-141-1)"""
        claimed = None if self.claimed is None else cache(self.claimed)
        listing = None if self.listing is None else cache(self.listing)
        return Reads(KeptTiers(self.source), self.pulls, claimed, listing)


def tick_walk(
    reads: Reads,
    records: WalkRecords,
    before: Before,
    limits: Limits,
    due: DueWrites | None,
    asked: Asked,
    now: dt.datetime,
    repo: str,
) -> WalkedTick:
    """The change check, the two due writes, the sweep and the walk. No change and no sweep due: QUIET"""
    reads = reads.twice() if asked.listing else reads
    cursor = records.cursor()
    hands = hands_now(records, before, now, limits.retry)
    known = records.swept()
    read = read_changes(reads, cursor, hands, before, repo)
    changes = read.changes
    freed = bool(changes.closed) and not records.linked().isdisjoint(changes.closed)
    failed = records.sweep_failed()
    sweeps, backoff = sweep_due(None if known is None else known.at, failed, now, limits.sweep_hours, repo)
    sweeping = asked.sweep or sweeps  # S-112-15: --sweep sweeps whatever sweep-failed.json says
    change = asked.walk or changed(read, hands, cursor, freed, before, limits, now)
    run = WalkRun(change, (), sweeping, backoff=None if sweeping else backoff)
    wrote = write_due(due, sweeping, known)
    if cursor is not None and not change and not sweeping:
        noted = None
        if known is not None and wrote.ran:
            noted = replace(known, upgrades=wrote.stored[0], permissions=wrote.stored[1])
        return WalkedTick(
            unchanged(cursor, records.questions(), limits, run, wrote),
            changes,
            read.handed,
            swept=noted,
            pulls=read.pulls,
        )
    swept = swept_now(reads.source, changes, sweeping, known, failed, wrote, now)
    pick = None
    if reads.listing is not None:
        always = sweeping or changes.forced or freed or (cursor is not None and cursor.lapsed(now))
        pick = Pick(reads.listing, records.listed(), always)
    given = WalkInput(
        reads.source,
        changes,
        swept.read,
        read.handed,
        now,
        limits.retry,
        limits.lands,
        None if before.dead is None else GateSession(before.dead.session),
        limits.idle_days,
        read.waited,
        reads.claimed,
        limits.questions,
        pick,
        room=before.room,
        one_each=limits.one_each,
        live=before.live,
        cleared=cleared_pulls(read.pulls, read.waited),
        wip=limits.wip,
    )
    trace: dict[int, Met] = {}
    found = walk(given, trace)
    waits = pull_waits(read.pulls, read.waited)
    listing = None
    if asked.listing:  # the tick's own list read, so its blockers hold the same subjects, and every tier
        every = None if reads.listing is None else Pick(reads.listing, None, always=True, whole=True)
        met: dict[int, Met] = {}
        listing = WalkMet(found, walk(replace(given, pick=every, room=LISTING_ROOM), met), met, changes, waits)
    decision = walk_decided(found, replace(run, tiers=found.tiers), before.sessions, limits.retry, limits.lands)
    said = replace(decision.said, upgrades=wrote.upgrades, permissions=wrote.permissions)
    red = base_reading(found.tiers, found.rows, None if cursor is None else cursor.base_red)
    listed, unlisted = listed_mark(found, now)
    return WalkedTick(
        replace(decision, said=said),
        changes,
        hands_after(found, before.live, now, limits.retry),
        Cursor(now - CURSOR_OVERLAP, changes.signature, red, found.claims_until),
        swept.keep,
        found.rows,
        found.hand,
        swept.read.rows,
        listed,
        unlisted,
        WalkMet(found, found, trace, changes, waits),
        listing,
        read.pulls,
    )


def unchanged(cursor: Cursor, questions: Questions | None, limits: Limits, run: WalkRun, wrote: Wrote) -> WalkDecision:
    """S-046-1, naming the questions limit the last walk reached while the config still sets it (S-120-7)"""
    limit = questions if questions is not None and questions.limit == limits.questions else None
    line = f"no change since {cursor.at.isoformat(timespec='minutes')}"
    said = WalkSaid(run, limit, upgrades=wrote.upgrades, permissions=wrote.permissions)
    return WalkDecision(Action.QUIET, line if limit is None else f"{line}; {limit.line()}", said)


def hands_after(found: Walked, live: Live, now: dt.datetime, retry: dt.timedelta) -> Handed:
    """The hands a walk leaves: one that stopped at an item keeps those of the tiers below it; one that read
    every tier drops the hand of an item it no longer finds (#926), but not of a tier it skipped (S-123-5). A
    live session's stay (S-116-7)"""
    if found.item is not None:
        hands = found.handed.stopped(now, retry)
    else:
        kept = found.handed.kept(now, retry)
        skipped = {key: hand for key, hand in kept.hands.items() if key in found.kept}
        hands = Handed({**skipped, **still_found(kept, found.rows).hands})
    return live.kept(found.handed, hands) if live.at else hands


def listed_mark(found: Walked, now: dt.datetime) -> tuple[ListedMark | None, bool]:
    """S-123-6: listed.json after a walk that read tiers 4 and 6 and handed from neither, and whether it goes
    instead, since the walk handed from one and left the rows after it unhanded"""
    if found.listed is None:
        return None, False
    handing = (found.tier, *(p.tier for p in found.more))
    if found.item is not None and any(tier in LISTED_TIERS for tier in handing):
        return None, True
    read_both = all(tier in found.tiers for tier in LISTED_TIERS)
    return (ListedMark(now - CURSOR_OVERLAP, found.listed) if read_both else None), False
