"""#2499 (D-157): at max_sessions 1 a tick whose gate session still runs decides RUNNING from
gate.json and the process before the pre-check, so it reads no pre-check and no hold, and mints
no token unless a claim renewal is due (S-102-9), which reads the claims with the tick's read
token before writing them; a stalled session still goes through the hold check; and the first
tick after the session ended runs the change check. A fake forge counts the pre-check's reads,
each behind the tick's TickReads as gh_precheck reads them, the claims hub is made behind the
same TickReads as the CLI's _gate_claims makes it, and a settle counts the token mints"""

import datetime as dt
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from typing import Any

from shipmill.agents import AgentsConfig
from shipmill.claims import Claim, ClaimNumber, ClaimsHub, Holder, Until
from shipmill.gate import RECORD, Action, Claimed, Decision, Every, Launch, Prechecker, Process, gate, save_launch
from shipmill.gate import state_dir as gate_state
from shipmill.gitrepo import Git
from shipmill.tick_read import Reader, ReadsAs, TickReads
from shipmill.walk import End

from .test_claims import FakeHub
from .test_gate import NO_PRUNE, FakeClaude, FakeNotifier, checkout, host
from .test_gate_claims import EARLIER, claimed, headless, replace_claims, tip, until
from .test_gate_ended_hands import ENDS, logged
from .test_gate_headless import PID, STARTED
from .test_gate_precheck import WORKFLOW, Forge, Holds, at
from .test_gate_walk import NOW, ONE, REPO, Source

__all__ = ["checkout"]  # the fixture, imported for the tests below

MINE = Holder(f"gate {EARLIER}")
STALLS = replace(headless(), stall_minutes=30)  # a log silent 30 minutes is STALLED (spec 048)


def never(pid: int) -> bool:
    raise AssertionError("a held repo's session is left to a person (D-15)")


@dataclass
class Mints:
    """The tick's token mints: settle runs once a tick, at its first GitHub read"""

    count: int = 0
    reads: list[TickReads] = field(default_factory=list)

    def settle(self) -> tuple[ReadsAs, str | None]:
        self.count += 1
        return ReadsAs(Reader.APP), "ghs_tick"

    def tick(self) -> TickReads:
        found = TickReads(self.settle, {})
        self.reads.append(found)
        return found


def tick(
    git: Git,
    source: Source,
    forge: Forge,
    now: dt.datetime,
    holds: Holds,
    mints: Mints,
    hub: FakeHub,
    running: bool,
    agents: AgentsConfig | None = None,
    stop: Callable[[int], bool] | None = None,
    **seams: Any,
) -> Decision:
    reads = mints.tick()

    def transport(path: str, etag: str | None) -> tuple[int, str | None, str]:
        reads.env()  # as gh_precheck does: the first read mints the tick's token
        return forge(path, etag)

    def claims() -> ClaimsHub:
        reads.env()  # as _gate_claims makes it, GhCli(top, env=reads_env()): the first read mints
        return hub

    decision, _, _, _ = gate(
        git,
        REPO,
        lambda: agents or headless(),
        FakeClaude(),
        lambda _: source,
        now,
        holds,
        FakeNotifier(),
        NO_PRUNE,
        login=host,
        started=lambda pid: STARTED if running else None,
        new_session=lambda: ONE,
        precheck=Prechecker(transport, Every(15), lambda: (WORKFLOW,), lambda: "main"),
        claims=claims,
        stop=stop,
        **seams,
    )
    return decision


def launched(git: Git, claims_until: int) -> None:
    """gate.json as the first tick's launch left it: a headless session of the gate, launched at
    NOW, the tick whose change check set checked, with its claim on #842, and no live key"""
    last = Launch("f", str(EARLIER), NOW, Process(PID, STARTED), item="NEW #842")
    save_launch(gate_state(git) / RECORD, replace_claims(last, Claimed(MINE, (842,), until(claims_until).value)))


def started_at_now(git: Git, source: Source, forge: Forge, holds: Holds, hub: FakeHub) -> None:
    """The first tick, at NOW: it runs the change check and keeps the pre-check's reads"""
    tick(git, source, forge, NOW, holds, Mints(), hub, running=False)
    assert source.reads[0] == "changes"
    source.reads.clear()
    forge.requests.clear()
    holds.calls = 0


