"""Spec 116 (#2213): a pause holds every live gate session. The end of any launch in gate.json
writes its pause, a pause holds a tick under the cap without stopping the live sessions (Q-5),
and spec 102's renewal and release run for each live session. The process table, the stop, the
rate probe, and GitHub's claim refs are injected, as in tests/test_gate_live_launches.py"""

import dataclasses
import datetime as dt
from collections.abc import Callable
from pathlib import Path

import pytest

from shipmill import history
from shipmill.agents import AgentsConfig, Mode
from shipmill.autonomy import Hold
from shipmill.domain.gate.claim import Claim, ClaimNumber
from shipmill.domain.gate.credential_pause import LOGIN
from shipmill.domain.gate.credential_pause import CredentialPause as Pause
from shipmill.domain.gate.gate_records import Action, End
from shipmill.domain.gate.host_pause import DISK_FLOOR, HostPause, Rate
from shipmill.domain.gate.launch import Claimed, Launch, Launches
from shipmill.github_budget import HOST
from shipmill.host.git import Git, state_dir
from shipmill.store.credential_pauses import load_pause, save_pause
from shipmill.store.host_pause import HostSeams, load_host_pause, save_host_pause
from shipmill.store.launches import RECORD, load_launches, save_launches

from .claims_hub import FakeHub, take
from .old_tick import Decision
from .test_gate import NO_PRUNE, FakeClaude, bg
from .test_gate_ended_hands import ENDS
from .test_gate_ends import INIT, OK
from .test_gate_headless import Reads
from .test_gate_live_launches import (
    FRESH,
    MINUTE,
    NEWEST,
    OTHER,
    Stops,
    holder,
    launch,
    logged,
    running,
    until,
)
from .test_gate_outside_ends import DISK_FULL, GH_LIMIT
from .test_gate_walk import NOW, REPO
from .test_history import launch_line
from .test_sandbox_launch import checkout
from .tick_cases import gate

# the fixture, imported for the tests below: a clone with a commit, since a launch above
# max_sessions 1 adds a worktree at it (S-116-10)
__all__ = ["checkout"]

RESET = dt.datetime(2026, 10, 27, 13, 0, tzinfo=dt.UTC)  # the rate probe's reset, an hour after NOW
WORKING = ENDS[End.OK][:1]  # a log a running session wrote: its init alone
LIMIT_ENDS = {
    End.LIMIT: ENDS[End.LIMIT],
    End.AUTH: ENDS[End.AUTH],
    End.GITHUB_LIMIT: (INIT, GH_LIMIT, OK),
    End.DISK: (INIT, DISK_FULL, OK),
}


def agents(max_sessions: int) -> AgentsConfig:
    return AgentsConfig(
        prompt="/t", prs=False, retry_hours=24, mode=Mode.HEADLESS, max_sessions=max_sessions, claim_minutes=60
    )


def on_login(session: Launch) -> Launch:
    """The launch, run with the host's login, the credential a gate with no token file uses"""
    return dataclasses.replace(session, credential=LOGIN)


@dataclasses.dataclass
class Host:
    """The host's pauses: the credentials' folder, the host's, and its rate probe and free space"""

    credentials: Path
    folder: Path
    rate: Rate | None = dataclasses.field(default_factory=lambda: Rate(False, RESET))
    free: int = DISK_FLOOR * 10

    def seams(self) -> HostSeams:
        return HostSeams(self.folder, lambda bucket: self.rate, lambda _: self.free)


@pytest.fixture
def host(tmp_path: Path) -> Host:
    return Host(tmp_path / "state" / "shipmill" / "claude", tmp_path / "state" / "shipmill" / "host")


def tick(
    git: Git,
    config: AgentsConfig,
    host: Host,
    *,
    started: Callable[[int], str | None],
    claude: FakeClaude | None = None,
    stop: Stops | None = None,
    hub: FakeHub | None = None,
    dry_run: bool = False,
) -> Decision:
    decision, _, _, _ = gate(
        git,
        REPO,
        lambda: config,
        claude or FakeClaude(),
        Reads(),
        NOW,
        Hold,
        NO_PRUNE,
        dry_run=dry_run,
        login=lambda: "amy",
        started=started,
        new_session=lambda: FRESH,
        stop=stop or Stops(),
        claims=None if hub is None else (lambda: hub),
        pauses=host.credentials,
        host_seams=host.seams(),
    )
    return decision


