"""Spec 116 (#2216): the reports name every live gate session. Above max_sessions 1 tick.json and
`shipmill gate --json` carry live, `shipmill status --summary` names each session and how many of
max_sessions run, `shipmill factory`'s sessions check lists each with its item, minutes, and
worktree, a LAUNCH tick's ticks.jsonl line names each session it started, and D-122 keeps every
log gate.json names. The process table is injected, so no test reads a real process"""

import dataclasses
import datetime as dt
import json
import os
from pathlib import Path
from typing import Any

import pytest

from shipmill import history as journal
from shipmill.agents import AgentsConfig, Mode
from shipmill.errors import ReleaseError
from shipmill.gate import (
    LIVE,
    MAX_SESSIONS,
    RECORD,
    SESSIONS,
    TICK,
    Action,
    Launches,
    LiveRecord,
    LiveRunning,
    Running,
    TickRecord,
    load_tick,
    save_launches,
    session_log,
    tick_record,
)
from shipmill.gate import state_dir as state_of
from shipmill.gitrepo import Git
from shipmill.status import Gate, Row, sessions_check
from shipmill.status_summary import read_gate_state

from .test_factory import fake_host, run_checks
from .test_gate_live_launches import MINUTE, NEWEST, OTHER, launch, logged, running
from .test_gate_max_sessions import FIRST, NEW_ONE, NEW_SIX, NEW_TWO, SECOND, ids, tick
from .test_gate_walk import NEEDS_PR, NOW, Source, cfg
from .test_sandbox_launch import checkout
from .test_status_picture import GATE, JOB
from .test_status_picture import NOW as FACTORY_NOW

# the fixture, imported for the tests below: a clone with a commit, since each launch above
# max_sessions 1 adds a worktree at it (S-116-10)
__all__ = ["checkout"]

DAY = dt.timedelta(days=1)


def headless(max_sessions: int) -> AgentsConfig:
    """[agents] in headless mode; stall_minutes 0, so an old log never stops a session here"""
    return cfg(Mode.HEADLESS, max_sessions=max_sessions, stall_minutes=0)


def tick_json(git: Git) -> dict[str, Any]:
    found = json.loads((state_of(git) / TICK).read_text(encoding="utf-8"))
    assert isinstance(found, dict)
    return found


def two_live(git: Git, tree: Path | None) -> None:
    """gate.json above max_sessions 1: NEWEST on NEW #842, launched after OTHER on NEW #900,
    whose worktree is tree"""
    newest = dataclasses.replace(launch(NEWEST, "NEW #842", worktree=git.root.absolute()), at=NOW - 5 * MINUTE)
    save_launches(state_of(git) / RECORD, Launches(newest, (launch(OTHER, "NEW #900", worktree=tree),)))


# -- S-116-16: tick.json and `shipmill gate --json` carry live; running names the newest


def test_s116_16_tick_json_and_gate_json_carry_live_with_each_sessions_item_minutes_log_and_worktree(
    checkout: Git,
) -> None:
    tree = checkout.root.absolute()
    two_live(checkout, tree)
    logged(checkout, NEWEST, at=NOW - 2 * MINUTE)  # OTHER has no log: its log grew at its launch

    decision, launched = tick(checkout, Source({6: [NEEDS_PR]}), headless(2), started=running(NEWEST, OTHER))

    assert (decision.action, launched) == (Action.RUNNING, None)  # 2 of 2: at the cap
    expected = [
        {"session": str(NEWEST), "item": "NEW #842", "minutes": 5, "log_grew": 2, "worktree": str(tree)},
        {"session": str(OTHER), "item": "NEW #900", "minutes": 20, "log_grew": 20, "worktree": str(tree)},
    ]
    written = tick_json(checkout)
    assert written[LIVE] == expected and written[MAX_SESSIONS] == 2
    assert written["running"] == {k: v for k, v in expected[0].items() if k != "worktree"}  # the newest
    printed = tick_record(decision, launched, (), (), False)
    assert printed[LIVE] == expected and printed[MAX_SESSIONS] == 2 and printed["running"] == written["running"]
    found = load_tick(state_of(checkout) / TICK)
    assert found is not None and found.live == decision.live  # reads back as written


