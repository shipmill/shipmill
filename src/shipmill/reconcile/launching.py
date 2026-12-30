"""The launch of a tick (spec 173, slice 17): one session for each item its walk held, in walk order (S-116-8).
Each is claimed, and recorded so that a start that failed is walked again: at max_sessions 1 its hands are written
after its session started, above it before, and put back when it didn't (S-046-11)"""

import datetime as dt
import uuid
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Protocol

from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.claim import Holder
from shipmill.domain.gate.decision import Handing, PluginRead, TickDecision
from shipmill.domain.gate.gate_records import CAUSED, Action, Hand, Handed, Ready, WaitFrom
from shipmill.domain.gate.gate_session import GateSession
from shipmill.domain.gate.hands import handing as hands_after
from shipmill.domain.gate.host import Worktrees
from shipmill.domain.gate.item_identity import claimable, item_key, subject_key
from shipmill.domain.gate.item_identity import subjects as subjects_of
from shipmill.domain.gate.launch import Claimed, Launch, Launches
from shipmill.domain.gate.launched import (
    OneLaunch,
    Readings,
    SessionBegun,
    TickLaunch,
    claim_cut,
    subject_ready,
    together,
)
from shipmill.domain.gate.precheck import KeptRead
from shipmill.domain.gate.prompt import StateScripts, headless_prompt, interactive_prompt, stacked
from shipmill.domain.gate.session_state import Deaths
from shipmill.domain.gate.watch_row import WatchRow
from shipmill.ops.session_start import (
    Confined,
    HeadlessStart,
    Starts,
    begin_attached,
    begin_headless,
    clear_drafts,
    gate_holder,
    in_own_tree,
    stop_finished,
    take,
)
from shipmill.ops.verify_commands import Verifier, verify_due
from shipmill.policy.agents import sessions_cap
from shipmill.reconcile.deciding import Ready as TickReady
from shipmill.reconcile.pausing import refused_by_limit
from shipmill.reconcile.ready import after_death, still_due
from shipmill.reconcile.running import naming
from shipmill.reconcile.tick_ports import Given, Ports


@dataclass(frozen=True, slots=True)
class WalkRead:
    """What the walk read, for a session's first read of the state (S-103-12): the flags it read with, the
    pre-check's reads, the tiers and their rows"""

    flags: tuple[str, ...]
    reads: tuple[KeptRead, ...]
    tiers: tuple[int, ...]
    rows: tuple[WatchRow, ...]
    sweep_rows: tuple[WatchRow, ...]


class LaunchFiles(Protocol):
    """The state files a launch leaves"""

    @property
    def snapshot(self) -> Path: ...

    def keep_snapshot(self, read: WalkRead) -> None: ...

    def log(self, session: str) -> Path: ...

    def log_end(self, session: str) -> dt.datetime | None:
        """When a session's log was last written; None without one"""
        ...

    def put_back(self) -> Callable[[], None]:
        """The walk's files as they stand, and what puts them back"""
        ...


class LaunchFacts(Protocol):
    """What a prompt names of the gate's own"""

    def scripts(self, plugin: PluginRead | None) -> StateScripts: ...

    def product_gh(self, plugin: PluginRead | None) -> str | None:
        """#2219: how a session reads the product's other repos; None outside a product"""
        ...


@dataclass(frozen=True, slots=True)
class LaunchPorts[Box]:
    """What a launch starts sessions through. credential: how a pause names what they run with
    (spec 089), known once the tick read it"""

    starts: Starts[Box]
    files: LaunchFiles
    facts: LaunchFacts
    trees: Worktrees
    verifier: Verifier | None
    credential: Callable[[], str | None]
    new_session: Callable[[], uuid.UUID]
    clock: Callable[[], dt.datetime]
    say: Callable[[str], None]


