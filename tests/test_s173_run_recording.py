"""Spec 173, slice 17: what a run of the gate records (`reconcile/recording.py`): tick.json, once the tick decided and
again once all ran, an error's record, and what the state folder says beside the decision. `holds` names the old
whole-tick cases each test holds"""

import datetime as dt
from dataclasses import dataclass, replace
from pathlib import Path

import pytest

from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.change_check import Changes
from shipmill.domain.gate.credential import ClaudeAuth
from shipmill.domain.gate.gate_records import (
    ERROR,
    Action,
    End,
    Failing,
    LastResult,
    LiveRecord,
    LiveRunning,
    NotTaken,
    Phases,
    PrecheckRun,
    PruneRun,
    Reader,
    ReadsAs,
    Running,
    SweepMark,
    Switch,
    Waits,
)
from shipmill.domain.gate.gate_session import GateSession, ItemLine
from shipmill.domain.gate.launch import Launches
from shipmill.domain.gate.session_state import Dead, Deaths
from shipmill.domain.gate.tick_report import TickTold
from shipmill.domain.gate.walk_records import Snapshot, SweepFailed
from shipmill.domain.items.holder import Holder
from shipmill.domain.items.state import StateName
from shipmill.policy.autonomy import Hold
from shipmill.policy.refused_key import RefusedKey
from shipmill.reconcile.recording import DRY_RUN_FIX, PhaseClock, UnreadSandbox
from shipmill.version import Version

from .old_cases import holds
from .run_world import ONE, RunWorld, Seconds, refused_in
from .tick_world import HOUR, MINUTE, NOW, State, an_issue, config, issue, launched, moved, prechecked, runs, walk_of

LOGGED_OUT = ClaudeAuth("claude is logged out")
WAITING = NotTaken(NOW, (Waits(12, StateName("NEEDS_DECISION"), Holder.MAINTAINER, None),))


def due(world: RunWorld, *numbers: int) -> RunWorld:
    """The tick's walk finds those new issues, so it launches"""
    world.tick.state.found = Changes("sig", updated=numbers)
    world.tick.state.tiers[6] = [issue(n) for n in numbers]
    return world


def unread(world: RunWorld, error: ShipmillError) -> RunWorld:
    """GitHub's state can't be read"""
    moved(world.tick).state.broken = error
    return world


class Buggy(State):
    """A state whose change check has a bug"""

    def changes(self, since: dt.datetime | None) -> Changes:
        raise KeyError("a bug")


# -- tick.json, written twice


@holds(
    "test_gate_tick::test_s048_7_a_real_tick",
    "test_gate_journal_why::test_s113_1_a_quiet_tick",
    "test_gate_precheck_move::test_s138_14_tick",
)
def test_tick_json_is_written_once_decided_and_again_with_what_ran_after() -> None:
    world = RunWorld()
    report = world.run()
    decided, done = world.files.ticks
    assert (decided.at, decided.action, decided.reason) == (NOW, "QUIET", report.decision.reason)
    assert (decided.fix, decided.failing, decided.running, decided.after) == (None, None, None, None)
    assert decided.in_flight == report.decision.in_flight
    assert decided.phases == Phases((("change_check", 1.0),))
    assert done.phases == Phases((("change_check", 1.0), ("prune", 1.0)))
    assert done.after is not None and (done.after.prune, done.after.catch_up) == (PruneRun(True), None)
    assert replace(done, phases=decided.phases, after=None) == decided
    writes = [step for step in world.seen if step in ("write tick.json", "prune", "journal the tick")]
    assert writes == ["write tick.json", "prune", "write tick.json", "journal the tick"]


@holds("test_gate_tick::test_s048_7_a_real_tick", "test_history::test_s113_1_a_dry_run")
def test_a_dry_run_reads_and_writes_no_tick_json_and_journals_nothing() -> None:
    world = RunWorld()
    world.files.broken = ShipmillError("tick.json is malformed")
    world.files.unread = UnreadSandbox("s1", refused_in("s1"))
    report = world.run(dry_run=True)
    assert report.decision.action is Action.QUIET and report.beside.sandbox_refused == refused_in("s1")
    assert (world.files.ticks, world.journal.entries, world.journal.retained) == ([], [], [])
    assert "sandbox of s1 read" not in world.seen


