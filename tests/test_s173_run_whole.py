"""Spec 173, slice 17: whole runs of the gate, each held for how its steps meet: the sweep and the write due before
it, a paused or a stalled tick beside its journal and its prune, and what a session's sandbox refused. `holds` names
the old whole-tick cases each test holds"""

from collections.abc import Mapping, Sequence
from dataclasses import replace
from pathlib import Path

import pytest

from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.change_check import Changes
from shipmill.domain.gate.gate_records import ERROR, Action, PruneRun, Switch, TickLine
from shipmill.domain.gate.launch import Launch, Launches
from shipmill.domain.gate.sweep_writes import Proposals
from shipmill.domain.gate.tick_report import TickTold
from shipmill.domain.gate.walk_records import Swept
from shipmill.domain.gate.watch_row import GateRead, GateReadFailed, WatchRow
from shipmill.gate import watch_state
from shipmill.reconcile.recording import UnreadSandbox
from shipmill.reconcile.state_read import StateRead, WatchState
from shipmill.store.launches import save_launch
from shipmill.store.session_waits import SANDBOX_READ, save_sandbox_read, unread_sandboxed
from shipmill.version import Version

from .old_cases import holds
from .run_world import ONE, THREE, TWO, RunWorld, refused_in
from .tick_world import (
    HOUR,
    MINUTE,
    NOW,
    REPO,
    CredentialSide,
    Did,
    Failing,
    State,
    Writes,
    config,
    issue,
    launched,
    runs,
)


class Proposing(Writes):
    """The write due before the sweep, which says when it was made"""

    def upgrades(self, sweeping: bool) -> Did[Proposals] | None:
        self.seen.append("propose the upgrade")
        return super().upgrades(sweeping)


def proposing(error: str | None) -> RunWorld:
    """A sweep is due, and so is the upgrade proposal, which fails with that error"""
    world = RunWorld()
    due = Proposing(world.seen)
    due.proposal = Did(Proposals((), error), "upgrades: 1 opened")
    world.tick.github.due = due
    world.tick.files.swept_kept = Swept(NOW - 48 * HOUR, (), None, Proposals((), "HTTP 403"))
    return world


@holds("test_gate_upgrades::test_s047_1_a_sweep")
def test_the_upgrade_is_proposed_before_the_sweep_reads_so_its_rows_see_the_issue() -> None:
    world = proposing(None)
    pending = WatchRow("UPGRADE_PENDING", "#4", "ask", True, (), "watch")
    world.tick.state.swept = [pending]
    walk = world.run().decision.walk
    assert walk is not None and walk.rows == (pending,)
    order = ("propose the upgrade", "sweep", "tier 1", "write proposed.json", "write sweep.json")
    assert [step for step in world.seen if step in order] == list(order)
    assert world.tick.files.swept_kept == Swept(NOW, (pending,), None, Proposals((), None))


@holds("test_proposed_on_change::test_s047_21_a_proposal_whose")
def test_a_proposal_whose_sweep_failed_is_not_recorded_as_made_and_is_made_again() -> None:
    world = proposing(None)
    good, before = world.tick.state, world.tick.files.swept_kept
    world.tick.github.source = Failing(good, ShipmillError("the sweep's read failed"))
    with pytest.raises(ShipmillError, match="the sweep's read failed"):
        world.run()
    assert "propose the upgrade" in world.seen and "write proposed.json" not in world.seen
    assert world.tick.files.swept_kept == before  # the failure an earlier tick kept, not fixed yet on record
    world.tick.github.source = good
    world.run(later=5 * HOUR)
    assert world.seen.count("propose the upgrade") == 2 and world.seen.count("write proposed.json") == 1
    kept = world.tick.files.swept_kept
    assert kept is not None and kept.upgrades == Proposals((), None)


def line(session: str) -> TickLine:
    return TickLine(NOW - 20 * MINUTE, NOW - 19 * MINUTE, "LAUNCH", "work", session, "NEW #3", {})


@holds("test_gate_live_pauses::test_s116_14_a_paused")
def test_a_paused_tick_records_no_end_of_the_sessions_it_leaves_running() -> None:
    world, first, second = RunWorld(), launched(ONE), launched(TWO, pid=8)
    world.tick.agents = config(max_sessions=3)
    world.tick.pauses.credentials = CredentialSide(reason="limit: a usage limit")
    world.tick.launches.kept = Launches(second, (first,))
    world.tick.machine.runs = {ONE: runs(first), TWO: runs(second)}
    world.journal.lines, world.journal.going = [line(ONE), line(TWO), line(THREE)], (ONE, TWO)
    decision = world.run().decision
    assert decision.action is Action.PAUSED and "left to end on their own" in decision.reason
    assert set(world.journal.ended) == {THREE}


