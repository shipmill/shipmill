"""#2493: a session's end is read from its result. A network failure the session retried on its
way to an ok result reads ok; an error result, or none, after network failures in its tail reads
network, which counts no dead session and pauses the host until GitHub answers; Claude's API
403 for an account refusal reads auth and pauses the host until one probe session, at most every
30 minutes across the host, ends ok"""

import datetime as dt
import json
import os
from pathlib import Path
from types import ModuleType

from shipmill import history
from shipmill.agents import Mode
from shipmill.domain.gate.credential import ClaudeAuth, Token
from shipmill.domain.gate.credential_pause import LOGIN
from shipmill.domain.gate.gate_records import CAUSED, Action, End, Hand, Handed
from shipmill.domain.gate.gate_session import GateSession
from shipmill.domain.gate.host_pause import Rate
from shipmill.domain.gate.item_identity import item_key
from shipmill.domain.gate.launch import Launch, Process
from shipmill.domain.gate.preflight_pause import REFUSED_EVERY, LiveNoted, Preflight, PreflightPause, PreflightReads
from shipmill.domain.gate.session_state import DEAD_STREAK, Dead, Deaths
from shipmill.github_budget import HOST
from shipmill.history import PauseLine
from shipmill.host.git import Git, state_dir
from shipmill.status import HOST_PREFLIGHT
from shipmill.store.credential_pauses import load_pause
from shipmill.store.gate_records import write
from shipmill.store.host_pause import HostSeams
from shipmill.store.launches import RECORD, load_launch
from shipmill.store.preflight_pauses import (
    EndSeams,
    github_held,
    load_preflight,
    preflight_held,
    preflight_path,
    preflight_pauses,
    probe_passed,
)
from shipmill.store.session_log import SessionLog

from .old_tick import Decision, end_step
from .test_gate import FakeClaude, checkout
from .test_gate_ends import INIT, OK
from .test_gate_outside_ends import answered, failed, used
from .test_gate_walk import INCIDENT, NOW, ONE, REPO, Source, cfg, tick
from .test_watch_gate_idle import ws

__all__ = ["checkout", "ws"]  # the fixtures, imported for the tests below

LAUNCHED = str(ONE)  # the session every headless launch here gets
PUSH = "git push -u origin fix/9-retry"
RESET = "fatal: unable to access 'https://github.com/shipmill/shipmill.git/': Recv failure: Connection reset by peer"
UNREACHABLE = (
    "fatal: unable to access 'https://github.com/shipmill/shipmill.git/': "
    "Failed to connect to github.com port 443: Network is unreachable"
)
UNRESOLVED = "fatal: unable to access 'https://github.com/shipmill/shipmill.git/': Could not resolve host: github.com"
# a real log's shape: the push failed on a reset connection, the session ran it again, and finished
RETRIED = (
    INIT,
    used("Bash", PUSH, "toolu_01"),
    failed(RESET, "toolu_01"),
    used("Bash", PUSH, "toolu_02"),
    answered("To https://github.com/shipmill/shipmill.git\n * [new branch] fix/9-retry -> fix/9-retry", "toolu_02"),
    {
        "type": "result",
        "subtype": "success",
        "is_error": False,
        "duration_ms": 412000,
        "num_turns": 38,
        "result": "Opened #12",
        "total_cost_usd": 1.11,
    },
)
STOPPED = {"type": "result", "subtype": "error_during_execution", "is_error": True}
MAX_TURNS = {"type": "result", "subtype": "error_max_turns", "is_error": True}
REFUSED_IN_TESTS = (
    "FAILED tests/test_client.py::test_fetch - ConnectionRefusedError: [Errno 61] Connection refused\n"
    "1 failed, 40 passed in 2.10s"
)
CLAUDE_UNREACHABLE = {
    "type": "result",
    "subtype": "success",
    "is_error": True,
    "result": "API Error: Connection error. (Connection reset by peer)",
}
ORG = "Your organization has disabled Claude subscription access for Claude Code"
API_403 = f'API Error: 403 {{"type":"error","error":{{"type":"permission_error","message":"{ORG}"}}}}'
FORBIDDEN = {"type": "result", "subtype": "success", "is_error": True, "api_error_status": 403, "result": API_403}