def two_live(git: Git, *, newest: Launch | None = None, other: Launch | None = None) -> tuple[Launch, Launch]:
    """gate.json with NEWEST as its newest launch and OTHER in live, both run with the login"""
    first = on_login(newest or launch(NEWEST, "NEW #842"))
    second = on_login(other or launch(OTHER, "NEW #900"))
    save_launches(state_dir(git) / RECORD, Launches(first, (second,)))
    return first, second


# -- S-116-13: the end of a launch in live, not the newest, writes its pause


@pytest.mark.parametrize("end", [End.LIMIT, End.AUTH])
def test_s116_13_a_limit_or_auth_end_of_a_live_launch_writes_its_credentials_pause(
    checkout: Git, host: Host, end: End
) -> None:
    two_live(checkout)
    logged(checkout, OTHER, *LIMIT_ENDS[end], at=NOW - 2 * MINUTE)
    logged(checkout, NEWEST, *WORKING, at=NOW - MINUTE)

    decision = tick(checkout, agents(3), host, started=running(NEWEST))

    found = load_pause(host.credentials, LOGIN)
    assert found is not None and (found.cause, found.session) == (end, str(OTHER))
    assert found.at == NOW - 2 * MINUTE  # when it ended: its log's last write
    assert decision.action is Action.PAUSED  # on the tick that records the end
    launches = load_launches(state_dir(checkout) / RECORD)
    assert launches is not None and launches.others == ()  # its end recorded: it left live


@pytest.mark.parametrize("end", [End.GITHUB_LIMIT, End.DISK])
def test_s116_13_a_github_limit_or_disk_end_of_a_live_launch_writes_the_hosts_or_buckets_pause(
    checkout: Git, host: Host, end: End
) -> None:
    two_live(checkout)
    logged(checkout, OTHER, *LIMIT_ENDS[end], at=NOW - 2 * MINUTE)
    logged(checkout, NEWEST, *WORKING, at=NOW - MINUTE)
    host.free = 100

    decision = tick(checkout, agents(3), host, started=running(NEWEST))

    found = load_host_pause(host.folder, end, HOST if end is End.GITHUB_LIMIT else None)
    assert found is not None and (found.cause, found.session) == (end, str(OTHER))
    assert found.bucket == (HOST if end is End.GITHUB_LIMIT else None)
    assert decision.action is Action.PAUSED
    assert load_pause(host.credentials, LOGIN) is None  # not the credential's


def test_s116_13_the_end_is_read_once_and_a_dry_run_writes_no_pause(checkout: Git, host: Host) -> None:
    two_live(checkout)
    logged(checkout, OTHER, *ENDS[End.LIMIT], at=NOW - 2 * MINUTE)
    logged(checkout, NEWEST, *WORKING, at=NOW - MINUTE)

    dry = tick(checkout, agents(3), host, started=running(NEWEST), dry_run=True)

    assert dry.action is Action.PAUSED and load_pause(host.credentials, LOGIN) is None  # it would pause
    tick(checkout, agents(3), host, started=running(NEWEST))
    written = load_pause(host.credentials, LOGIN)
    assert written is not None and written.session == str(OTHER)
    # another session's pause replaces it; the next tick, with OTHER gone from live, writes it no more
    save_pause(host.credentials, LOGIN, dataclasses.replace(written, session="another-gates-session").lifting(NOW))
    tick(checkout, agents(3), host, started=running(NEWEST))
    again = load_pause(host.credentials, LOGIN)
    assert again is not None and again.session == "another-gates-session"


def test_s116_13_an_ok_end_of_a_live_launch_writes_no_pause(checkout: Git, host: Host) -> None:
    two_live(checkout)
    logged(checkout, OTHER, *ENDS[End.OK], at=NOW - 2 * MINUTE)
    logged(checkout, NEWEST, *WORKING, at=NOW - MINUTE)

    decision = tick(checkout, agents(3), host, started=running(NEWEST))

    assert decision.action is Action.LAUNCH  # under the cap, no pause holds it (S-116-6)
    assert load_pause(host.credentials, LOGIN) is None
    assert all(load_host_pause(host.folder, e, b) is None for e, b in ((End.GITHUB_LIMIT, HOST), (End.DISK, None)))


# -- S-116-14: a pause holds a tick under the cap, names the live sessions, and stops none


def pause_of(kind: str, host: Host) -> None:
    """A pause another gate's session wrote, that holds at NOW"""
    if kind == "credential":
        save_pause(host.credentials, LOGIN, Pause(End.LIMIT, "another-gates-session", NOW, NOW + 2 * 60 * MINUTE))
    elif kind == "host":
        host.free = 100
        save_host_pause(host.folder, HostPause(End.DISK, "another-gates-session", NOW))
    else:
        save_host_pause(host.folder, HostPause(End.GITHUB_LIMIT, "another-gates-session", NOW, RESET, bucket=HOST))