@dataclass(slots=True)
class Launcher[Box]:
    """One tick's launches. handed: the hands as each leaves them; live: gate.json's launches still live beside
    the newest; begun and waits: what the journal keeps of each session"""

    ports: Ports
    launch: LaunchPorts[Box]
    given: Given
    ready: TickReady
    handed: Handed
    live: list[Launch]
    untouched: bool = True  # no session of this tick has its claims yet
    begun: list[SessionBegun] = field(default_factory=list)
    waits: list[Ready] = field(default_factory=list)
    _tier_6: Sequence[WatchRow] | None = None

    @property
    def cap(self) -> int:
        return sessions_cap(self.ready.settled.agents)

    def tier_6(self) -> Sequence[WatchRow]:
        """Read again once a tick, however many hand-offs it holds (spec 116)"""
        if self._tier_6 is None:
            self._tier_6 = self.ready.source.tier(6, self.ready.walked.changes)
        return self._tier_6

    def one(self, decision: TickDecision) -> OneLaunch:
        if not self.ready.settled.headless:
            return self.start(decision, None, None)
        session = self.launch.new_session()
        if self.cap == 1:
            return self.start(decision, session, None)
        before = len(self.begun)
        return in_own_tree(
            self.launch.trees,
            str(session),
            self.launch.say,
            lambda tree: self.start(decision, session, tree),
            lambda: len(self.begun) > before,
        )

    def start(self, decision: TickDecision, session: uuid.UUID | None, tree: Path | None) -> OneLaunch:
        """The sandbox, the claims, then the session. session None: an interactive one, whose id is Claude's"""
        starts, item = self.launch.starts, handed_item(decision).item
        confined: Confined[Box] | None = None
        if session is not None:
            named = subjects_of(item) or ()
            confined = starts.confined(named[0] if len(named) == 1 else None, self.ready.settled.read.bot_login, tree)
            running = self.ready.settled.lived.running
            if self.untouched and (running is None or not running.count):  # beside a live one the drafts stay
                clear_drafts(starts)
        claims, numbers = self.ports.claims, claimable(item)
        if claims is None or not numbers or (hub := claims.hub()) is None:
            return self.begin(decision, session, tree, confined, None)
        named_as = str(session if session is not None else self.launch.new_session())
        minutes, begun = self.ready.settled.agents.claim_minutes, len(self.begun)
        try:
            with self.ports.timed("claims"):
                claimed = take(hub, claims.reads(), numbers, named_as, minutes, self.given.now)
            decision = claim_cut(decision, numbers, () if claimed is None else claimed.numbers)
            if claimed is None:
                return OneLaunch(decision)
            return self.begin(decision, session, tree, confined, claimed)
        except ShipmillError, OSError:
            if len(self.begun) == begun:  # #3676: no session works on them
                claims.give_back(gate_holder(named_as))
            raise

    def begin(
        self,
        decision: TickDecision,
        session: uuid.UUID | None,
        tree: Path | None,
        confined: Confined[Box] | None,
        claimed: Claimed | None,
    ) -> OneLaunch:
        """The session itself, its item claimed"""
        grant = () if confined is None else confined.grant
        if self.untouched:
            self.untouched = False
            self.settle_first()
        text = self.prompt(decision)
        if session is None:
            return OneLaunch(decision, self.attached(decision, text, claimed))
        begun = HeadlessStart(session, text, tree, None if confined is None else confined.box, holder_of(claimed))
        self.headless(decision, begun, claimed)
        return OneLaunch(decision, str(session), grant=grant, follow=f"tail -f {self.launch.files.log(str(session))}")

    def settle_first(self) -> None:
        """Before the tick's first session: what the walk read, for its first read, and the finished sessions
        stopped"""
        ready, handing = self.ready, handed_item(self.ready.decision)
        reads = () if ready.precheck is None else ready.precheck.reads
        walked, tiers = ready.walked, ready.walked.decision.said.run.tiers
        flags = tuple(ready.settled.read.flags())
        self.launch.files.keep_snapshot(WalkRead(flags, reads, tiers, walked.rows, walked.sweep_rows))
        stop_finished(self.launch.starts, handing.finished)

    def prompt(self, decision: TickDecision) -> str:
        """Built once the item is cut (spec 061), naming the scripts of the install the session loads (#2219)"""
        settled, handing = self.ready.settled, handed_item(decision)
        agents, read, said = settled.agents, settled.read, self.ready.walked.decision.said
        plugin, facts = decision.checks.plugin, self.launch.facts
        scripts, stacks = facts.scripts(plugin), stacked(handing.item, self.ready.walked.changes.pulls)
        told = (
            agents.prompt,
            self.given.repo,
            (handing.item,),
            self.given.now,
            self.ports.github.login(),
            read.bot_login,
            read.roles,
            handing.subjects,
            handing.idle,
            self.launch.files.snapshot,
            read.flags(),
            said.questions,
        )
        if settled.headless:
            product = facts.product_gh(plugin)
            return headless_prompt(*told, product, levels=settled.levels, scripts=scripts, wip=said.wip, stacks=stacks)
        return interactive_prompt(*told, levels=settled.levels, scripts=scripts, wip=said.wip, stacks=stacks)

    def attached(self, decision: TickDecision, text: str, claimed: Claimed | None) -> str:
        handing = handed_item(decision)
        with self.ports.timed("session_start"):
            session = begin_attached(self.launch.starts, text, holder_of(claimed))
        self.began(session, handing)
        self.handed = self.hands(session, handing)
        self.ports.launches.newest(self.record(session, handing.item, claimed))
        self.settle(self.handed)
        return session

    def headless(self, decision: TickDecision, start: HeadlessStart[Box], claimed: Claimed | None) -> None:
        """On record before its process starts, as the tick's own process, and completed with the session's after
        (#3809): a tick that dies between the two, or can't write the second, leaves a launch the next one finds by
        its log"""
        handing, session = handed_item(decision), str(start.session)
        after, launches = self.hands(session, handing), self.ports.launches
        record, own = self.record(session, handing.item, claimed), self.launch.starts.own()
        launch = replace(record, process=own, sandboxed=start.box is not None, worktree=start.tree, starting=True)
        beside = tuple(self.live) if self.cap > 1 else None  # S-116-2: at 1, no live key
        found = launches.load()
        launches.save(Launches(launch, beside))
        try:
            if self.cap > 1:  # S-116-8: recorded before its session starts, and put back when it doesn't
                self.settle(after)
            with self.ports.timed("session_start"):
                pid = begin_headless(self.launch.starts, start)
        except ShipmillError, OSError:
            launches.restore(found)
            raise
        try:
            self.began(session, handing)  # it reads the hand this one replaces
        finally:
            self.handed = after
        launch = replace(launch, process=self.launch.starts.process(pid), starting=False)
        launches.save(Launches(launch, beside))
        self.live.append(launch)
        if self.cap == 1:
            self.settle(after)

    def settle(self, handed: Handed) -> None:
        self.ports.files.keep_walk(replace(self.ready.walked, handed=handed))

    def failed(self, put_back: Callable[[], None]) -> None:
        """#3665: a launch that raised leaves the change unread, so the next tick walks to its item again: the walk's
        files as the tick found them, save the hands of the sessions that did start, beside a cursor that has lapsed,
        which keeps what changed since it. precheck.json isn't marked read yet (`launch_all`)"""
        if self.cap > 1 or self.begun:  # at 1 nothing is written before a session starts
            put_back()
        if self.begun:
            cursor = self.ports.files.cursor()
            lapsed = None if cursor is None else replace(cursor, claims_until=self.given.now)
            walked = replace(self.ready.walked, handed=self.handed, cursor=lapsed, listed=None, unlisted=False)
            self.ports.files.keep_walk(walked)

    def hands(self, session: str, handing: Handing) -> Handed:
        pulls, woke = self.ready.walked.changes.pulls, [n for n, _ in handing.idle]  # spec 092: a hand on its wake
        return hands_after(self.handed, handing.item, GateSession(session), self.given.now, pulls, woke)

    def record(self, session: str, item: WatchRow, claimed: Claimed | None) -> Launch:
        return Launch(
            item_key(item),
            session,
            self.given.now,
            deaths=self.deaths(item),
            item=item.brief(),
            credential=self.launch.credential(),
            claims=claimed,
        )

    def deaths(self, item: WatchRow) -> Deaths | None:
        """S-046-15: the run of dead sessions is this item's own. An end the host or its account caused counts no
        attempt (S-089-6, S-095-2)"""
        last, dead = self.ready.settled.last, self.ready.settled.lived.dead
        if dead is None or last is None or item_key(item) != last.fingerprint:
            return None
        return last.deaths if dead.end in CAUSED else dead.deaths

    def began(self, session: str, handing: Handing) -> None:
        self.begun.append(SessionBegun(session, self.launch.clock()))
        self.waits.extend(self.ready_times(session, handing))

    def ready_times(self, session: str, handing: Handing) -> Iterator[Ready]:
        """Spec 136: when each subject became ready, from the reads the tick made, against the hand it replaces"""
        now, item, ready = self.given.now, handing.item, self.ready
        numbers = subjects_of(item)
        if numbers is None:
            yield Ready(session, None, now, WaitFrom.SEEN)
            return
        woke = {n for n, _ in handing.idle}
        for number in numbers:
            pull = ready.walked.changes.pulls.get(number)
            listed = None if ready.listing is None else ready.listing.items.get(number)
            hand = self.handed.hands.get(subject_key(item, number))
            read = Readings(None if pull is None else pull.updated, listed)
            if hand is not None:
                log_end, due = self.launch.files.log_end(hand.session), self.due(hand, number in woke)
                read = replace(read, log_end=log_end, due=due)
            yield subject_ready(session, number, read, now)

    def due(self, hand: Hand, woke: bool) -> dt.datetime | None:
        """When a hand fell due by the clock: on its wake (D-111), or its back-off or retry (D-100); None when it
        didn't"""
        settled = self.ready.settled
        if woke:
            return hand.at + dt.timedelta(days=settled.agents.idle_days)
        return None if hand.within(self.given.now, settled.retry) else hand.retried(settled.retry)