@holds("test_gate_tick::test_s048_8_a_malformed")
def test_a_malformed_tick_json_ends_the_run_before_it_acts_and_stays() -> None:
    world = due(RunWorld(), 3)
    world.files.broken = ShipmillError("tick.json is malformed; delete it to start over", "rm tick.json")
    with pytest.raises(ShipmillError, match="delete it to start over") as raised:
        world.run()
    assert raised.value.fix == "rm tick.json"
    assert world.seen == ["read tick.json"]


# -- an error


@holds(
    "test_gate_tick::test_s048_9_a_release_error",
    "test_history::test_s113_1_an_error",
    "test_gate_prune::test_s045_3",
)
def test_an_error_is_recorded_by_its_first_line_with_the_dry_run_as_its_fix_and_goes_on() -> None:
    world = unread(RunWorld(), ShipmillError("the state read failed: boom\nmore"))
    world.catch_up = lambda: True
    with pytest.raises(ShipmillError, match="boom"):
        world.run()
    [found] = world.files.ticks
    assert (found.at, found.action, found.reason) == (NOW, ERROR, "the state read failed: boom")
    assert (found.fix, found.failing) == (DRY_RUN_FIX, Failing(NOW, 1))
    assert found.phases is not None and [name for name, _ in found.phases.seconds] == ["change_check", "tier1"]
    [entry] = world.journal.entries
    assert (entry.record, entry.session, entry.findings, entry.rows) == (found, None, (), None)
    assert "prune" not in world.seen and "track main" not in world.seen


@holds("test_gate_tick::test_s048_9_an_error_with_a_fix", "test_gate_tick::test_s048_9_the_tick_paths")
def test_an_errors_own_fix_is_recorded() -> None:
    world = unread(RunWorld(), ShipmillError("boom", "do this"))
    with pytest.raises(ShipmillError):
        world.run()
    assert world.recorded().fix == "do this"


@holds("test_gate_tick::test_s048_9_a_dry_run")
def test_a_dry_run_that_errors_records_nothing() -> None:
    world = unread(RunWorld(), ShipmillError("boom"))
    with pytest.raises(ShipmillError):
        world.run(dry_run=True)
    assert (world.files.ticks, world.journal.entries) == ([], [])


@holds("test_gate_tick::test_s048_10")
def test_any_other_exception_goes_on_and_records_nothing() -> None:
    world = RunWorld()
    world.tick.github.source = Buggy(world.seen)
    with pytest.raises(KeyError):
        world.run()
    assert (world.files.ticks, world.journal.entries) == ([], [])


@holds(
    "test_gate_journal_gaps::test_s173_24_a_tick_that",
    "test_gate_refused::test_s052_10_an_error",
    "test_gate_reads_as::test_s093_11",
    "test_gate_reads_as::test_s093_9_a_malformed",
)
def test_an_errors_record_keeps_what_the_tick_read_before_it() -> None:
    world = unread(RunWorld(), ShipmillError("boom"))
    refused = (RefusedKey("[agents]", "plugin_update", "031", "nothing", "remove it"),)
    switched = Switch(Version.parse("1.0.0"), Version.parse("1.1.0"))
    world.told = TickTold(refused, ReadsAs(Reader.APP), PrecheckRun(("issues",), 3, 2, ("moved",)), (13,), switched)
    with pytest.raises(ShipmillError):
        world.run()
    found = world.recorded()
    assert (found.refused, found.reads_as, found.precheck) == (refused, ReadsAs(Reader.APP), world.told.precheck)
    assert found.switched == switched


# -- a run of failing ticks


