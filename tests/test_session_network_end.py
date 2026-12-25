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

import pytest

from shipmill import history
from shipmill.agents import Mode
from shipmill.domain.gate.credential import ClaudeAuth, Token
from shipmill.domain.gate.credential_pause import LOGIN
from shipmill.domain.gate.item_identity import item_key
from shipmill.gate import (
    DEAD_STREAK,
    RECORD,
    Action,
    Dead,
    Deaths,
    Decision,
    EndSeams,
    Launch,
    LiveNoted,
    Process,
    end_step,
    load_launch,
    session_end,
    session_log,
    state_dir,
)
from shipmill.github_budget import HOST
from shipmill.history import PauseLine
from shipmill.host.git import Git
from shipmill.host_pause import (
    REFUSED_EVERY,
    HostSeams,
    Preflight,
    PreflightPause,
    PreflightReads,
    Rate,
    github_held,
    load_preflight,
    preflight_held,
    preflight_path,
    preflight_pauses,
    probe_passed,
)
from shipmill.status import HOST_PREFLIGHT
from shipmill.store.credential_pauses import load_pause
from shipmill.walk import CAUSED, End, Hand, Handed, write

from .test_gate import FakeClaude, checkout
from .test_gate_ends import INIT, OK, SESSION, launch, logged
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


def test_a_retried_connection_reset_before_an_ok_result_reads_ok(tmp_path: Path) -> None:
    logged(tmp_path, *RETRIED)
    assert session_end(tmp_path, launch(), SESSION) is End.OK


@pytest.mark.parametrize(
    "lines",
    [
        (INIT, used("Bash", PUSH), failed(RESET), STOPPED),
        (INIT, used("Bash", "git fetch origin"), failed(UNREACHABLE), STOPPED),
        # a GitHub call answered first, so not every GitHub call failed (no_github, D-147)
        (
            INIT,
            used("Bash", "gh pr list", "g0"),
            answered("[]", "g0"),
            used("Bash", "uvx shipmill==0.304.0 gh issue view 9"),
            failed("error connecting to api.github.com"),
            MAX_TURNS,
        ),
        (INIT, used("Bash", PUSH), failed(RESET)),  # no result at all
        (INIT, CLAUDE_UNREACHABLE),  # Claude's own API call failed on the network
    ],
)
def test_an_error_result_or_none_after_network_failures_reads_network(
    tmp_path: Path, lines: tuple[object, ...]
) -> None:
    logged(tmp_path, *lines)
    assert session_end(tmp_path, launch(), SESSION) is End.NETWORK


def test_an_error_result_with_no_network_failure_or_a_stopped_session_stays_error(tmp_path: Path) -> None:
    logged(tmp_path, INIT, failed("FAILED tests/test_x.py::test_y"), STOPPED)
    assert session_end(tmp_path, launch(), SESSION) is End.ERROR
    logged(tmp_path, INIT, used("Bash", PUSH), failed(RESET), STOPPED)  # a STALLED tick stopped it: the stop is its end
    assert session_end(tmp_path, launch(stopped=NOW), SESSION) is End.ERROR


@pytest.mark.parametrize(
    "lines",
    [
        (INIT, used("Bash", "uv run pytest -q"), failed(REFUSED_IN_TESTS), MAX_TURNS),
        (INIT, failed(REFUSED_IN_TESTS), MAX_TURNS),  # a failed result whose call the tail doesn't hold
        (INIT, used("Bash", "uv run pytest -q"), failed(REFUSED_IN_TESTS)),  # no result at all
    ],
)
def test_the_projects_own_output_naming_a_network_failure_is_no_network_end(
    tmp_path: Path, lines: tuple[object, ...]
) -> None:
    # #2493 (D-183): a test run that prints a refused connection is the project's failure, not the
    # host's network; read as network, the item would be handed again without limit
    logged(tmp_path, *lines)
    assert session_end(tmp_path, launch(), SESSION) is End.ERROR


@pytest.mark.parametrize(
    ("command", "output", "end"),
    [
        ("uv run pytest -q && git push", REFUSED_IN_TESTS, End.ERROR),
        ("uv run pytest -q; git status", REFUSED_IN_TESTS, End.ERROR),
        ("cd /repo && uv run pytest -q 2>&1 | tail -5 && git add -A", REFUSED_IN_TESTS, End.ERROR),
        ("cat pytest.log; git status", REFUSED_IN_TESTS, End.ERROR),  # a filter reading a file prints the project's
        # a network call with the shell's own parts beside it is still one
        ("cd /repo && git push 2>&1 | tail -5", RESET, End.NETWORK),
        ('git push -u origin fix/9 && echo "pushed"', RESET, End.NETWORK),
        ("uvx shipmill==0.307.0 gh pr view 9 | jq .state", REFUSED_IN_TESTS, End.NETWORK),
    ],
)
def test_2668_a_chained_test_run_with_git_reads_error_not_network(
    tmp_path: Path, command: str, output: str, end: End
) -> None:
    # #2668's review: a Bash call that chains a test run with a git call answers with the test
    # run's output, so its refused connection is the project's, never the network's; a GitHub
    # call answered first, so not every GitHub call failed (no_github, D-147)
    listed = (used("Bash", "gh pr list", "g0"), answered("[]", "g0"))
    logged(tmp_path, INIT, *listed, used("Bash", command), failed(output), MAX_TURNS)
    assert session_end(tmp_path, launch(), SESSION) is end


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