def test_s116_16_a_launch_beside_a_live_session_lists_both_the_new_one_first(checkout: Git) -> None:
    root = checkout.root.absolute()
    save_launches(state_of(checkout) / RECORD, Launches(launch(NEWEST, "NEW #842", worktree=root), ()))

    decision, launched = tick(checkout, Source({6: [NEEDS_PR]}), headless(2), started=running(NEWEST))

    assert (decision.action, launched) == (Action.LAUNCH, str(FIRST))
    tree = root / ".claude" / "worktrees" / f"gate-{FIRST}"
    live = tick_json(checkout)[LIVE]
    assert [(s["session"], s["minutes"], s["worktree"]) for s in live] == [
        (str(FIRST), 0, str(tree)),
        (str(NEWEST), 20, str(root)),
    ]
    assert tick_json(checkout)["running"] is None  # a LAUNCH waits on no session, as spec 048 says


def test_s116_16_a_live_session_without_a_worktree_serializes_with_null(checkout: Git) -> None:
    two_live(checkout, None)  # OTHER started in the gate's checkout, as at max_sessions 1

    tick(checkout, Source({6: [NEEDS_PR]}), headless(2), started=running(NEWEST, OTHER))

    assert [s["worktree"] for s in tick_json(checkout)[LIVE]] == [str(checkout.root.absolute()), None]
    found = load_tick(state_of(checkout) / TICK)
    assert found is not None and found.live is not None and found.live.sessions[1].worktree is None


def test_s116_16_a_gate_at_max_sessions_1_writes_no_live_nor_max_sessions(checkout: Git) -> None:
    decision, launched = tick(
        checkout, Source({6: [NEEDS_PR]}), headless(1), started=lambda pid: "x", clock=lambda: NOW
    )

    assert decision.action is Action.LAUNCH and decision.live is None
    assert not {LIVE, MAX_SESSIONS} & set(tick_json(checkout))
    assert not {LIVE, MAX_SESSIONS} & set(tick_record(decision, launched, (), (), False))
    [line] = journal.load_ticks(state_of(checkout) / journal.TICKS)
    assert not {LIVE, MAX_SESSIONS, "launches"} & set(line.record)


@pytest.mark.parametrize(
    "change",
    [
        {LIVE: []},  # without max_sessions
        {MAX_SESSIONS: 2},  # without live
        {LIVE: [{"session": "s"}], MAX_SESSIONS: 2},
        {LIVE: [], MAX_SESSIONS: 0},
        {LIVE: "s", MAX_SESSIONS: 2},
    ],
)
def test_s116_16_tick_json_refuses_a_malformed_live(checkout: Git, change: dict[str, object]) -> None:
    tick(checkout, Source({}), headless(1), started=lambda pid: None)
    path = state_of(checkout) / TICK
    path.write_text(json.dumps(tick_json(checkout) | change), encoding="utf-8")

    with pytest.raises(ReleaseError, match="malformed"):
        load_tick(path)


# -- S-116-17: status --summary, status --json, and factory name each live session


def test_s116_17_status_summary_names_each_live_session_and_n_of_m_sessions(checkout: Git) -> None:
    two_live(checkout, checkout.root.absolute())
    tick(checkout, Source({6: [NEEDS_PR]}), headless(3), started=running(NEWEST, OTHER))

    state = read_gate_state(state_of(checkout), True, None)

    line = state.text(NOW)
    assert line.startswith("LAUNCH 0 min ago: 3 of 3 sessions: session aaaaaaaa on ")  # the new one first
    assert ", session 11111111 on NEW #842, session 22222222 on NEW #900; " in line
    record = state.record()
    assert record[LIVE] == tick_json(checkout)[LIVE] and record[MAX_SESSIONS] == 3  # status --json's gate record


def test_s116_17_with_none_live_the_gate_line_says_0_of_m(checkout: Git) -> None:
    two_live(checkout, checkout.root.absolute())

    tick(checkout, Source({}), headless(2), started=lambda pid: None)  # both ended: nothing to hand

    assert "0 of 2 sessions: no session runs; " in read_gate_state(state_of(checkout), True, None).text(NOW)


