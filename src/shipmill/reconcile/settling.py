"""A tick between its pre-check and its state read (spec 173, slice 16): what became of every session, then the
refreshed config, whose pauses and App decide whether the state is read"""

import datetime as dt
from dataclasses import dataclass, replace
from functools import partial

from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.claim import Holder
from shipmill.domain.gate.credential import ApiKey
from shipmill.domain.gate.decision import Checks, TickDecision, TickFacts, TickWalk, WalkSaid
from shipmill.domain.gate.gate_records import Action, InFlight, LastResult, WalkRun
from shipmill.domain.gate.launch import Launch
from shipmill.domain.gate.launch_preflight import headless_only
from shipmill.domain.gate.live_sessions import LiveSessions
from shipmill.domain.gate.preflight_pause import LiveNoted
from shipmill.domain.gate.session_state import Dead
from shipmill.policy.agents import MAINTAINER, AgentsConfig, Mode
from shipmill.policy.autonomy import Levels
from shipmill.reconcile.claims import release_ended
from shipmill.reconcile.opening import Found, Opened, new_result, refused_login
from shipmill.reconcile.pausing import held_by, host_waits, note_live
from shipmill.reconcile.precheck import Prechecked
from shipmill.reconcile.ready import Launching
from shipmill.reconcile.running import (
    Holding,
    beside,
    naming,
    settle_live,
)
from shipmill.reconcile.state_read import StateRead
from shipmill.reconcile.tick_ports import Ended, Given, Identity, Ports


@dataclass(frozen=True, slots=True)
class Lived:
    """The sessions settled: last, the newest launch, None while it runs or with none; the others still live;
    running, those the tick goes on beside; dead, last's end when it died; ended, the pauses the others' ends
    wrote; result, the last session that ended with one"""

    last: Launch | None
    others: tuple[Launch, ...]
    running: LiveSessions | None
    dead: Dead | None
    ended: LiveNoted
    result: LastResult | None


def settle_sessions(ports: Ports, given: Given, opened: Opened, found: Found) -> Lived | Ended:
    """Steps 12 to 19: every launch's end, stall and claims, whether one still holds the repo, the host's pause
    when it was put off, and the QUIET of a pre-check that wants nothing"""
    step = opened.step
    launches = step.record.load()
    live = step.machine.check(() if launches is None else launches.others)
    ended = note_live(live.ended, ports.pauses)
    if launches is not None:
        live = settle_live(step, launches, live, ports.report)
    met = beside(step, launches, live, opened.sessions, found.stall)
    if isinstance(met, Holding):
        return opened.holds(met)
    last = met.last
    dead = None if last is None else ports.sessions.died(last, opened.sessions)
    if dead is not None and opened.token is not None:
        dead = replace(dead, token=opened.token.path, credential=opened.kind)
    result = opened.result
    if dead is None and last is not None and (new := new_result(ports, opened, last)) is not None:
        result = new
        ports.files.keep_result(new)
    if found.host_later and ports.pauses.host is not None and (why := ports.pauses.host.preflight()) is not None:
        return opened.ends(Action.PAUSED, naming(why, met.running, given.now, paused=True), dead=dead)
    lived = Lived(last, live.live, met.running, dead, ended, result)
    if found.precheck is not None and not found.precheck.runs:
        return quiet(ports, given, opened, found.precheck, lived)
    return lived


def quiet(ports: Ports, given: Given, opened: Opened, pre: Prechecked, lived: Lived) -> Ended:
    """S-103-1: nothing moved, so nothing else is read from GitHub. The last walk's questions limit still holds
    (S-120-7), and the hands show on what was in flight (S-138-10)"""
    live = frozenset(() if lived.running is None else (o.session for o in lived.running.own))

    def hands(flight: InFlight) -> InFlight:
        if not (flight.failing or flight.conflicting or flight.landing):
            return flight
        agents = ports.settings()
        retry = dt.timedelta(hours=agents.retry_hours)
        return flight.holding(ports.hands.load(), live, given.now, retry, agents.idle_days)

    ports.files.check_held()
    questions = ports.files.questions()
    found = pre.quiet(given.now, lived.result, questions, hands)
    said = WalkSaid(WalkRun(False, (), False, pre.run), questions)
    reason = naming(found.reason, lived.running, given.now)
    decision = TickDecision(Action.QUIET, reason, TickFacts(opened.kind), walk=TickWalk(said), in_flight=found.flight)
    return Ended(decision, opened.waiting)


