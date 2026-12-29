"""A tick up to its first reads (spec 173, slice 16): the credential, the sessions listed, the pauses read before
GitHub is, a session running alone, the pre-check and the hold"""

import datetime as dt
from collections.abc import Callable
from dataclasses import dataclass

from shipmill.domain.gate.credential import ApiKey, ClaudeAuth, CredentialKind, Token
from shipmill.domain.gate.decision import Checks, TickDecision, TickFacts
from shipmill.domain.gate.gate_records import Action, LastResult, Running
from shipmill.domain.gate.launch import Launch
from shipmill.domain.gate.launch_preflight import headless_only
from shipmill.domain.gate.session_launch import Session
from shipmill.domain.gate.session_state import Dead
from shipmill.domain.gate.session_waits import Waiting
from shipmill.policy.agents import AgentsConfig, Mode, sessions_cap
from shipmill.policy.autonomy import Hold
from shipmill.reconcile.precheck import Prechecked
from shipmill.reconcile.running import (
    Holding,
    RunningStep,
    WalkPast,
    alone,
    naming,
    renew_paused,
)
from shipmill.reconcile.tick_ports import Ended, Given, Ports


@dataclass(frozen=True, slots=True)
class Lease:
    """The settings a running session's steps read, each only when it is asked"""

    settings: Callable[[], AgentsConfig]

    def claim_minutes(self) -> int:
        return self.settings().claim_minutes

    def cap(self) -> int:
        return sessions_cap(self.settings())

    def max_sessions(self) -> int:
        return self.settings().max_sessions

    def retry(self) -> dt.timedelta:
        return dt.timedelta(hours=self.settings().retry_hours)


@dataclass(frozen=True, slots=True)
class Opened:
    """The tick once its sessions are listed: whose credential, which sessions, and what it says of the waiting"""

    token: Token | None
    kind: CredentialKind
    result: LastResult | None
    sessions: tuple[Session, ...]
    waiting: tuple[Waiting, ...]
    step: RunningStep

    def ends(self, action: Action, reason: str, running: Running | None = None, dead: Dead | None = None) -> Ended:
        """An end before the tick settled by the config"""
        facts = TickFacts(self.kind, dead=dead)
        return Ended(TickDecision(action, reason, facts, running), self.waiting)

    def holds(self, found: Holding) -> Ended:
        return self.ends(found.action, found.reason, found.running)


def open_tick(ports: Ports, given: Given) -> Opened | Ended:
    """Steps 1 to 5: the checkout, Claude's credential, the sessions listed and the waiting ones attended"""
    ports.checkout.check()
    found = None
    if ports.credential is not None:
        with ports.timed("token"):
            found = ports.credential()
    if found is not None and found.refused is not None:
        login = ClaudeAuth(found.refused.reason, token=found.refused.path, remedy=found.refused.fix)
        return Ended(refused_login(login, TickFacts(found.kind)))
    token = None if found is None else found.token
    kind = CredentialKind.LOGIN if found is None else found.kind
    if isinstance(token, ApiKey) and ports.settings().mode is Mode.INTERACTIVE:  # S-100-8
        return Ended(refused_login(headless_only(token), TickFacts(CredentialKind.API_KEY, headless=False)))
    result = ports.files.last_result()
    ports.files.keep_cli()
    listed = ports.sessions.listed()
    waiting = ports.sessions.attend(listed)
    gone = {w.session for w in waiting if w.stopped}
    step = RunningStep(
        ports.machine,
        ports.launches,
        ports.hands,
        ports.claims,
        Lease(ports.settings),
        WalkPast(given.dry_run and given.walk),
        given.now,
        given.dry_run,
    )
    return Opened(token, kind, result, tuple(s for s in listed if s.id not in gone), waiting, step)


def refused_login(login: ClaudeAuth, facts: TickFacts) -> TickDecision:
    return TickDecision(Action.CLAUDE_AUTH, login.reason(), facts, checks=Checks(login=login))


@dataclass(frozen=True, slots=True)
class Found:
    """What stands before the tick's reads: stall, a stalled session not stopped yet; host_later, the host's own
    pauses still to read; the pre-check, None where the gate runs none; the hold; current: origin's head is known"""

    stall: Holding | None
    host_later: bool
    precheck: Prechecked | None
    hold: Hold
    current: bool


def before_reads(ports: Ports, given: Given, opened: Opened) -> Found | Ended:
    """Steps 6 to 11: the bucket's pause before any GitHub read (S-114-9), save the renewal of a working session's
    claims (D-238), a session running alone, the host's own pauses, the pre-check and the hold"""
    host, step = ports.pauses.host, opened.step
    early = None if host is None else host.bucket()
    if early is not None:
        renew_paused(step, opened.sessions)
        return paused_early(ports, given, opened, early)
    stall = alone(step, opened.sessions)
    if stall is not None and stall.action is Action.RUNNING and step.past.stops(stall):
        return opened.holds(stall)
    later = host is not None and waits_for_end(ports, opened, stall)
    if host is not None and not later and (reason := host.preflight()) is not None:
        return paused_early(ports, given, opened, reason)
    pre, current = None, False
    if ports.precheck is not None:
        with ports.timed("precheck"):
            pre = ports.precheck(opened.sessions, given.walk, given.sweep)
        current = pre.settle(ports.checkout.origin)
    if pre is None or pre.runs:
        hold = ports.github.hold()
        pre = None if pre is None else pre.holding(hold.issues, ports.keep_precheck)  # S-103-7
    else:
        hold = Hold(pre.kept.hold)
        ports.keep_precheck(pre.kept)
    if hold.on:
        if pre is not None:
            pre.held(ports.keep_precheck)
        live = [f"claude stop {s.id}" for s in opened.sessions if s.running or s.blocked]
        still = f"; still open: {', '.join(live)}" if live else ""
        return opened.ends(Action.HELD, f"{hold.reason}: no session starts{still}")
    return Found(stall, later, pre, hold, current)


def waits_for_end(ports: Ports, opened: Opened, stall: Holding | None) -> bool:
    """#2492: whether the host's own pauses are read only after the sessions are settled: above max_sessions 1,
    with a stalled session to stop, or with the last one's result not recorded yet (spec 048)"""
    launches = ports.launches.load()
    if launches is None:
        return stall is not None
    return launches.live is not None or stall is not None or new_result(ports, opened, launches.newest) is not None


def new_result(ports: Ports, opened: Opened, last: Launch) -> LastResult | None:
    if opened.result is not None and opened.result.session == last.session:
        return None
    return ports.sessions.ended_with_result(last, opened.sessions)


def paused_early(ports: Ports, given: Given, opened: Opened, reason: str) -> Ended:
    """S-116-14: above max_sessions 1 it names the live sessions, and stops none"""
    cap = opened.step.lease.cap()
    if cap == 1:
        return opened.ends(Action.PAUSED, reason)
    runs = ports.machine.count(ports.launches.load(), opened.sessions, cap)
    first = ports.machine.running(runs.own[0]) if runs.own else None
    return opened.ends(Action.PAUSED, naming(reason, runs, given.now, paused=True), first)