@pytest.mark.parametrize("kind", ["credential", "host", "bucket"])
def test_s116_14_under_the_cap_a_pause_decides_paused_naming_the_live_sessions_and_stops_none(
    checkout: Git, host: Host, kind: str
) -> None:
    two_live(checkout)
    logged(checkout, OTHER, *WORKING, at=NOW - MINUTE)
    logged(checkout, NEWEST, *WORKING, at=NOW - MINUTE)
    pause_of(kind, host)
    claude, stop = FakeClaude(), Stops()

    decision = tick(checkout, agents(3), host, started=running(NEWEST, OTHER), claude=claude, stop=stop)

    assert decision.action is Action.PAUSED
    assert "another-gates-session" in decision.reason  # the pause
    assert decision.reason.endswith(
        f"; still running, left to end on their own: session {NEWEST} on NEW #842, running 20 min; "
        f"session {OTHER} on NEW #900, running 20 min"
    )
    assert not claude.started and stop.pids == [] and decision.stop == ()
    launches = load_launches(state_dir(checkout) / RECORD)
    assert launches is not None and [s.session for s in (launches.newest, *launches.others)] == [
        str(NEWEST),
        str(OTHER),
    ]


def test_s116_14_a_live_session_still_running_once_the_newest_ended_is_named_too(checkout: Git, host: Host) -> None:
    two_live(checkout)
    logged(checkout, OTHER, *WORKING, at=NOW - MINUTE)
    logged(checkout, NEWEST, *ENDS[End.OK], at=NOW - 2 * MINUTE)
    pause_of("credential", host)
    claude = FakeClaude()

    decision = tick(checkout, agents(2), host, started=running(OTHER), claude=claude)

    assert decision.action is Action.PAUSED and not claude.started
    assert decision.reason.endswith(f"left to end on their own: session {OTHER} on NEW #900, running 20 min")


@pytest.mark.parametrize("kind", ["credential", "host", "bucket"])
def test_s116_14_a_paused_tick_under_the_cap_closes_no_running_sessions_journal(
    checkout: Git, host: Host, kind: str
) -> None:
    """S-113-3 closes a journalled session only on a tick no session runs through: the PAUSED
    tick that leaves the live sessions running records neither one's end in sessions.jsonl"""
    two_live(checkout)
    logged(checkout, OTHER, *WORKING, at=NOW - MINUTE)
    logged(checkout, NEWEST, *WORKING, at=NOW - MINUTE)
    state = state_dir(checkout)
    for session in (OTHER, NEWEST):
        history.append(state / history.TICKS, launch_line(str(session), NOW - 20 * MINUTE))
    pause_of(kind, host)

    decision = tick(checkout, agents(3), host, started=running(NEWEST, OTHER))

    assert decision.action is Action.PAUSED and "left to end on their own" in decision.reason
    assert not (state / history.SESSIONS_JOURNAL).exists()  # both still run: no end recorded


@pytest.mark.parametrize("kind", ["credential", "host", "bucket"])
def test_s116_14_a_session_the_gate_didnt_launch_is_counted_and_named(checkout: Git, host: Host, kind: str) -> None:
    """Spec 116 counts a session `claude agents` lists that the gate didn't launch: under the cap
    the PAUSED line names it beside the gate's own, and at the cap the tick stays RUNNING"""
    save_launches(state_dir(checkout) / RECORD, Launches(on_login(launch(NEWEST, "NEW #842")), ()))
    logged(checkout, NEWEST, *WORKING, at=NOW - MINUTE)
    pause_of(kind, host)
    outside = FakeClaude([bg("x", "busy", "working")])

    under = tick(checkout, agents(3), host, started=running(NEWEST), claude=outside)

    assert under.action is Action.PAUSED and not outside.started
    assert under.reason.endswith(
        f"left to end on their own: session {NEWEST} on NEW #842, running 20 min; session x, not started by the gate"
    )
    at_cap = tick(checkout, agents(2), host, started=running(NEWEST), claude=FakeClaude([bg("x", "busy", "working")]))
    assert at_cap.action is (Action.PAUSED if kind == "bucket" else Action.RUNNING)  # the bucket reads nothing first
    if kind != "bucket":
        assert at_cap.reason.startswith("2 of 2 sessions running: ")