def test_s116_17_at_max_sessions_1_the_gate_line_and_record_are_as_before(checkout: Git) -> None:
    save_launches(state_of(checkout) / RECORD, Launches(launch(NEWEST, "NEW #842")))
    tick(checkout, Source({6: [NEEDS_PR]}), headless(1), started=running(NEWEST))

    state = read_gate_state(state_of(checkout), True, None)

    assert state.text(NOW).startswith("RUNNING 0 min ago: session 11111111 on NEW #842; ")
    assert not {LIVE, MAX_SESSIONS} & set(state.record())


def running_tick(at: dt.datetime, live: LiveRecord | None) -> TickRecord:
    return TickRecord(at, Action.RUNNING.value, "2 of 2 sessions running", None, None, live=live)


def live_gate(at: dt.datetime) -> Gate:
    """status's Gate with a tick.json at at naming two live sessions, the second in the checkout"""
    sessions = (
        LiveRunning(Running(str(NEWEST), "NEW #842", 5, 1), "/src/web/.claude/worktrees/gate-1"),
        LiveRunning(Running(str(OTHER), None, 20, 3), None),
    )
    return dataclasses.replace(GATE, tick=running_tick(at, LiveRecord(sessions, 2)))


def test_s116_17_factorys_sessions_check_lists_each_live_session_with_item_minutes_and_worktree() -> None:
    found = live_gate(FACTORY_NOW - 4 * MINUTE)  # the tick 4 minutes before factory runs

    [check] = [c for c in run_checks(fake_host(found, sessions=())) if c.check == "sessions"]

    assert check.ok
    assert check.value == (
        "2: gate session 11111111 on NEW #842, running 9 min, worktree /src/web/.claude/worktrees/gate-1;"
        " gate session 22222222 on item not recorded, running 24 min"
    )


def test_s116_17_the_sessions_check_keeps_the_gate_log_line_without_live() -> None:
    job = dataclasses.replace(JOB, last="RUNNING: session x on NEW #1, running 3 min")
    found = dataclasses.replace(GATE, job=job, tick=running_tick(NOW, None))

    check = sessions_check((), found, NOW)

    assert check.value == "1: gate log RUNNING: session x on NEW #1, running 3 min"


def test_s116_17_the_sessions_check_lists_claude_agents_gate_sessions_beside_the_live_ones() -> None:
    row = Row("AGENT_SESSION", "s1", "gate busy, started 1 min ago: shipmill acme/web", False)

    check = sessions_check((row,), live_gate(NOW), NOW)

    assert check.value.startswith("3: gate busy (s1); gate session 11111111 on NEW #842, running 5 min, ")


# -- S-116-18: ticks.jsonl names each session a LAUNCH started; D-122 keeps every log gate.json names


def test_s116_18_a_launch_ticks_line_names_each_session_it_started_with_its_item(checkout: Git) -> None:
    tick(
        checkout,
        Source({6: [NEW_TWO]}),
        headless(3),
        started=lambda pid: "x",
        new_session=ids(FIRST, SECOND),
        clock=lambda: NOW,
    )

    [line] = journal.load_ticks(state_of(checkout) / journal.TICKS)
    assert line.action == Action.LAUNCH.value and line.session == str(FIRST)  # the first, as before
    assert line.record["launches"] == [
        {"session": str(FIRST), "item": NEW_ONE.brief()},
        {"session": str(SECOND), "item": NEW_SIX.brief()},
    ]


def test_s116_18_d122_keeps_the_log_of_every_session_gate_json_names_live_included(checkout: Git) -> None:
    two_live(checkout, checkout.root.absolute())
    old = NOW - 40 * DAY  # past D-122's 30 days
    stray = session_log(state_of(checkout), "44444444-4444-4444-8444-444444444444")
    for session in (NEWEST, OTHER):
        logged(checkout, session, at=old)
    stray.write_text("", encoding="utf-8")
    os.utime(stray, (old.timestamp(), old.timestamp()))

    decision, _ = tick(
        checkout, Source({6: [NEEDS_PR]}), headless(2), started=running(NEWEST, OTHER), clock=lambda: NOW
    )

    assert decision.action is Action.RUNNING and decision.history_error is None
    kept = {p.name for p in (state_of(checkout) / SESSIONS).iterdir()}
    assert kept == {f"{NEWEST}.log", f"{OTHER}.log"}  # OTHER, in live, too; the stray one goes