# -- the end, read from the result


PRE_PUSH = (
    "Running the pre-push hook\n"
    f"{REFUSED_IN_TESTS}\n"
    "error: failed to push some refs to 'https://github.com/shipmill/shipmill.git'"
)
# a pre-push hook's script logging through Python's default format: ERROR:<logger>:<message>,
# a line D-183's lowercase `error:` of git's own doesn't start
PRE_PUSH_LOGGED = (
    "Running the pre-push hook\n"
    "ERROR:root:fetching http://localhost:8080/health: [Errno 61] Connection refused\n"
    "error: failed to push some refs to 'https://github.com/shipmill/shipmill.git'"
)


# -- network: no dead session, and the host pauses until GitHub answers


def test_a_network_hand_drops_and_keeps_no_backoff() -> None:
    assert End.NETWORK in CAUSED
    hands = {"ISSUES VERIFY_DUE #1": Hand(GateSession("a"), NOW, ended=End.NETWORK, errors=2)}
    assert Handed(hands).settled(["ISSUES VERIFY_DUE #1"], lambda h: NOW, dt.timedelta(hours=24)) == Handed({})


def test_the_watch_and_history_read_the_network_end(ws: ModuleType) -> None:
    assert ws.End is End
    assert "network" in history.SESSION_ENDS
    PauseLine(NOW, "start", "network", HOST, "a network failure stopped session s")
    PauseLine(NOW, "start", "claude_refused", None, "Claude's API refused session s")


def ended(git: Git, *events: object, at: dt.datetime) -> None:
    """The launched session's log: these events, last written at"""
    log = SessionLog.of(state_dir(git), LAUNCHED).path
    log.parent.mkdir(parents=True, exist_ok=True)
    log.write_text("".join((e if isinstance(e, str) else json.dumps(e)) + "\n" for e in events), encoding="utf-8")
    os.utime(log, (at.timestamp(), at.timestamp()))


class Gate:
    """A headless gate whose credential pauses live in state/claude and the host's in state/host"""

    def __init__(self, git: Git, root: Path) -> None:
        self.git = git
        self.claude = FakeClaude()
        self.agents = cfg(Mode.HEADLESS)
        self.pauses = root / "state" / "shipmill" / "claude"
        self.host = root / "state" / "shipmill" / "host"
        self.logged_in = True

    def auth(self, token: Token | None) -> ClaudeAuth:
        return ClaudeAuth(None if self.logged_in else "claude auth status says not logged in")

    def tick(self, now: dt.datetime) -> Decision:
        seams = HostSeams(self.host, lambda _: Rate(True, None), lambda _: 10 * 1024**3)
        source = Source({1: [INCIDENT]}, signature="sig")
        return tick(
            self.git, source, now, self.agents, self.claude, pauses=self.pauses, auth=self.auth, host_seams=seams
        )


