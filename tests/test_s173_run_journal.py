"""Spec 173, slice 17: what a run of the gate adds to its history (`reconcile/journal.py`, `domain/gate/
tick_journal.py`): the tick's line, the end of each session it finds ended, and what retention keeps. `holds` names
the old whole-tick cases each test holds"""

import datetime as dt
from dataclasses import replace
from pathlib import Path

import pytest

from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.change_check import Changes, Pull
from shipmill.domain.gate.gate_records import (
    Action,
    End,
    Head,
    NotTaken,
    SessionEnd,
    TickLine,
    TickRecord,
    Unpushed,
    Wait,
    WaitFrom,
)
from shipmill.domain.gate.launch import Launches
from shipmill.domain.gate.session_state import Dead, Deaths
from shipmill.domain.gate.tick_journal import (
    SUMMARY_CUT,
    LaunchedItem,
    LogResult,
    Noted,
    noted,
    summary_of,
)
from shipmill.domain.gate.watch_row import WatchRow
from shipmill.policy.agents import Mode
from shipmill.policy.autonomy import Hold
from shipmill.reconcile.journal import journal_step

from .old_cases import holds
from .run_world import ENDED, ONE, THREE, TWO, Log, RunWorld
from .tick_world import HOUR, MINUTE, NOW, REPO, CredentialSide, config, hand, issue, launched, moved, runs, walk_of

BEGAN = NOW - HOUR
WROTE = NOW - 12 * MINUTE
SAID = LogResult("success", 1.5, False, "Done")
SHA = "a" * 40


def due(*numbers: int, cap: int = 1) -> RunWorld:
    """The tick's walk finds those new issues, each an item, so it launches"""
    world = RunWorld()
    world.tick.agents = config(max_sessions=cap)
    world.tick.state.found = Changes("sig", updated=numbers)
    world.tick.state.tiers[6] = [issue(n) for n in numbers]
    return world


def ticked(action: str = "LAUNCH", session: str | None = None, **record: object) -> TickLine:
    """A line an hour old"""
    item = None if session is None else "NEW #5"
    return TickLine(BEGAN, BEGAN + MINUTE, action, "work", session, item, record)


def log(ended: End = End.OK, said: LogResult | ValueError = SAID, *numbers: int) -> Log:
    return Log(Path("/state/sessions/s.log"), WROTE, said, ended, numbers)


def ran(*sessions: str) -> RunWorld:
    """A gate whose journal says it started those sessions an hour ago, each with a log"""
    world = RunWorld()
    for session in sessions:
        world.journal.lines.append(ticked(session=session))
        world.journal.logs[session] = log()
    return world


# -- the tick's line


@holds("test_history::test_s113_1_a_quiet", "test_history::test_s113_1_every")
def test_every_tick_adds_a_line_with_its_record_and_its_end() -> None:
    world = RunWorld()
    world.run()
    world.run(later=MINUTE)
    first, second = world.journal.entries
    assert (first.record, first.ended) == (world.files.ticks[1], ENDED)
    assert (second.record, second.ended) == (world.recorded(), ENDED + MINUTE)
    assert (first.session, first.item, first.tier, first.findings, first.cache_error) == (None, None, None, (), None)
    assert (first.rows, first.not_taken, first.states) == (None, None, None)  # it read no tier
    assert (first.launches, first.begun, first.waits) == ((), (), ())
    assert "count the states" not in world.seen


@holds(
    "test_history::test_s113_2",
    "test_gate_journal_why::test_s113_3",
    "test_gate_precheck_move::test_s138_16",
)
@pytest.mark.parametrize("mode", list(Mode))
def test_a_launchs_line_names_its_session_its_item_its_tier_and_when_it_began(mode: Mode) -> None:
    world = due(3)
    world.tick.agents = config(mode)
    report = world.run()
    [entry] = world.journal.entries
    assert (entry.session, entry.item, entry.tier) == (ONE, issue(3).brief(), 6)
    assert entry.findings == (Noted("ISSUES NEW", (3,)),)
    assert entry.launches == ()  # as at max_sessions 1
    assert (entry.begun, entry.begun[0].at) == (report.launch.begun, NOW + MINUTE)
    # only a headless session's process start is on record: the other's wait goes to the tick's end
    seconds = 60 if mode is Mode.HEADLESS else 120
    assert entry.waits == (Wait(ONE, 3, NOW, WaitFrom.SEEN, seconds),)
    assert world.seconds()["session_start"] == 1.0