@dataclass
class Probe:
    """A check before a launch, with its fix"""

    fix: str | None
    problem: str | None = "HTTP 404"
    outage: bool = False
    skipped: bool = False
    failed: bool = True
    ok: bool = False
    unread: bool = False
    timed_out: bool = False
    notices: tuple[str, ...] = ()

    def reason(self) -> str:
        return "it can't start"

    def line(self) -> str:
        return self.reason()

    def record(self) -> dict[str, object]:
        return {"problem": self.problem, "fix": self.fix}


@holds(
    "test_gate_tick::test_s048_6_a_login",
    "test_gate_tick::test_s048_7_a_failing",
    "test_gate_tick::test_s048_8_a_failing",
    "test_gate_tick::test_s048_8_a_tick_that",
)
@pytest.mark.parametrize("which", ["login", "github", "hooks"])
def test_failing_ticks_in_a_row_are_counted_from_the_first_with_each_ones_fix(which: str) -> None:
    world = due(RunWorld(), 3)
    checks = world.tick.checks
    if which == "login":
        checks.auth = ClaudeAuth("logged out", remedy="log in")
    elif which == "github":
        checks.reaches = Probe("grant it access")
    else:
        checks.tested = Probe("update the plugin")
    action = {"login": "CLAUDE_AUTH", "github": "GITHUB_AUTH", "hooks": "HOOKS_FAILED"}[which]
    fix = {"login": "log in", "github": "grant it access", "hooks": "update the plugin"}[which]
    report = world.run()
    assert (report.failing, report.fix) == (True, fix)
    assert (world.recorded().action, world.recorded().fix, world.recorded().failing) == (action, fix, Failing(NOW, 1))
    world.run(later=MINUTE)
    assert world.recorded().failing == Failing(NOW, 2)
    unread(world, ShipmillError("boom"))
    with pytest.raises(ShipmillError):
        world.run(later=2 * MINUTE)
    assert world.recorded().failing == Failing(NOW, 3)
    world.tick.github.holding = Hold(("#1 Stop the gate",))
    assert not world.run(later=3 * MINUTE).failing
    assert (world.recorded().fix, world.recorded().failing) == (None, None)
    world.tick.github.holding = Hold()
    with pytest.raises(ShipmillError):
        world.run(later=4 * MINUTE)
    assert world.recorded().failing == Failing(NOW + 4 * MINUTE, 1)


# -- what a decision's record carries


@holds(
    "test_gate_precheck::test_s103_11_tick",
    "test_gate_switch::test_2497_the_tick_records",
    "test_gate_switch::test_2497_a_tick_with",
    "test_gate_switch::test_2497_a_switch_refused",
    "test_gate_patch::",
    "test_gate_reads_as::test_s093_8",
    "test_gate_reads_as::test_s093_9_a_failed",
    "test_gate_reads_as::test_s093_10",
    "test_gate_journal_why::test_s113_1_the_first",
)
def test_what_the_reads_told_is_on_the_record_and_in_the_journal() -> None:
    world = RunWorld()
    world.run()
    bare = world.recorded()
    assert (bare.refused, bare.reads_as, bare.precheck, bare.patch_drift, bare.switched) == ((), None, None, (), None)
    assert not {"patch_drift", "switched", "precheck"} & set(bare.record())
    refused = (RefusedKey("[agents]", "plugin_update", "031", "nothing", "remove it"),)
    host = ReadsAs(Reader.HOST, "no App private key")
    below = Switch(Version.parse("1.0.0"), Version.parse("0.284.0"), "it reads no tick.json with this key")
    world.told = TickTold(refused, host, PrecheckRun(("issues",), 3, 2, ("moved",)), (13, 7), below)
    report = world.run()
    found = world.recorded()
    assert (found.refused, found.reads_as, found.precheck) == (refused, host, world.told.precheck)
    assert (found.patch_drift, found.switched, report.told) == ((13, 7), below, world.told)
    assert found.record()["patch_drift"] == [13, 7]
    assert world.journal.entries[-1].record == found