def test_a_network_end_pauses_the_host_and_counts_toward_no_dead_streak(checkout: Git, tmp_path: Path) -> None:
    gate = Gate(checkout, tmp_path)
    gate.tick(NOW)
    ended(checkout, INIT, used("Bash", PUSH), failed(RESET), STOPPED, at=NOW + dt.timedelta(minutes=1))
    decision = gate.tick(NOW + dt.timedelta(minutes=10))
    assert decision.action is Action.PAUSED and len(gate.claude.started) == 1
    assert decision.reason.startswith(f"network: a network failure stopped session {LAUNCHED}")
    assert HOST_PREFLIGHT.match(f"PAUSED: {decision.reason}") is not None  # status names it as #2492's
    found = load_preflight(gate.host, Preflight.NETWORK, HOST.name)
    assert found is not None and found.holds and found.session == LAUNCHED
    for round in range(DEAD_STREAK + 1):  # past DEAD_STREAK network ends in a row: never held for retry_hours
        at = NOW + dt.timedelta(days=round + 1)
        ended(checkout, INIT, used("Bash", PUSH), failed(RESET), STOPPED, at=at - dt.timedelta(minutes=5))
        lifted = load_preflight(gate.host, Preflight.NETWORK, HOST.name)
        assert lifted is not None
        write(preflight_path(gate.host, Preflight.NETWORK, HOST.name), {**lifted.record(), "lifted": at.isoformat()})
        decision = gate.tick(at)  # the pause of this session's end, lifted as GitHub's answer leaves it
        assert decision.action is Action.SESSION_DEAD and decision.work == (INCIDENT,)
        found_launch = load_launch(state_dir(checkout) / RECORD)
        assert found_launch is not None and found_launch.deaths is None


def test_two_gates_on_one_bucket_never_pause_again_from_ends_a_lift_came_after(tmp_path: Path) -> None:
    # #2493: each tick reads its gate's last end again; a lifted pause written by the other
    # gate's session must not let this stale end pause the bucket anew, or the two gates hand
    # the pause back and forth for ever while GitHub answers
    host = tmp_path / "host"
    gates = {
        repo: (tmp_path / repo, Launch(item_key(INCIDENT), session, NOW + dt.timedelta(minutes=n), Process(1, "x")))
        for n, (repo, session) in enumerate((("a/one", "sa"), ("a/two", "sb")))
    }

    def gate_tick(repo: str, now: dt.datetime) -> bool:
        """One tick of the gate of repo: the bucket's pause read first, then its last end; True when held"""
        state, last = gates[repo]
        if github_held(host, HOST, lambda: True, now, False) is not None:
            return True
        dead = Dead(last.session, None, 60, False, "", Deaths(1, last.at), end=End.NETWORK)
        seams = EndSeams(host, HOST, repo, LOGIN)
        return end_step(seams, state, last, dead, LiveNoted(), now, False) is not None

    assert gate_tick("a/one", NOW + dt.timedelta(minutes=2))  # a/one's network end pauses the bucket
    assert gate_tick("a/two", NOW + dt.timedelta(minutes=3))  # a/two's is kept out while it holds
    held = [
        gate_tick(repo, NOW + dt.timedelta(minutes=10 + 2 * n + i))
        for n in range(5)
        for i, repo in enumerate(("a/two", "a/one"))
    ]
    assert held == [False] * 10  # GitHub answers: the pause lifts and stays lifted
    found = load_preflight(host, Preflight.NETWORK, HOST.name)
    assert found is not None and not found.holds


def network_pause(at: dt.datetime) -> PreflightPause:
    return PreflightPause(
        Preflight.NETWORK, HOST.name, at, REPO, "a network failure stopped session s", "check the network", session="s"
    )


def test_a_network_pause_lifts_once_github_answers_asked_at_most_every_5_minutes(tmp_path: Path) -> None:
    write(preflight_path(tmp_path, Preflight.NETWORK, HOST.name), network_pause(NOW).record())
    asked: list[dt.datetime] = []

    def answers() -> bool:
        asked.append(NOW)
        return len(asked) > 1

    assert github_held(tmp_path, HOST, answers, NOW + dt.timedelta(minutes=2), False) is not None
    assert not asked  # not due yet
    assert github_held(tmp_path, HOST, answers, NOW + dt.timedelta(minutes=5), False) is not None  # no answer
    assert github_held(tmp_path, HOST, answers, NOW + dt.timedelta(minutes=7), False) is not None  # not due again
    assert github_held(tmp_path, HOST, answers, NOW + dt.timedelta(minutes=10), False) is None  # GitHub answered
    found = load_preflight(tmp_path, Preflight.NETWORK, HOST.name)
    assert found is not None and found.lifted == NOW + dt.timedelta(minutes=10) and len(asked) == 2
    assert preflight_pauses(tmp_path, None, HOST) == []


