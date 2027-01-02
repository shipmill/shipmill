"""A tick from its state read to its launch (spec 173, slice 16): the walk, the files it leaves whatever it
decides, its decision explained, and the checks before a launch"""

import datetime as dt
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field, replace
from functools import partial

from shipmill.domain.gate.change_check import Source
from shipmill.domain.gate.claim import Claim
from shipmill.domain.gate.decision import TickDecision, TickWalk, maintainer_holds
from shipmill.domain.gate.gate_records import CAUSED, Action, InFlight, LastResult, WalkRun
from shipmill.domain.gate.listing import Listed
from shipmill.domain.gate.listing import listing as listing_of
from shipmill.domain.gate.live_sessions import LiveSessions
from shipmill.domain.gate.row_lists import waiting_items
from shipmill.domain.gate.session_state import DEAD_STREAK, Dead
from shipmill.domain.gate.session_waits import Asked as AskedItem
from shipmill.domain.gate.session_waits import Waiting
from shipmill.domain.gate.taken_again import held_again
from shipmill.domain.gate.tick_items import tick_items
from shipmill.domain.gate.walk_records import WAITING_TIER
from shipmill.domain.gate.walked import Live
from shipmill.domain.gate.watch_row import NEEDS_DECISION, WatchRow
from shipmill.domain.items.listing import Listing, ListingRead
from shipmill.policy.agents import sessions_cap
from shipmill.policy.autonomy import Autonomy
from shipmill.reconcile.opening import Found, Opened
from shipmill.reconcile.precheck import Prechecked
from shipmill.reconcile.ready import Launching, plugin_read, shown, signed_in
from shipmill.reconcile.running import (
    Holding,
    naming,
)
from shipmill.reconcile.settling import Settled, release, release_kept
from shipmill.reconcile.state_read import Lister, TimedSource
from shipmill.reconcile.tick_ports import Ended, Given, Ports, TickWrites
from shipmill.reconcile.walking import (
    Asked,
    Before,
    Limits,
    Reads,
    SweepError,
    WalkedTick,
    tick_walk,
)


@dataclass(frozen=True, slots=True)
class Ready:
    """A launch every check let through, and what starting its sessions goes by. last: the newest launch, None
    while it runs"""

    decision: TickDecision
    waiting: tuple[Waiting, ...]
    settled: Settled
    walked: WalkedTick
    listing: Listing | None
    source: Source
    precheck: Prechecked | None

    def keep_read(self, ports: Ports, given: Given) -> None:
        """S-103-8: the change marked read in precheck.json, the last thing a settled tick writes of its walk. Until
        then the file holds the reads the tick started with, so whatever stops it, a full disk or a kill too, the
        next tick walks again (S-138-13, #3810)"""
        if self.precheck is not None:
            outside = self.walked.waits_outside(given.repo)
            self.precheck.checked(self.walked.changes, given.now, ports.keep_precheck, outside)


@dataclass(slots=True)
class ListRead:
    """The walk's list of the open items, read once, and why the item cache kept none of it"""

    ask: Callable[[], ListingRead]
    found: ListingRead | None = field(default=None)

    def __call__(self) -> Listing:
        self.found = self.ask()
        return self.found.listing


NO_WALK = WalkRun(False, (), False)