def handed_item(decision: TickDecision) -> Handing:
    if decision.handing is None:
        raise ValueError("a launch hands an item")
    return decision.handing


def holder_of(claimed: Claimed | None) -> Holder | None:
    return None if claimed is None else claimed.holder


def queue(ready: TickReady) -> Iterator[TickDecision]:
    """S-116-8: one launch per item the walk held, the first the decision's own."""
    first = handed_item(ready.decision)
    yield ready.decision
    for pick in first.more:
        handing = Handing(pick.item, pick.tier, pick.cut, pick.idle, finished=first.finished)
        reason = f"{pick.item.brief()} needs an agent (tier {pick.tier})"
        yield replace(ready.decision, reason=reason, handing=handing)


def live_beside(ports: Ports, ready: TickReady) -> list[Launch]:
    """S-116-3: the gate's launches still live, as gate.json holds them now, after any renewal this tick wrote"""
    lived = ready.settled.lived
    if lived.running is None:
        return list(lived.others)
    own, found = {one.session for one in lived.running.own}, ports.launches.load()
    every = () if found is None else (*found.others, found.newest)
    return [one for one in every if one.session in own]


def verified[Box](ports: Ports, launch: LaunchPorts[Box], given: Given, ready: TickReady) -> str | None:
    """What the check of [agents] verify says before the tick's first session, headless alone; None when no check
    ran"""
    if launch.verifier is None:
        return None
    settled = ready.settled
    with ports.timed("verify"):
        if not settled.headless or not settled.agents.verify:
            return None
        return verify_due(launch.verifier, settled.agents.verify, given.now, settled.retry)