# -- Claude's API 403: auth, and the host pauses until one probe session passes


def test_an_api_403_reads_auth_and_pauses_the_host_with_no_credential_pause(checkout: Git, tmp_path: Path) -> None:
    gate = Gate(checkout, tmp_path)
    gate.tick(NOW)
    ended(checkout, INIT, FORBIDDEN, at=NOW + dt.timedelta(minutes=1))
    decision = gate.tick(NOW + dt.timedelta(minutes=10))
    assert decision.action is Action.PAUSED and len(gate.claude.started) == 1
    assert decision.reason.startswith(f"claude_refused: Claude's API refused session {LAUNCHED} (403)")
    assert HOST_PREFLIGHT.match(f"PAUSED: {decision.reason}") is not None
    assert load_pause(gate.pauses, LOGIN) is None  # no credential pause, which lifts only on a new token
    found = load_preflight(gate.host, Preflight.REFUSED, LOGIN)
    assert found is not None and found.holds and found.session == LAUNCHED
    assert gate.tick(NOW + dt.timedelta(minutes=20)).action is Action.PAUSED  # the auth status passes, not yet due


def test_one_probe_gate_lifts_a_refused_pause_once_its_session_passes(checkout: Git, tmp_path: Path) -> None:
    gate = Gate(checkout, tmp_path)
    gate.tick(NOW)
    ended(checkout, INIT, FORBIDDEN, at=NOW + dt.timedelta(minutes=1))
    assert gate.tick(NOW + dt.timedelta(minutes=10)).action is Action.PAUSED
    due = NOW + dt.timedelta(minutes=1) + REFUSED_EVERY
    decision = gate.tick(due)  # auth status passes: this gate probes, and launches
    assert decision.action is Action.SESSION_DEAD and len(gate.claude.started) == 2
    found = load_preflight(gate.host, Preflight.REFUSED, LOGIN)
    assert found is not None and found.holds and found.probe == REPO
    ended(checkout, INIT, FORBIDDEN, at=due + dt.timedelta(minutes=2))  # the probe met the 403 again
    assert gate.tick(due + dt.timedelta(minutes=5)).action is Action.PAUSED
    found = load_preflight(gate.host, Preflight.REFUSED, LOGIN)
    assert found is not None and found.holds and found.probe is None
    again = due + dt.timedelta(minutes=5) + REFUSED_EVERY
    assert gate.tick(again).action is Action.SESSION_DEAD and len(gate.claude.started) == 3
    ended(checkout, INIT, OK, at=again + dt.timedelta(minutes=2))  # this probe passed
    assert gate.tick(again + dt.timedelta(minutes=5)).action is not Action.PAUSED
    found = load_preflight(gate.host, Preflight.REFUSED, LOGIN)
    assert found is not None and not found.holds


def test_2668_a_probe_session_ending_ok_after_30_minutes_lifts_the_refused_pause(checkout: Git, tmp_path: Path) -> None:
    # #2668's review: the tick that records the probe's end asks claude auth status again first
    # once REFUSED_EVERY has run, and that ask must not void the probe it launched before
    gate = Gate(checkout, tmp_path)
    gate.tick(NOW)
    ended(checkout, INIT, FORBIDDEN, at=NOW + dt.timedelta(minutes=1))
    assert gate.tick(NOW + dt.timedelta(minutes=10)).action is Action.PAUSED
    due = NOW + dt.timedelta(minutes=1) + REFUSED_EVERY
    assert gate.tick(due).action is Action.SESSION_DEAD and len(gate.claude.started) == 2  # this gate probes
    ended(checkout, INIT, OK, at=due + dt.timedelta(minutes=35))  # the probe passed, 35 minutes on
    gate.tick(due + dt.timedelta(minutes=36))
    found = load_preflight(gate.host, Preflight.REFUSED, LOGIN)
    assert found is not None and not found.holds