@holds("test_gate_max_sessions::test_s116_8_a_tick_that")
def test_both_sessions_a_tick_launched_have_their_end_once_neither_runs() -> None:
    world = RunWorld()
    world.tick.agents = config(max_sessions=2)
    world.tick.state.found = Changes("sig", updated=(5,))
    world.tick.state.tiers[3] = [WatchRow("PRS_OPEN", "acme/app", "#8", True)]
    world.tick.state.tiers[6] = [issue(5)]
    first = world.run()
    assert [one.session for one in first.launch.begun] == [ONE, TWO] and world.journal.ended == {}
    world.tick.state.found = Changes("sig")
    world.tick.state.tiers.clear()
    assert world.run(later=MINUTE).decision.action is Action.QUIET
    items = {session: end.item for session, end in world.journal.ended.items()}
    assert items == {one.session: one.item for one in world.journal.entries[0].launches}
    assert len(items) == 2 and None not in items.values()


@holds("test_gate_stalled::test_s048_20_a_stalled")
def test_a_stalled_tick_stops_its_session_starts_none_and_still_prunes() -> None:
    world, last = RunWorld(), launched(ONE)
    world.tick.state.found = Changes("sig", updated=(3,))
    world.tick.state.tiers[6] = [issue(3)]
    world.tick.launches.kept, world.tick.machine.runs = Launches(last), {ONE: runs(last, stalled=True)}
    report = world.run()
    assert (report.decision.action, report.prune, report.failing) == (Action.STALLED, PruneRun(True), False)
    assert f"stop {ONE}" in world.seen and "start" not in world.seen
    assert not {"login check", "change check", "write the walk"} & set(world.seen)


@holds("test_gate_real_ticks::test_a_switch_that")
def test_a_switch_that_failed_is_on_record_and_the_tick_launches_all_the_same() -> None:
    world = RunWorld()
    world.tick.state.found = Changes("sig", updated=(3,))
    world.tick.state.tiers[6] = [issue(3)]
    switch = Switch(Version.parse("1.0.0"), Version.parse("1.1.0"), "uvx didn't answer within 30 s")
    world.told = TickTold(switched=switch)
    assert world.run().decision.action is Action.LAUNCH
    assert world.recorded().switched == switch


class Reads(State):
    """A state whose tiers the gate's own reader answers"""

    def __init__(self, state: State, reader: WatchState) -> None:
        super().__init__(**vars(state))
        self.reader = reader

    def tier(self, number: int, changes: Changes) -> list[WatchRow]:
        return self.reader.tier(number, changes)


@holds("test_s148_gate_reads_in_process::test_s148_11")
def test_a_tier_read_that_raises_is_on_record_as_an_error_that_names_the_tier(tmp_path: Path) -> None:
    def fails(words: Sequence[str], env: Mapping[str, str] | None, known: Mapping[str, object]) -> GateRead:
        raise GateReadFailed(2, "Traceback\ngh: HTTP 502: bad gateway\n")

    world = RunWorld()
    world.tick.state.found = Changes("sig", updated=(3,), known={"prs": []})
    reader = watch_state(REPO, tmp_path, StateRead(), tmp_path / "state", NOW, reader=fails)
    world.tick.github.source = Reads(world.tick.state, reader)
    with pytest.raises(ShipmillError, match=r"^watch_state\.py --tier 1 failed \(exit 2\): (?s:.*)bad gateway$"):
        world.run()
    assert world.recorded().action == ERROR
    assert world.recorded().reason.startswith("watch_state.py --tier 1 failed (exit 2): ")


# -- what a session's sandbox refused


@holds(
    "test_sandbox_refusals::test_s087_14_a_refusal",
    "test_sandbox_refusals::test_s087_14_a_log",
    "test_sandbox_refusals::test_s087_14_only",
)
def test_a_refusal_is_on_the_first_ticks_record_and_changes_no_decision() -> None:
    def ran(unread: UnreadSandbox | None) -> RunWorld:
        world = RunWorld()
        world.tick.state.found = Changes("sig", updated=(3,))
        world.tick.state.tiers[6] = [issue(3)]
        world.files.unread = unread
        world.run()
        return world

    refused, plain = ran(UnreadSandbox("s1", refused_in("s1"))), ran(UnreadSandbox("s1", None))
    assert refused.recorded().record()["sandbox_refused"] == refused_in("s1").record()
    assert "sandbox_refused" not in plain.recorded().record()
    assert replace(refused.recorded(), sandbox_refused=None) == plain.recorded()
    assert (plain.recorded().action, refused.recorded().failing) == ("LAUNCH", None)


@holds("test_sandbox_refusals::test_s087_14_an_unsandboxed", "test_sandbox_refusals::test_s087_14_only")
def test_the_unread_session_is_the_last_one_if_it_was_sandboxed_and_ended_and_no_tick_read_it(tmp_path: Path) -> None:
    def unread(last: Launch, runs_since: str | None = None) -> Launch | None:
        save_launch(tmp_path / "gate.json", last)
        return unread_sandboxed(tmp_path, lambda pid: runs_since)

    assert unread_sandboxed(tmp_path, lambda pid: None) is None
    boxed = replace(launched(ONE), sandboxed=True)
    assert boxed.process is not None
    assert unread(boxed) == unread(boxed, "another start") == boxed
    assert unread(boxed, boxed.process.started) is None  # it still runs
    assert unread(replace(boxed, sandboxed=False)) is None
    save_sandbox_read(tmp_path / SANDBOX_READ, TWO)
    assert unread(boxed) == boxed
    save_sandbox_read(tmp_path / SANDBOX_READ, ONE)
    assert unread(boxed) is None
