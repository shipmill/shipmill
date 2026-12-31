"""Spec 116 (#2216): the reports name every live gate session. Above max_sessions 1 tick.json and
`shipmill gate --json` carry live, `shipmill factory`'s sessions check lists each with its item, minutes, and
worktree, a LAUNCH tick's ticks.jsonl line names each session it started, and D-122 keeps every
log gate.json names. The process table is injected, so no test reads a real process"""

import dataclasses
import datetime as dt

from shipmill.domain.gate.gate_records import Action, LiveRecord, LiveRunning, Running, TickRecord
from shipmill.ops.host_checks import sessions_check
from shipmill.ops.status_report import Row
from shipmill.policy.gate_job import Gate

from .test_factory import fake_host, run_checks
from .test_gate_live_launches import MINUTE, NEWEST, OTHER
from .test_gate_walk import NOW
from .test_status_picture import GATE, JOB
from .test_status_picture import NOW as FACTORY_NOW

# the fixture, imported for the tests below: a clone with a commit, since each launch above
# max_sessions 1 adds a worktree at it (S-116-10)


# -- S-116-17: factory names each live session (`status --summary`'s gate line is dropped in #3048,
# see D-205)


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
    row = Row("AGENT_SESSION", "s1", "gate busy, started 1 min ago: shipmill acme/web", False, who="gate", doing="busy")

    check = sessions_check((row,), live_gate(NOW), NOW)

    assert check.value.startswith("3: gate busy (s1); gate session 11111111 on NEW #842, running 5 min, ")