@pytest.mark.parametrize("kind", ["credential", "host"])
def test_s116_14_at_the_cap_a_tick_decides_running_as_before(checkout: Git, host: Host, kind: str) -> None:
    two_live(checkout)
    logged(checkout, OTHER, *WORKING, at=NOW - MINUTE)
    logged(checkout, NEWEST, *WORKING, at=NOW - MINUTE)
    pause_of(kind, host)

    decision = tick(checkout, agents(2), host, started=running(NEWEST, OTHER))

    assert decision.action is Action.RUNNING
    assert decision.running is not None and decision.running.session == str(NEWEST)


@pytest.mark.parametrize("kind", ["credential", "host", "bucket"])
def test_s116_14_at_max_sessions_1_a_pause_reads_as_before(checkout: Git, host: Host, kind: str) -> None:
    pause_of(kind, host)
    path = state_dir(checkout) / RECORD
    save_launches(path, Launches(on_login(launch(NEWEST, "NEW #842")), None))
    logged(checkout, NEWEST, *WORKING, at=NOW - MINUTE)

    decision = tick(checkout, agents(1), host, started=running(NEWEST))

    # a running session holds the tick, save the bucket's pause, which reads nothing from GitHub (S-114-9)
    assert decision.action is (Action.PAUSED if kind == "bucket" else Action.RUNNING)
    assert "left to end on their own" not in decision.reason


# -- S-116-15: each live session's claims renewed while it works, released when it ends


def test_s116_15_two_sessions_still_working_each_have_their_claims_renewed_then_each_released(
    checkout: Git, host: Host
) -> None:
    hub = FakeHub()
    for number, session in ((842, NEWEST), (900, OTHER)):
        take(hub, Claim(ClaimNumber(number), holder(session), until(20)))
    newest_claims = Claimed(holder(NEWEST), (842,), until(20).value)
    other_claims = Claimed(holder(OTHER), (900,), until(20).value)
    two_live(
        checkout,
        newest=launch(NEWEST, "NEW #842", claims=newest_claims),
        other=launch(OTHER, "NEW #900", claims=other_claims),
    )
    logged(checkout, OTHER, *WORKING, at=NOW - MINUTE)
    logged(checkout, NEWEST, *WORKING, at=NOW - MINUTE)

    first = tick(checkout, agents(2), host, started=running(NEWEST, OTHER), hub=hub)

    assert first.action is Action.RUNNING
    for number, session in ((842, NEWEST), (900, OTHER)):
        tip = Claim.parse(hub.commits[hub.refs[f"refs/shipmill/claims/{number}"]].message)
        assert tip == Claim(ClaimNumber(number), holder(session), until(60))  # renewed, each as S-102-9 says
    launches = load_launches(state_dir(checkout) / RECORD)
    assert launches is not None
    assert launches.newest.claims == dataclasses.replace(newest_claims, until=until(60).value)
    (other,) = launches.others
    assert other.claims == dataclasses.replace(other_claims, until=until(60).value)

    logged(checkout, OTHER, *ENDS[End.OK], at=NOW - MINUTE)
    second = tick(checkout, agents(2), host, started=running(NEWEST), hub=hub)  # OTHER's process is gone

    assert second.action is Action.LAUNCH  # one of two sessions live: under the cap (S-116-6)
    released = Claim.parse(hub.commits[hub.refs["refs/shipmill/claims/900"]].message)
    assert released == Claim(ClaimNumber(900), holder(OTHER), until(0))  # lapses at once
    kept = Claim.parse(hub.commits[hub.refs["refs/shipmill/claims/842"]].message)
    assert kept == Claim(ClaimNumber(842), holder(NEWEST), until(60))
    after = load_launches(state_dir(checkout) / RECORD)
    assert after is not None and [o.session for o in after.others] == [str(NEWEST)]  # OTHER left live


def test_s116_15_a_live_session_far_from_its_until_is_not_renewed_nor_on_a_dry_run(checkout: Git, host: Host) -> None:
    hub = FakeHub()
    take(hub, Claim(ClaimNumber(900), holder(OTHER), until(40)))
    hub.calls.clear()
    two_live(checkout, other=launch(OTHER, "NEW #900", claims=Claimed(holder(OTHER), (900,), until(40).value)))
    logged(checkout, OTHER, *WORKING, at=NOW - MINUTE)
    logged(checkout, NEWEST, *WORKING, at=NOW - MINUTE)

    assert tick(checkout, agents(2), host, started=running(NEWEST, OTHER), hub=hub).action is Action.RUNNING
    assert tick(checkout, agents(2), host, started=running(NEWEST, OTHER), hub=hub, dry_run=True).action is (
        Action.RUNNING
    )
    assert hub.calls == []