def walk_and_decide(ports: Ports, given: Given, opened: Opened, found: Found, settled: Settled) -> Ended | Ready:
    """Steps 27 to 38"""
    agents, lived, now = settled.agents, settled.lived, given.now
    given_source = ports.github.state(settled.read)
    source: Source = TimedSource(given_source, ports)
    writes = ports.github.writes(settled.identity, settled.maintainers)
    settled = replace(settled, last=release(ports, settled.last))  # kept until the host's pause let this tick on
    release_kept(ports)
    running, cap = lived.running, sessions_cap(agents)
    room = cap - (0 if running is None else running.count)
    if running is not None and room < 1:  # the refreshed config lowered max_sessions
        full = Holding(Action.RUNNING, running.line(now))
        if opened.step.past.stops(full):
            return Ended(TickDecision(full.action, full.reason, settled.facts), opened.waiting)
    live = Live() if running is None else running.live()
    lister = given_source if isinstance(given_source, Lister) else None
    listing = None if lister is None else ListRead(partial(ports.github.listing, lister, settled.read))
    ends = ports.sessions.hand_end(settled.last) if settled.headless else None
    try:
        walked = tick_walk(
            Reads(source, ports.github.pulls, others_claims(ports, settled, running), listing),
            ports.files,
            Before(settled.last, lived.dead, at_streak(lived.dead), ends, live, max(room, 1), opened.sessions),
            Limits(
                settled.retry,
                agents.sweep_hours,
                settled.levels.land is not Autonomy.OBSERVE,
                agents.idle_days,
                agents.questions,
                agents.wip,
                cap > 1,
            ),
            writes,
            Asked(given.walk, given.sweep, given.dry_run and given.walk),
            now,
            given.repo,
        )
    except SweepError as exc:  # proposed.json stays, so what ran this tick runs again (D-171)
        ports.files.keep_sweep_failed(exc.failed)
        raise
    opens = None if listing is None or listing.found is None else listing.found.listing
    walked = pruned(ports, walked, opens)
    asked = keep_walk_files(ports, given, settled, walked, source, writes)
    decision = decided(ports, given, settled, walked, asked, given_source, opened)
    unkept = None if listing is None or listing.found is None else listing.found.unkept
    if decision.walk is not None:
        decision = replace(decision, walk=replace(decision.walk, unkept=unkept))
    if opened.step.past.kept:
        return Ended(decision, opened.waiting)
    decision = explained(decision, settled, walked, now, lived.result, live)
    ready = Ready(decision, opened.waiting, settled, walked, opens, source, found.precheck)
    return checked(ports, given, ready)


def others_claims(
    ports: Ports, settled: Settled, running: LiveSessions | None
) -> Callable[[], Mapping[int, Claim]] | None:
    """S-116-7: the claims that take an item: none of the gate's own sessions', live or just ended"""
    if ports.claims is None:
        return None
    held = () if running is None else (o.claims.holder for o in running.own if o.claims is not None)
    return partial(ports.claims.others, (*settled.own, *held))


def at_streak(dead: Dead | None) -> bool:
    """#500: DEAD_STREAK sessions in a row died of themselves; an end the host or its account caused is no
    attempt (S-089-6, S-095-2)"""
    return dead is not None and dead.end not in CAUSED and dead.deaths.count >= DEAD_STREAK


def pruned(ports: Ports, walked: WalkedTick, opens: Listing | None) -> WalkedTick:
    """S-102-18: a sweep deletes the lapsed claims of closed items, before sweep.json is written"""
    if ports.claims is None or walked.swept is None or not walked.decision.said.run.sweep:
        return walked
    line = ports.claims.prune(None if opens is None else opens.items)
    return walked if line is None else replace(walked, swept=replace(walked.swept, claims=line))


def keep_walk_files(
    ports: Ports, given: Given, settled: Settled, walked: WalkedTick, source: Source, writes: TickWrites
) -> tuple[AskedItem, ...]:
    """What stands whatever the tick decides, since every read went through: the writes made, the limits met
    and the sweep. The items waiting on a decision, as recorded"""
    said = walked.decision.said
    writes.keep()
    ports.files.keep_questions(settled.agents.questions, said.run.tiers, said.questions)
    ports.files.keep_held(said.run.tiers, said.held)
    rows = waiting_rows(ports, given, walked, source) if settled.headless else []
    if walked.swept is not None:
        ports.files.keep_swept(walked.swept)
    if said.run.sweep:  # S-112-15: a sweep that succeeds ends the back-off
        ports.files.keep_sweep_failed(None)
    return ports.files.ask(waiting_items(rows)) if settled.headless else ()


def waiting_rows(ports: Ports, given: Given, walked: WalkedTick, source: Source) -> list[WatchRow]:
    """S-046-17: tier 4's rows when the walk read it; else its read, when a waiting item may have been answered;
    else the items on record, read from nowhere"""
    if WAITING_TIER in walked.decision.said.run.tiers:
        return [r for r in walked.rows if r.state == NEEDS_DECISION]
    stored, changes = sorted(ports.files.decisions()), walked.changes
    if changes.asked or changes.forced or set(changes.updated) & set(stored):
        return [r for r in source.tier(WAITING_TIER, changes) if r.state == NEEDS_DECISION]
    detail = " ".join(f"#{n}" for n in stored)
    return [WatchRow(NEEDS_DECISION, given.repo, detail, False, named=tuple(stored))] if stored else []