@holds("test_gate_waits::test_s136_1", "test_gate_live_record::test_s116_18_a_launch")
def test_above_max_sessions_1_the_line_names_each_session_with_its_item_and_waits_in_launch_order() -> None:
    world = due(3, cap=3)
    ready = NOW - 10 * MINUTE
    world.tick.state.tiers[3] = [WatchRow("PRS_OPEN", REPO, "#8", True)]
    world.tick.state.found = Changes("sig", pulls={8: Pull(Head(SHA, "SUCCESS"), ready)}, updated=(3,))
    old = launched(THREE, minutes=90)
    world.tick.launches.kept, world.tick.machine.runs = Launches(old, ()), {THREE: runs(old)}
    world.run()
    entry = world.journal.entries[-1]
    pulls = WatchRow("PRS_OPEN", REPO, "#8", True)
    assert (entry.session, entry.item, entry.tier) == (ONE, pulls.brief(), 3)
    assert entry.launches == (LaunchedItem(ONE, pulls.brief()), LaunchedItem(TWO, issue(3).brief()))
    assert [o.session for o in entry.begun] == [ONE, TWO]
    assert entry.waits == (Wait(ONE, 8, ready, WaitFrom.UPDATED, 660), Wait(TWO, 3, NOW, WaitFrom.SEEN, 60))


@holds("test_gate_not_taken::test_ticks_jsonl")
def test_a_walks_line_keeps_its_rows_what_it_cant_take_and_the_states_tier_6_read() -> None:
    world = due(3)
    world.files.waits, world.journal.counted = NotTaken(NOW, ()), {"NEW": 2}
    world.run()
    [entry] = world.journal.entries
    assert entry.rows == (Noted("ISSUES NEW", (3,)),)
    assert (entry.not_taken, entry.states) == (world.files.waits, {"NEW": 2})
    early = due()
    early.tick.state.tiers[1] = [WatchRow("INCIDENT_OPEN", "#29", "deploy failed, see #5", True)]
    early.tick.state.found = Changes("sig", updated=(3,))
    early.journal.counted = {"NEW": 2}
    early.run()
    [entry] = early.journal.entries
    assert (entry.tier, entry.rows, entry.states) == (1, (Noted("INCIDENT_OPEN", (29,)),), None)


def test_an_unchanged_walks_line_names_the_first_item_it_found_taken() -> None:
    world = due(3)
    world.run()
    world.tick.hands.kept = walk_of(world.tick).handed
    assert world.run(walk=True).decision.action is Action.UNCHANGED
    entry = world.journal.entries[-1]
    assert (entry.session, entry.item, entry.tier) == (None, None, None)
    assert entry.findings == (Noted("ISSUES NEW", (3,)),)
    assert (entry.launches, entry.begun, entry.waits) == ((), (), ())


def test_why_the_item_cache_kept_no_list_is_on_the_line() -> None:
    world = due(3)
    world.tick.lists()
    world.tick.github.unkept = "the disk is full"
    world.run()
    assert world.journal.entries[-1].cache_error == "the disk is full"


def test_a_row_is_kept_as_its_kind_and_numbers_and_never_its_text() -> None:
    rows = [
        WatchRow("ISSUES", REPO, "NEW #12 #14 #9", True),
        WatchRow("INCIDENT_OPEN", "#29", "deploy failed, see #5", True),
        WatchRow("PRS_OPEN", REPO, "#8 #9", True),
        WatchRow("CI_RED", REPO, "#7 failed", True),
    ]
    assert [one.numbers for one in noted(rows)] == [(12, 14, 9), (29,), (8, 9), ()]


# -- the end of each session


@holds("test_history_session_did::", "test_gate_journal_gaps::test_s173_24_a_sessions")
def test_a_sessions_end_is_read_once_from_its_log_and_counted_from_its_own_start() -> None:
    world = ran(ONE)
    start = BEGAN + 5 * MINUTE
    world.journal.lines = [replace(ticked(session=ONE), starts={ONE: start})]
    world.journal.logs[ONE] = log(End.OK, LogResult("success", 2.5, False, "\n## Commented on #12\nmore"), 12)
    assert world.run().history_error is None
    seconds = int((WROTE - start).total_seconds())
    assert world.journal.ended == {
        ONE: SessionEnd(ONE, "NEW #5", start, WROTE, seconds, "success", 2.5, "ok", False, "Commented on #12", (12,))
    }
    assert world.journal.asked == [("log", ONE, start)]
    world.run()
    assert len(world.journal.asked) == 1