def test_2668_a_refused_pause_names_an_ok_probe_end_as_its_lift_since_an_error_end_lifts_nothing(
    checkout: Git, tmp_path: Path
) -> None:
    # #2668's review: only an ok end lifts it (D-183), so the PAUSED line names that, not "no
    # refusal", which a probe ending error_max_turns also has
    gate = Gate(checkout, tmp_path)
    gate.tick(NOW)
    ended(checkout, INIT, FORBIDDEN, at=NOW + dt.timedelta(minutes=1))
    decision = gate.tick(NOW + dt.timedelta(minutes=10))
    assert decision.action is Action.PAUSED and "until one probe session ends ok," in decision.reason
    due = NOW + dt.timedelta(minutes=1) + REFUSED_EVERY
    assert gate.tick(due).action is Action.SESSION_DEAD and len(gate.claude.started) == 2  # this gate probes
    ended(checkout, INIT, MAX_TURNS, at=due + dt.timedelta(minutes=2))  # no refusal, and no ok end
    gate.tick(due + dt.timedelta(minutes=5))
    found = load_preflight(gate.host, Preflight.REFUSED, LOGIN)
    assert found is not None and found.holds


def test_2668_a_probe_session_ending_ok_after_another_gate_took_the_probe_lifts_the_refused_pause(
    tmp_path: Path,
) -> None:
    pause = PreflightPause(
        Preflight.REFUSED, LOGIN, NOW, "a/one", "Claude's API refused session s (403)", "ask", session="s"
    )
    write(preflight_path(tmp_path, Preflight.REFUSED, LOGIN), pause.record())
    passes = PreflightReads(lambda: None, lambda: True)
    due = NOW + REFUSED_EVERY
    assert preflight_held(tmp_path, LOGIN, passes, due, False, repo="a/one") is None  # a/one probes, and launches
    later = due + REFUSED_EVERY + dt.timedelta(minutes=1)
    assert preflight_held(tmp_path, LOGIN, passes, later, False, repo="a/two") is None  # a/two takes the probe
    ok = later + dt.timedelta(minutes=5)  # a/one's probe session, launched at due, ends ok
    assert probe_passed(tmp_path, LOGIN, "a/one", "p1", due, ok, False)
    found = load_preflight(tmp_path, Preflight.REFUSED, LOGIN)
    assert found is not None and not found.holds


def test_one_gate_on_the_host_probes_and_the_others_stay_paused(tmp_path: Path) -> None:
    pause = PreflightPause(
        Preflight.REFUSED, LOGIN, NOW, "a/one", "Claude's API refused session s (403)", "ask", session="s"
    )
    write(preflight_path(tmp_path, Preflight.REFUSED, LOGIN), pause.record())
    passes = PreflightReads(lambda: None, lambda: True)
    fails = PreflightReads(lambda: None, lambda: False)
    due = NOW + REFUSED_EVERY
    assert preflight_held(tmp_path, LOGIN, passes, due - dt.timedelta(minutes=1), False, repo="a/one") is not None
    assert preflight_held(tmp_path, LOGIN, fails, due, False, repo="a/one") is not None  # auth status fails
    assert preflight_held(tmp_path, LOGIN, passes, due, False, repo="a/two") is not None  # asked, not due again
    later = due + REFUSED_EVERY
    assert preflight_held(tmp_path, LOGIN, passes, later, False, repo="a/one") is None  # a/one probes
    assert preflight_held(tmp_path, LOGIN, passes, later, False, repo="a/two") is not None  # one probe on the host
    assert preflight_held(tmp_path, LOGIN, passes, later + dt.timedelta(minutes=1), False, repo="a/one") is None