def decided(
    ports: Ports,
    given: Given,
    settled: Settled,
    walked: WalkedTick,
    asked: tuple[AskedItem, ...],
    source: Source,
    opened: Opened,
) -> TickDecision:
    """The walk's decision with what the tick knew, its items (S-149-10) and a dry run's listing (S-141-1)"""
    found, limits = walked.decision, (settled.levels.land is not Autonomy.OBSERVE, settled.retry)
    idle = settled.agents.idle_days
    listing: Listed | None = None
    if (met := walked.listing) is not None:
        own = replace(met.decided, item=None, more=()) if opened.step.past.kept else met.decided
        reads = ports.github.listing_reads(source, met, settled.read)
        listing = listing_of(given.repo, own, met.listed, met.trace, met.changes, reads, *limits, idle)
    items = None
    if (met := walked.own) is not None:
        snapshot, roles = ports.files.snapshot(source)
        items = tick_items(
            given.repo, met.decided, met.trace, met.changes, snapshot, roles, met.pull_waits, *limits, idle, given.now
        )
    walk = TickWalk(found.said, found.taken, asked, walked.rows, items, listing)
    reason = naming(found.reason, settled.lived.running, given.now)
    return TickDecision(found.action, reason, settled.facts, walk=walk, handing=found.handing)


def explained(
    decision: TickDecision,
    settled: Settled,
    walked: WalkedTick,
    now: dt.datetime,
    result: LastResult | None,
    live: Live,
) -> TickDecision:
    """What a walk that starts nothing says more: what is in flight (spec 048), that the last session died on the
    item (#500), or that every hand waits on the maintainer (#2602)"""
    if decision.action is Action.QUIET and walked.changes.flight is not None:
        flight = InFlight.of(walked.changes.flight, result).holding(
            walked.handed, frozenset(live.at), now, settled.retry, settled.agents.idle_days
        )
        return replace(decision, reason=f"{decision.reason}; {flight.line(now)}", in_flight=flight)
    if decision.action is not Action.UNCHANGED:
        return decision
    dead = settled.lived.dead
    if dead is not None and walked.hand is not None:
        # #4032: `taken_again`'s answer; a dead session's hand is never idle (spec 061)
        again = held_again(walked.hand, settled.retry, settled.agents.idle_days, changed=True)
        reason = f"{dead.summary()}; no session starts for the same item until it is taken again {again.said}"
        reason += f"; fix: {dead.fix}"
        return replace(decision, action=Action.SESSION_DEAD, reason=reason)
    if walked.cursor is None or walked.cursor.claims_until is not None:
        return decision
    holds = maintainer_holds(walked.handed, walked.changes, walked.pulls, settled.maintainers)
    return decision if holds is None else replace(decision, reason=f"{decision.reason}; {holds}")


def checked(ports: Ports, given: Given, ready: Ready) -> Ended | Ready:
    """Steps 34 to 38: the checks before a launch. A tick that starts nothing leaves its walk on record and
    the change read; one a check stopped leaves neither, so the next tick walks again (#2200, S-138-13)"""
    settled = ready.settled
    step = Launching(ports.preflights, ports.timed, settled.identity)
    decision = signed_in(step, ready.decision)
    if decision.action in (Action.QUIET, Action.UNCHANGED, Action.SESSION_DEAD):
        ports.files.keep_walk(ready.walked)
        ready.keep_read(ports, given)
        return Ended(decision, ready.waiting)
    if decision.action is not Action.LAUNCH:
        return Ended(decision, ready.waiting)
    login = ports.github.login()
    identity = settled.identity
    asks_as = login if settled.headless and identity is None else None  # GitHub notifies nobody of their own mention
    decision = replace(decision, writes_as=None if identity is None else identity.login, asks_as=asks_as)
    if given.dry_run:
        return Ended(shown(step, decision, ready.source, ready.walked.changes), ready.waiting)
    ports.preflights.prepare(identity)
    decision = plugin_read(step, decision)
    return replace(ready, decision=decision) if decision.action is Action.LAUNCH else Ended(decision, ready.waiting)