@holds("test_gate_journal_why::test_s113_1_a_pre_check", "test_gate_journal_why::test_s113_1_a_sweep")
def test_the_walks_record_has_its_sweep_or_back_off_and_the_pre_check_with_or_without_a_walk() -> None:
    swept = RunWorld()
    swept.tick.files.swept_kept = None
    report = swept.run()
    assert report.walk is not None and (report.walk.sweep, report.walk.precheck) == (True, None)
    assert swept.recorded().sweep == SweepMark(True)
    assert swept.seconds()["sweep"] == 1.0
    waits = moved(RunWorld().tick)
    waits.files.swept_kept, waits.files.failed = None, SweepFailed(NOW - MINUTE, 3, "HTTP 502")
    backed = RunWorld(waits)
    backed.told = TickTold(precheck=PrecheckRun(("issues",), 3, 2, ("moved",)))
    report = backed.run()
    assert report.walk is not None and report.walk.precheck == backed.told.precheck and report.walk.change
    mark = backed.recorded().sweep
    assert mark is not None and not mark.swept
    assert mark.backoff == report.walk.backoff is not None
    quiet = RunWorld()
    quiet.tick.github.holding = Hold(("#1 Stop the gate",))
    assert quiet.run().walk is None and quiet.recorded().sweep == SweepMark(False)
    quiet.told = TickTold(precheck=PrecheckRun((), 3, 3))
    report = quiet.run()
    assert report.walk is not None and (report.walk.tiers, report.walk.precheck) == ((), PrecheckRun((), 3, 3))
    assert quiet.recorded().sweep == SweepMark(False)


def test_a_launchs_record_says_what_its_item_was_granted() -> None:
    world = due(RunWorld(), 3)
    world.starts.grant = ("web: example.org",)
    report = world.run()
    assert report.decision.action is Action.LAUNCH and world.recorded().sandbox_grant == ("web: example.org",)


# -- what the state folder says beside the decision


@holds(
    "test_gate_live_record::test_s116_16_a_live",
    "test_gate_live_record::test_s116_16_a_launch",
    "test_gate_live_record::test_s116_16_a_gate",
)
def test_the_live_sessions_are_recorded_and_the_tick_waits_on_the_first_of_them() -> None:
    world = RunWorld()
    world.run()
    assert world.recorded().live is None and not {"live", "max_sessions"} & set(world.recorded().record())
    last = launched("s1")
    world.tick.agents = config(max_sessions=2)
    world.tick.launches.kept = Launches(last, (launched("s2", pid=8),))
    world.tick.machine.runs = {"s1": runs(last), "s2": runs(launched("s2", pid=8))}
    newest = Running("s2", "NEW #9", 4, 0)
    world.files.alive = LiveRecord((LiveRunning(newest, None), LiveRunning(Running("s1", None, 10, 1), "/t")), 2)
    report = world.run()
    assert (report.decision.action, report.decision.running) == (Action.RUNNING, newest)
    assert (world.recorded().live, world.recorded().running) == (world.files.alive, newest)
    world.files.alive = LiveRecord((), 2)
    found = world.run().decision.running
    assert found is not None and found.session == "s1"  # the tick's own word


def test_a_tick_that_waits_on_no_session_names_none_however_many_are_live() -> None:
    world = due(RunWorld(), 3)
    world.files.alive = LiveRecord((LiveRunning(Running(ONE, "NEW #3", 0, 0), None),), 2)
    assert world.run().decision.running is None
    assert (world.recorded().live, world.recorded().running) == (world.files.alive, None)


@holds("test_gate_journal_gaps::test_s173_24_an_unchanged", "test_gate_not_taken::test_the_journal")
def test_a_tick_that_starts_nothing_ends_its_line_with_what_waits() -> None:
    world = RunWorld()
    plain = world.run().decision.reason
    world.files.waits = WAITING
    assert world.run().decision.reason == f"{plain}; waiting: 1 on you (#12)"
    assert world.run(later=3 * MINUTE).decision.reason.endswith("; waiting, read 3 min ago: 1 on you (#12)")
    assert world.recorded().not_taken == WAITING and world.recorded().reason.endswith("(#12)")
    world.files.waits = NotTaken(NOW, ())
    assert world.run().decision.reason == plain
    world.files.waits = WAITING
    due(world, 3)
    launch = world.run()
    assert "waiting" not in launch.decision.reason and world.recorded().not_taken == WAITING
    world.tick.hands.kept = walk_of(world.tick).handed  # the item went to that session, which ended
    unchanged = world.run(walk=True).decision
    assert unchanged.action is Action.UNCHANGED and unchanged.reason.endswith("; waiting: 1 on you (#12)")