def test_a_session_whose_line_has_no_start_is_counted_from_its_tick() -> None:
    world = ran(ONE)
    world.run()
    found = world.journal.ended[ONE]
    assert (found.launched, found.seconds) == (BEGAN, 48 * 60)
    assert world.journal.asked == [("log", ONE, BEGAN)]


def test_a_session_with_no_log_has_an_end_that_says_nothing_of_it() -> None:
    world = ran(ONE)
    world.journal.lines = [replace(ticked(session=ONE), starts={ONE: BEGAN + MINUTE})]
    del world.journal.logs[ONE]
    world.run()
    assert world.journal.ended == {ONE: SessionEnd(ONE, "NEW #5", BEGAN + MINUTE, None, None, None, None)}
    assert world.journal.asked == [("log", ONE, BEGAN + MINUTE)]


@holds("test_gate_journal_gaps::test_s173_24_a_malformed_result")
def test_a_malformed_log_is_the_history_error_alone() -> None:
    world = ran(ONE)
    world.journal.logs[ONE] = log(End.OK, ValueError("a result's result must be a string, got 5"))
    report = world.run()
    said = f"session {ONE}'s log /state/sessions/s.log is malformed: a result's result must be a string, got 5"
    assert (report.history_error, report.decision.action, report.failing) == (said, Action.QUIET, False)
    assert (world.journal.ended, world.recorded().action, world.journal.retained) == ({}, "QUIET", [])


@holds(
    "test_gate_journal_gaps::test_s173_24_a_session_a",
    "test_gate_journal_gaps::test_s173_24_a_session_gate",
)
@pytest.mark.parametrize("by", ["a STALLED tick", "gate.json", "gate.json's live"])
def test_a_session_the_gate_stopped_ended_stopped_whatever_its_log_says(by: str) -> None:
    world = ran(ONE, TWO)
    stopped = replace(launched(ONE), stopped=NOW - 10 * MINUTE)
    if by == "a STALLED tick":
        world.journal.lines += [
            ticked("STALLED", running={"session": ONE}),
            ticked("RUNNING", running={"session": TWO}),
        ]
        world.journal.lines += [ticked("STALLED", running=None), ticked("STALLED", running={"session": 5})]
    elif by == "gate.json":
        world.tick.launches.kept = Launches(stopped, (launched(TWO, pid=8),))
    else:
        world.journal.kept = lambda: Launches(launched(TWO, pid=8), (stopped,))
    report = world.run()
    assert report.history_error is None
    assert {session: end.end for session, end in world.journal.ended.items()} == {ONE: "stopped", TWO: "ok"}


def test_an_end_a_usage_limit_made_names_the_work_it_left_unpushed() -> None:
    world = ran(ONE, TWO)
    world.journal.logs[ONE] = log(End.LIMIT)
    world.journal.trees = (Unpushed("tmp/wt-a", "feat/a", SHA, 2),)
    world.run()
    assert world.journal.ended[ONE].unpushed == world.journal.trees
    assert world.journal.ended[TWO].unpushed is None
    assert [asked for asked in world.journal.asked if asked[0] == "unpushed"] == [("unpushed", BEGAN, WROTE)]


def test_a_session_still_live_or_this_ticks_own_has_no_end_yet() -> None:
    world = due(3, cap=3)
    world.tick.state.tiers[3] = [WatchRow("PRS_OPEN", REPO, "#8", True)]
    world.journal.lines = [ticked(session=THREE)]
    world.journal.going = (THREE,)
    old = launched(THREE, minutes=60)
    world.tick.launches.kept, world.tick.machine.runs = Launches(old, ()), {THREE: runs(old)}
    assert len(world.run().launch.begun) == 2
    assert world.journal.ended == {}
    world.journal.going = ()
    world.tick.state.tiers.clear()
    world.tick.machine.runs = {ONE: runs(launched(ONE))}
    world.tick.agents = config(max_sessions=4)
    world.run(later=MINUTE)
    assert set(world.journal.ended) == {ONE, TWO, THREE}


def test_at_max_sessions_1_no_process_is_asked_of_and_every_other_session_ended() -> None:
    world = due(3)
    world.journal.lines = [ticked(session=TWO)]
    world.journal.going = (TWO,)  # what no tick asks without gate.json's live list
    assert world.run().launch.chosen.session == ONE
    assert set(world.journal.ended) == {TWO}


# -- which ticks find an end


def failing(world: RunWorld) -> None:
    world.tick.checks.tested = Failed()