def test_s103_31_a_running_tick_at_max_sessions_1_makes_no_github_request_and_mints_no_token(checkout: Git) -> None:
    source, forge, holds, mints, hub = Source(), Forge(), Holds(), Mints(), FakeHub()
    started_at_now(checkout, source, forge, holds, hub)
    claimed(hub, 842, MINE, minutes=50)
    launched(checkout, 50)
    forge.head = "h2"  # a move the pre-check would see
    decision = tick(checkout, source, forge, at(20), holds, mints, hub, running=True)
    assert decision.action is Action.RUNNING and decision.reason.startswith(f"session {EARLIER} on NEW #842")
    assert (forge.requests, holds.calls, source.reads, hub.calls, mints.count) == ([], 0, [], [], 0)


def test_s103_32_a_running_tick_with_a_claim_due_mints_the_read_token_and_renews_it(checkout: Git) -> None:
    source, forge, holds, mints, hub = Source(), Forge(), Holds(), Mints(), FakeHub()
    started_at_now(checkout, source, forge, holds, hub)
    claimed(hub, 842, MINE, minutes=20)  # under half of claim_minutes (60) away
    launched(checkout, 20)
    decision = tick(checkout, source, forge, at(5), holds, mints, hub, running=True)
    assert decision.action is Action.RUNNING
    assert tip(hub, 842)[0] == Claim(ClaimNumber(842), MINE, Until.at(at(65)))
    # the claims read with the tick's read token, minted once, before the renewal writes them
    assert hub.calls[0] == "matching-refs" and "update" in hub.calls and mints.count == 1
    assert (forge.requests, holds.calls, source.reads) == ([], 0, [])


def test_a_held_repo_with_its_session_stalled_still_reads_held_and_stops_nothing(checkout: Git) -> None:
    """D-157 leaves a stalled session to the hold check, as before it: D-15 leaves a held repo's
    session to a person, so the tick reads HELD from the hold its last change check kept"""
    source, forge, holds, hub = Source(), Forge(), Holds(["#9 freeze"]), FakeHub()
    assert tick(checkout, source, forge, NOW, holds, Mints(), hub, running=False, agents=STALLS).action is Action.HELD
    launched(checkout, 50)
    decision = tick(checkout, source, forge, at(40), holds, Mints(), hub, running=True, agents=STALLS, stop=never)
    assert decision.action is Action.HELD and decision.reason.startswith("held by shipmill-hold #9")


def test_an_unheld_repo_with_its_session_stalled_stops_it_after_the_pre_check(checkout: Git) -> None:
    source, forge, holds, hub, stopped = Source(), Forge(), Holds(), FakeHub(), list[int]()

    def stop(pid: int) -> bool:
        stopped.append(pid)
        return True

    started_at_now(checkout, source, forge, holds, hub)
    launched(checkout, 50)
    decision = tick(checkout, source, forge, at(40), holds, Mints(), hub, running=True, agents=STALLS, stop=stop)
    assert (decision.action, stopped, holds.calls) == (Action.STALLED, [PID], 0)
    assert forge.requests != []  # the pre-check ran, as before D-157


def test_s103_31_a_held_repo_with_its_session_running_reads_running_and_no_hold(checkout: Git) -> None:
    source, forge, holds, mints, hub = Source(), Forge(), Holds(["#9 freeze"]), Mints(), FakeHub()
    tick(checkout, source, forge, NOW, Holds(), Mints(), hub, running=False)  # no hold yet
    launched(checkout, 50)
    decision = tick(checkout, source, forge, at(5), holds, mints, hub, running=True)
    assert decision.action is Action.RUNNING and str(EARLIER) in decision.reason
    assert (holds.calls, mints.count) == (0, 0)


def test_s103_33_the_tick_after_the_session_ended_runs_the_change_check(checkout: Git) -> None:
    source, forge, holds, mints, hub = Source(), Forge(), Holds(), Mints(), FakeHub()
    started_at_now(checkout, source, forge, holds, hub)
    claimed(hub, 842, MINE, minutes=50)
    launched(checkout, 50)
    assert tick(checkout, source, forge, at(10), holds, mints, hub, running=True).action is Action.RUNNING
    logged(checkout, str(EARLIER), *ENDS[End.OK], at=at(12))
    after = Mints()
    tick(checkout, source, forge, at(20), holds, after, hub, running=False)  # every pre-check answer 304
    assert source.reads[0] == "changes" and holds.calls == 1 and after.count == 1
    source.reads.clear()
    assert tick(checkout, source, forge, at(40), holds, Mints(), hub, running=False).action is Action.QUIET
    assert source.reads == []  # once: the change check since the launch has run
