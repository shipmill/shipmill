"""#2493: a session's end is read from its result. A network failure the session retried on its
way to an ok result reads ok; an error result, or none, after network failures in its tail reads
network, which counts no dead session and pauses the host until GitHub answers; Claude's API
403 for an account refusal reads auth and pauses the host until one probe session, at most every
30 minutes across the host, ends ok"""

import datetime as dt
from pathlib import Path
from types import ModuleType

from shipmill import history
from shipmill.domain.gate.credential_pause import LOGIN
from shipmill.domain.gate.gate_records import CAUSED, End, Hand, Handed
from shipmill.domain.gate.gate_session import GateSession
from shipmill.domain.gate.item_identity import item_key
from shipmill.domain.gate.launch import Launch, Process
from shipmill.domain.gate.preflight_pause import REFUSED_EVERY, Preflight, PreflightPause
from shipmill.github_budget import HOST
from shipmill.history import PauseLine
from shipmill.store.gate_records import write
from shipmill.store.preflight_pauses import (
    EndSeams,
    github_held,
    load_preflight,
    preflight_held,
    preflight_path,
    preflight_pauses,
    probe_passed,
)

from .test_gate_walk import INCIDENT, NOW, REPO
from .test_watch_gate_idle import ws
from .tick_parts import ends_hold

__all__ = ["ws"]  # the fixtures, imported for the tests below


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
        seams = EndSeams(host, HOST, repo, LOGIN)
        return ends_hold(seams, state, last, End.NETWORK, now) is not None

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


def test_2668_a_probe_session_ending_ok_after_another_gate_took_the_probe_lifts_the_refused_pause(
    tmp_path: Path,
) -> None:
    pause = PreflightPause(
        Preflight.REFUSED, LOGIN, NOW, "a/one", "Claude's API refused session s (403)", "ask", session="s"
    )
    write(preflight_path(tmp_path, Preflight.REFUSED, LOGIN), pause.record())
    due = NOW + REFUSED_EVERY
    assert preflight_held(tmp_path, LOGIN, lambda: True, due, False, repo="a/one") is None  # a/one probes, and launches
    later = due + REFUSED_EVERY + dt.timedelta(minutes=1)
    assert preflight_held(tmp_path, LOGIN, lambda: True, later, False, repo="a/two") is None  # a/two takes the probe
    ok = later + dt.timedelta(minutes=5)  # a/one's probe session, launched at due, ends ok
    assert probe_passed(tmp_path, LOGIN, "a/one", "p1", due, ok, False)
    found = load_preflight(tmp_path, Preflight.REFUSED, LOGIN)
    assert found is not None and not found.holds


def test_one_gate_on_the_host_probes_and_the_others_stay_paused(tmp_path: Path) -> None:
    pause = PreflightPause(
        Preflight.REFUSED, LOGIN, NOW, "a/one", "Claude's API refused session s (403)", "ask", session="s"
    )
    write(preflight_path(tmp_path, Preflight.REFUSED, LOGIN), pause.record())
    due = NOW + REFUSED_EVERY
    assert preflight_held(tmp_path, LOGIN, lambda: True, due - dt.timedelta(minutes=1), False, repo="a/one") is not None
    assert preflight_held(tmp_path, LOGIN, lambda: False, due, False, repo="a/one") is not None  # auth status fails
    assert preflight_held(tmp_path, LOGIN, lambda: True, due, False, repo="a/two") is not None  # asked, not due again
    later = due + REFUSED_EVERY
    assert preflight_held(tmp_path, LOGIN, lambda: True, later, False, repo="a/one") is None  # a/one probes
    assert (
        preflight_held(tmp_path, LOGIN, lambda: True, later, False, repo="a/two") is not None
    )  # one probe on the host
    assert preflight_held(tmp_path, LOGIN, lambda: True, later + dt.timedelta(minutes=1), False, repo="a/one") is None