class Failed:
    """A self-test of the hooks that failed"""

    problem = "the hook refused nothing"
    fix = "update the plugin"
    skipped = False
    failed = True
    ok = False
    unread = False
    timed_out = False

    def reason(self) -> str:
        return "the hooks' self-test failed"

    def line(self) -> str:
        return self.reason()

    def record(self) -> dict[str, object]:
        return {"problem": self.problem, "fix": self.fix}


@holds("test_gate_journal_gaps::test_s173_24_a_tick_whose")
def test_a_tick_that_got_past_the_running_sessions_finds_the_ends_and_no_other_does() -> None:
    def settles(world: RunWorld, action: Action) -> bool:
        world.journal.lines = [ticked(session=TWO)]
        assert world.run().decision.action is action
        return set(world.journal.ended) == {TWO}

    assert settles(RunWorld(), Action.QUIET) and settles(due(3), Action.LAUNCH)
    hooks = due(3)
    failing(hooks)
    assert settles(hooks, Action.HOOKS_FAILED)
    paused = RunWorld()
    paused.tick.pauses.credentials = CredentialSide(reason="limit: a usage limit")
    assert settles(paused, Action.PAUSED)
    taken = due(3)
    taken.tick.hands.kept = replace(taken.tick.hands.kept, hands={"ISSUES NEW #3": hand()})
    assert settles(taken, Action.UNCHANGED)
    died = due(3)
    died.tick.launches.kept = Launches(launched(THREE))
    died.tick.sessions.dead = Dead(THREE, Path("/log"), 5, False, "", Deaths(1, BEGAN), end=End.ERROR)
    assert settles(died, Action.SESSION_DEAD)
    held = RunWorld()
    held.tick.github.holding = Hold(("#1 Stop the gate",))
    assert not settles(held, Action.HELD)
    busy, last = RunWorld(), launched(THREE)
    busy.tick.launches.kept, busy.tick.machine.runs = Launches(last), {THREE: runs(last)}
    assert not settles(busy, Action.RUNNING)


def test_an_error_ticks_line_is_all_it_adds() -> None:
    world = ran(ONE)
    moved(world.tick).state.broken = ShipmillError("boom")
    with pytest.raises(ShipmillError):
        world.run()
    assert len(world.journal.entries) == 1 and world.journal.ended == {}
    assert world.journal.retained == [(ENDED, set())]


# -- retention, and a history that can't be written


@holds("test_gate_live_record::test_s116_18_d122", "test_gate_journal_gaps::test_s173_24_an_old")
def test_retention_keeps_the_logs_gate_json_and_handed_json_name() -> None:
    world = RunWorld()
    world.run()
    assert world.journal.retained == [(ENDED, set())]
    world.journal.hands = (THREE,)
    world.journal.kept = lambda: Launches(launched(ONE), (launched(TWO, pid=8),))
    world.run(later=MINUTE)
    assert world.journal.retained[1:] == [(ENDED + MINUTE, {ONE, TWO, THREE})]


def test_a_history_that_cant_be_written_is_its_first_line_and_changes_nothing_else() -> None:
    world = RunWorld()
    world.journal.broken = ShipmillError("ticks.jsonl line 2 is malformed\nmore")
    report = world.run()
    assert (report.history_error, report.failing) == ("ticks.jsonl line 2 is malformed", False)
    assert world.recorded().action == "QUIET"


def test_the_step_answers_none_once_all_is_written() -> None:
    world = RunWorld()
    assert journal_step(world.journal, TickRecord(NOW, "ERROR", "boom", "fix", None), ENDED, None) is None


# -- a result's summary


@pytest.mark.parametrize(
    ("text", "summary"),
    [
        ("\n \n## Merged  #12\nmore", "Merged #12"),
        ("a\tb\x07c", "a bc"),
        ("", None),
        ("\n\n", None),
        ("w" * SUMMARY_CUT, "w" * SUMMARY_CUT),
        ("w" * (SUMMARY_CUT + 1), "w" * (SUMMARY_CUT - 1) + "…"),
    ],
)
def test_a_summary_is_the_first_line_that_shows_anything_as_plain_words(text: str, summary: str | None) -> None:
    assert summary_of(text) == summary


def test_a_log_written_before_its_session_began_ran_no_time() -> None:
    world = ran(ONE)
    world.journal.logs[ONE] = replace(log(), at=BEGAN - dt.timedelta(seconds=5))
    world.run()
    assert world.journal.ended[ONE].seconds == 0