@pytest.mark.parametrize(
    ("command", "output"),
    [
        ('git commit -m "Fix the retry"', REFUSED_IN_TESTS),  # a pre-commit hook's test run
        ("git push -u origin fix/9", PRE_PUSH),  # a pre-push hook's test run
        ("git push -u origin fix/9", PRE_PUSH_LOGGED),  # a pre-push hook's script logging
        ("git -c core.hooksPath=.githooks commit -am wip", REFUSED_IN_TESTS),
        ("git bisect run uv run pytest -q", REFUSED_IN_TESTS),
    ],
)
def test_2668_a_hooks_or_test_runs_output_inside_a_git_call_reads_error_not_network(
    tmp_path: Path, command: str, output: str
) -> None:
    # #2668's review: a local git call, or a push's hook, prints the project's own output, which
    # D-183 reads as the project's; read as network, the item would be handed again without limit
    listed = (used("Bash", "gh pr list", "g0"), answered("[]", "g0"))
    logged(tmp_path, INIT, *listed, used("Bash", command), failed(output), MAX_TURNS)
    assert session_end(tmp_path, launch(), SESSION) is End.ERROR


@pytest.mark.parametrize(
    ("command", "output"),
    [
        ("git push -u origin fix/9", UNRESOLVED),
        ("git fetch origin", UNRESOLVED),
        ("git -C /some/dir fetch origin", UNRESOLVED),
        ("git --git-dir /some/dir/.git -c http.lowSpeedTime=5 pull --rebase", UNREACHABLE),
        ("git ls-remote origin main", "ssh: connect to host github.com port 22: Connection timed out"),
        ("git remote update", UNRESOLVED),
    ],
)
def test_2668_a_git_remote_call_failing_on_gits_own_network_error_reads_network(
    tmp_path: Path, command: str, output: str
) -> None:
    listed = (used("Bash", "gh pr list", "g0"), answered("[]", "g0"))
    logged(tmp_path, INIT, *listed, used("Bash", command), failed(output), MAX_TURNS)
    assert session_end(tmp_path, launch(), SESSION) is End.NETWORK


def test_2668_a_push_that_failed_on_the_network_then_went_through_reads_error(tmp_path: Path) -> None:
    # #2668's review: the network let the retried push through, so it never stopped the session
    retried = (used("Bash", PUSH, "toolu_02"), answered("To https://github.com/shipmill/shipmill.git", "toolu_02"))
    logged(tmp_path, INIT, used("Bash", PUSH, "toolu_01"), failed(RESET, "toolu_01"), *retried, MAX_TURNS)
    assert session_end(tmp_path, launch(), SESSION) is End.ERROR


@pytest.mark.parametrize(
    "lines",
    [
        (INIT, FORBIDDEN),
        (INIT, {**FORBIDDEN, "api_error_status": None}),  # its text alone
        (INIT, f"{API_403}\n"),  # on Claude Code's stderr
    ],
)
def test_claudes_api_403_for_the_organization_reads_auth(tmp_path: Path, lines: tuple[object, ...]) -> None:
    logged(tmp_path, *lines)
    assert session_end(tmp_path, launch(), SESSION) is End.AUTH


def test_githubs_403_in_a_tool_result_is_no_auth_end(tmp_path: Path) -> None:
    logged(tmp_path, INIT, failed("HTTP 403: Resource not accessible by integration"), OK)
    assert session_end(tmp_path, launch(), SESSION) is End.OK


# -- network: no dead session, and the host pauses until GitHub answers


def test_a_network_hand_drops_and_keeps_no_backoff() -> None:
    assert End.NETWORK in CAUSED
    hands = {"ISSUES VERIFY_DUE #1": Hand("a", NOW, ended=End.NETWORK, errors=2)}
    assert Handed(hands).settled(["ISSUES VERIFY_DUE #1"], lambda h: NOW, dt.timedelta(hours=24)) == Handed({})


def test_the_watch_and_history_read_the_network_end(ws: ModuleType) -> None:
    assert ws.End is End
    assert "network" in history.SESSION_ENDS
    PauseLine(NOW, "start", "network", HOST, "a network failure stopped session s")
    PauseLine(NOW, "start", "claude_refused", None, "Claude's API refused session s")


def ended(git: Git, *events: object, at: dt.datetime) -> None:
    """The launched session's log: these events, last written at"""
    log = session_log(state_dir(git), LAUNCHED)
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