def test_the_tools_the_dead_session_was_denied_are_said_before_the_last_results() -> None:
    world = RunWorld()
    world.files.denials = {"s1": ("Bash(rm:*)",), "s2": ("WebFetch",)}
    assert world.run().beside.denied == ()
    world.tick.files.result = LastResult(GateSession("s2"), ItemLine("NEW #4"), NOW - HOUR)
    assert world.run().beside.denied == ("WebFetch",)
    world.tick.launches.kept = Launches(launched("s1"))
    world.tick.sessions.dead = Dead("s1", Path("/log"), 5, False, "", Deaths(1, NOW - HOUR), end=End.ERROR)
    assert world.run().beside.denied == ("Bash(rm:*)",)


def test_what_a_sandbox_refused_is_recorded_once_and_a_session_it_refused_nothing_is_read_too() -> None:
    world = RunWorld()
    world.files.unread = UnreadSandbox("s1", refused_in("s1"))
    assert world.run().beside.sandbox_refused == refused_in("s1") == world.recorded().sandbox_refused
    assert world.seen.index("sandbox of s1 read") < world.seen.index("write tick.json")
    world.files.unread = UnreadSandbox("s2", None)
    assert world.run().beside.sandbox_refused is None and "sandbox of s2 read" in world.seen
    world.seen.clear()
    world.files.unread = None
    world.run()
    assert not any(step.startswith("sandbox of") for step in world.seen)


def test_the_open_items_are_the_walks_or_with_no_walk_those_of_snapshot_json() -> None:
    issues = {5: {"number": 5, "state": "NEW", "title": "t", "note": "", "labels": []}}
    world = RunWorld()
    world.files.snapped = (Snapshot(issues, (), NOW.isoformat()), None)
    prechecked(world.tick, runs=False)
    found = world.run().beside.items
    assert found is not None and [r.number for r in found.readings] == [5] and found.next is None
    assert world.recorded().items == found.record()
    world.files.snapped = (None, None)
    assert world.run().beside.items is None and world.recorded().items is None


# -- the phases


def test_a_phases_seconds_add_up_and_never_fall_below_zero() -> None:
    clock = PhaseClock(Seconds())
    for _ in range(2):
        with clock.timed("tier6"):
            pass
    with clock.timed("precheck"):
        pass
    assert clock.phases() == Phases((("precheck", 1.0), ("tier6", 2.0)))
    clock.drop("precheck")
    clock.drop("prune")
    assert clock.phases() == Phases((("tier6", 2.0),))
    times = iter([5.0, 3.0])
    back = PhaseClock(lambda: next(times))
    with back.timed("prune"):
        pass
    assert back.phases() == Phases((("prune", 0.0),))
    with pytest.raises(ValueError, match="no phase 'lunch'"), clock.timed("lunch"):
        pass


def test_a_phase_that_fails_is_timed_too() -> None:
    clock = PhaseClock(Seconds())
    with pytest.raises(ShipmillError), clock.timed("sweep"):
        raise ShipmillError("boom")
    assert clock.phases() == Phases((("sweep", 1.0),))


def test_a_dry_run_that_walked_past_a_running_session_records_no_walk_of_its_own() -> None:
    """#3220: it prints the RUNNING a real tick stops at, with the listing its walk made"""
    world = due(RunWorld(), 3)
    world.tick.lists(an_issue(3, NOW))
    last = launched()
    world.tick.launches.kept, world.tick.machine.runs = Launches(last), {"s1": runs(last)}
    report = world.run(dry_run=True, walk=True)
    assert report.decision.action is Action.RUNNING and report.decision.walk is not None
    assert report.walk is None