@dataclass(frozen=True, slots=True)
class Settled:
    """The tick once the config it goes by is read: the rest as `Lived` left it, last without its claims once
    they were released. own: whose claims read as the gate's own"""

    agents: AgentsConfig
    facts: TickFacts
    last: Launch | None
    lived: Lived
    own: tuple[Holder, ...]
    identity: Identity | None
    maintainers: tuple[str, ...]
    read: StateRead
    levels: Levels

    @property
    def retry(self) -> dt.timedelta:
        return dt.timedelta(hours=self.agents.retry_hours)

    @property
    def headless(self) -> bool:
        return self.agents.mode is Mode.HEADLESS


def settle_config(ports: Ports, given: Given, opened: Opened, found: Found, lived: Lived) -> Settled | Ended:
    """Steps 20 to 28: the refresh, then the config read again since the refresh moves it, the ended session's
    claims and pauses, the App, and how the state is read"""
    ports.files.check_held()
    detached = ports.checkout.refresh()
    agents = ports.settings()
    if given.app_key_named and agents.app_id is None:
        raise ShipmillError(
            "--app-key names an App's key, but [agents] in .github/shipmill.toml sets no app_id",
            "set [agents] app_id in .github/shipmill.toml, or drop --app-key",
        )
    headless = agents.mode is Mode.HEADLESS
    facts = TickFacts(opened.kind, headless, detached, lived.dead)
    if isinstance(opened.token, ApiKey) and not headless:
        return Ended(refused_login(headless_only(opened.token), replace(facts, headless=False)), opened.waiting)
    last = lived.last
    own = () if last is None or last.claims is None else (last.claims.holder,)
    if not host_waits(lived.dead, lived.ended):
        last = release(ports, last)
    retry = dt.timedelta(hours=agents.retry_hours)
    reason = held_by(ports.pauses, last, lived.dead, lived.ended, retry)
    if reason is not None:
        said = naming(reason, lived.running, given.now, paused=True)
        return Ended(TickDecision(Action.PAUSED, said, facts), opened.waiting)
    identity = signed_app(ports, agents, facts)
    if isinstance(identity, TickDecision):
        return Ended(identity, opened.waiting)
    roles = ports.github.roles(agents.roles)
    branch = ports.checkout.landing(found.current)
    bot = None if identity is None else identity.login
    read = StateRead(headless, bot, roles, branch, ports.checkout.config_copy(branch))
    maintainers = tuple(str(u) for r in roles if r.name.value == MAINTAINER for u in r.users)
    levels = Levels(agents.autonomy, found.hold)
    return Settled(agents, facts, last, lived, own, identity, maintainers, read, levels)


def release(ports: Ports, last: Launch | None) -> Launch | None:
    """S-102-9: the claims of the session whose end this tick records"""
    if ports.claims is None or last is None:
        return last
    return release_ended(ports.claims, last, partial(ports.machine.end, last), ports.launches.newest, ports.report)


def signed_app(ports: Ports, agents: AgentsConfig, facts: TickFacts) -> Identity | TickDecision | None:
    """D-14: the App first, in either mode; a failure reads no state and launches nothing, and an outage pauses
    the host (#2492)"""
    if agents.app_id is None:
        return None
    try:
        return ports.github.app(agents.app_id)
    except ShipmillError as exc:
        failed = ports.github.app_failed(exc, agents.app_id)
        if failed is None:
            raise
    refusal = TickDecision(Action.GITHUB_AUTH, failed.reason(), facts, checks=Checks(github=failed))
    Launching(ports.preflights, ports.timed, bool(facts.headless), None).refused(refusal)
    return refusal