def refused_launch(ready: TickReady, reason: str, given: Given) -> TickDecision:
    """S-155-12: GitHub's limit refused a call on the way to a session"""
    said = naming(reason, ready.settled.lived.running, given.now, paused=True)
    return replace(ready.decision, action=Action.PAUSED, reason=said, handing=None, writes_as=None, asks_as=None)


def launch_all[Box](
    ports: Ports, launch: LaunchPorts[Box], given: Given, ready: TickReady, begun: list[SessionBegun] | None = None
) -> TickLaunch:
    """A session for each item, in walk order. The change is marked read once every launch is done and one started a
    session; with none started, or one GitHub's limit refused, the next tick walks again (#2200, #3810). begun: the
    sessions it started, for a caller that records them when a later one raises (#3675)"""
    started = [] if begun is None else begun
    step = Launcher(ports, launch, given, ready, ready.walked.handed, live_beside(ports, ready), begun=started)
    put_back = launch.files.put_back()
    try:
        done = launched(ports, launch, given, ready, step, put_back)
    except ShipmillError, OSError:
        step.failed(put_back)
        raise
    chosen = together(done)
    refused = any(one.decision.action is Action.PAUSED for one in done)
    if chosen.session is not None and not refused:
        ready.keep_read(ports, given)
    return TickLaunch(chosen, tuple(step.begun), tuple(step.waits))


def launched[Box](
    ports: Ports,
    launch: LaunchPorts[Box],
    given: Given,
    ready: TickReady,
    step: Launcher[Box],
    put_back: Callable[[], None],
) -> list[OneLaunch]:
    """Each item's launch, up to one GitHub's limit refuses (S-155-12). That one leaves the walk's files as any failed
    launch does, so the next tick comes back to its item, and the sessions started before it stand"""
    done: list[OneLaunch] = []
    first = True
    for decision in queue(ready):
        try:
            due = still_due(decision, step.tier_6)
            if due.action is not Action.LAUNCH:  # S-061-13: nothing is recorded, so the next tick walks
                done.append(OneLaunch(due))
                continue
            said = verified(ports, launch, given, ready) if first else None
            made = step.one(after_death(due) if first else due)
        except ShipmillError as exc:
            reason = refused_by_limit(ports.pauses, exc)
            if reason is None:
                raise
            step.failed(put_back)
            done.append(OneLaunch(refused_launch(ready, reason, given)))
            break
        done.append(replace(made, verify=said))
        first = False
    return done
