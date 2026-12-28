"""Spec 173, slice 16: what a tick does about the sessions it finds (`reconcile/running.py`, `reconcile/claims.py`
and `ops/limit_report.py`, steps 12 to 16): which one holds the repo, a stalled one's stop, the live launches a tick
goes on beside, and their claims. `holds` names the old whole-tick cases each test holds"""

import datetime as dt
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field, replace
from pathlib import Path

import pytest

from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.change_check import Changes, Pull
from shipmill.domain.gate.gate_records import Action, End, Hand, Handed, Head, Unpushed
from shipmill.domain.gate.gate_session import GateSession
from shipmill.domain.gate.launch import Launch, Launches
from shipmill.domain.gate.live_sessions import StallStop
from shipmill.domain.gate.session_state import Dead, Deaths
from shipmill.domain.gate.watch_row import WatchRow
from shipmill.policy.agents import Mode
from shipmill.reconcile.claims import TickClaims
from shipmill.reconcile.tick import tick

from .old_cases import holds
from .tick_world import (
    HOUR,
    MINUTE,
    NOW,
    REPO,
    World,
    an_issue,
    calm,
    claimed,
    claims,
    config,
    ended,
    issue,
    launched,
    listed,
    prechecked,
    runs,
    standing,
)

FIRST, SECOND = launched("s1"), launched("s2", "NEW #4", 30, pid=8)


def beside(max_sessions: int = 3, newest: Launch = FIRST, live: tuple[Launch, ...] = (SECOND,)) -> World:
    """A gate above max_sessions 1 whose newest launch and live ones all run"""
    world = World(config(max_sessions=max_sessions))
    world.launches.kept = Launches(newest, live)
    world.machine.runs = {o.session: runs(o) for o in (newest, *live)}
    return world


# -- a stalled session


@holds("test_gate_real_ticks::test_a_tick_after_running")
@holds(
    "test_gate_running_reads::test_an_unheld_repo_with_its_session_stalled",
    "test_gate_stalled::test_s048_16_json_names_a_stalled",
    "test_gate_stalled::test_s048_19_a_log_silent_for_stall_minutes",
    "test_gate_stalled::test_s048_19_a_launch_after",
    "test_gate_stalled::test_s048_20_a_stalled_tick_stops",
    "test_gate_host_preflight::test_a_stalled_session_at_max_sessions_1",
)
@pytest.mark.parametrize("mode", list(Mode))
def test_a_stalled_session_is_stopped_after_the_hold_and_before_the_hosts_own_pause(mode: Mode) -> None:
    world = World(config(mode))
    prechecked(world)
    world.launches.kept = Launches(FIRST)
    world.machine.runs["s1"] = runs(FIRST, stalled=True)
    world.pauses.host = world.host
    world.host.late = "claude_auth: logged out"
    found = ended(tick(world.ports(), world.given())).decision
    assert (found.action, found.reason) == (Action.STALLED, "session s1 is stalled; stopped")
    assert found.running == runs(FIRST).running
    assert world.seen.index("hold") < world.seen.index("stop s1")
    assert not {"the host's own pauses", "refresh", "login check"} & set(world.seen)


@holds("test_gate_stalled::test_s048_20_a_later_tick", "test_gate_stalled::test_s089_1_a_session_a_stalled_tick")
def test_the_first_stop_of_a_stalled_session_is_recorded_and_a_later_one_is_not() -> None:
    world, stopped = World(), replace(FIRST, stopped=NOW)
    world.launches.kept = Launches(FIRST)
    world.machine.runs["s1"] = runs(FIRST, stalled=True)
    world.machine.stop = StallStop("stopped it", stopped)
    tick(world.ports(), world.given())
    assert world.launches.kept == Launches(stopped)
    world.machine.stop = StallStop("stopped it again")
    world.seen.clear()
    found = ended(tick(world.ports(), world.given())).decision
    assert found.reason.endswith("; stopped it again") and "write gate.json" not in world.seen


# -- the claims of a session that works, at max_sessions 1


@holds(
    "test_gate_claims::test_s102_9_a_still_working_tick",
    "test_gate_running_reads::test_s103_32",
    "test_gate_real_ticks::test_a_running_session_names",
    "test_gate_host_preflight::test_s102_9",
    "test_gate_uncovered::test_at_max_sessions_lowered_to_1_the_newest",
)
@pytest.mark.parametrize(("left", "after"), [(29, 60), (30, 30), (59, 59)])
def test_a_working_sessions_claims_are_renewed_once_under_half_the_lease_is_left(left: int, after: int) -> None:
    world, last = World(), claimed(FIRST, 3, 5, minutes=left)
    world.launches.kept = Launches(last)
    world.machine.runs["s1"] = runs(last)
    hub = claims(world, last)
    assert ended(tick(world.ports(), world.given())).decision.action is Action.RUNNING
    assert (hub.calls == []) == (left == after)  # GitHub is asked only when a renewal is due
    assert standing(hub) == {3: ("gate s1", after), 5: ("gate s1", after)}
    assert world.launches.kept == Launches(claimed(FIRST, 3, 5, minutes=after))


@holds("test_gate_claims::test_s102_9_an_interactive_tick")
def test_a_session_claude_lists_as_working_renews_its_claims_only_when_it_is_the_gates() -> None:
    last = claimed(launched("a"), 3, minutes=10)
    for shown, left in (("a", 60), ("b", 10)):
        world = World(config(Mode.INTERACTIVE))
        world.launches.kept = Launches(last)
        world.sessions.found = (listed(shown),)
        hub = claims(world, last)
        assert ended(tick(world.ports(), world.given())).decision.action is Action.RUNNING
        assert standing(hub) == {3: ("gate a", left)}


@holds(
    "test_gate_live_pauses::test_s116_15_a_live_session_far",
    "test_gate_running_reads::test_a_dry_run_with_walk_past_running",
)
def test_a_dry_run_renews_no_claim() -> None:
    world, last = World(), claimed(FIRST, 3, minutes=10)
    world.launches.kept = Launches(last)
    world.machine.runs["s1"] = runs(last)
    hub = claims(world, last, dry_run=True)
    assert ended(tick(world.ports(), world.given(dry_run=True))).decision.action is Action.RUNNING
    assert (standing(hub), hub.calls.count("commit")) == ({3: ("gate s1", 10)}, 0)


# -- the live launches above max_sessions 1


@holds("test_gate_max_sessions::test_s116_6_the_pre")
@holds(
    "test_gate_max_sessions::test_s116_6_at_the_cap",
    "test_gate_live_pauses::test_s116_14_at_the_cap",
    "test_gate_live_record::test_s116_16_tick_json_and",
)
def test_at_the_cap_a_tick_says_running_with_each_live_session_and_checks_no_change() -> None:
    world = beside(max_sessions=2)
    prechecked(world)
    found = ended(tick(world.ports(), world.given())).decision
    assert found.action is Action.RUNNING
    assert found.reason.startswith("2 of 2 sessions running: session s1 on NEW #3, running 10 min; session s2 on")
    assert "change check" not in world.seen


def test_under_the_cap_the_tick_goes_on_and_names_the_live_sessions() -> None:
    found = ended(tick((world := beside()).ports(), world.given())).decision
    assert (found.action, "change check" in world.seen) == (Action.QUIET, True)
    assert "2 of 3 sessions running: " in found.reason


@holds(
    "test_gate_max_sessions::test_s116_6_a_session_the_gate",
    "test_gate_live_launches::test_s116_4_a_live_launch_still_running",
)
def test_a_session_the_gate_did_not_launch_counts_toward_the_cap() -> None:
    world = beside(max_sessions=3)
    world.sessions.found = (listed("x"),)
    found = ended(tick(world.ports(), world.given())).decision
    assert found.action is Action.RUNNING
    assert found.reason.startswith("3 of 3") and "session x, not started by the gate" in found.reason


@holds("test_gate_waiting::test_s003_10_another_blocked")
def test_a_session_that_waits_on_the_user_holds_the_repo_under_the_cap_too() -> None:
    world = beside(max_sessions=9)
    world.sessions.found = (listed("b", "blocked"),)
    found = ended(tick(world.ports(), world.given())).decision
    assert (found.action, found.reason) == (Action.WAITING, "session b waits on you: claude attach b")


@holds("test_gate_live_launches::test_s116_5_a_stalled_newest", "test_gate_live_launches::test_s116_5_of_two")
def test_at_the_cap_a_stalled_newest_is_stopped_and_named_beside_the_running_one() -> None:
    world = beside(max_sessions=2)
    world.machine.runs["s1"] = runs(FIRST, stalled=True)
    found = ended(tick(world.ports(), world.given())).decision
    assert found.action is Action.STALLED
    assert found.reason.startswith("2 of 2") and found.reason.endswith("; session s1 is stalled; stopped")
    assert [s for s in world.seen if s.startswith("stop")] == ["stop s1"]


@holds(
    "test_gate_live_launches::test_s116_2",
    "test_gate_uncovered::test_at_max_sessions_lowered_to_1_a_live",
)
def test_with_max_sessions_lowered_to_1_a_live_launch_still_holds_the_repo() -> None:
    world = beside(max_sessions=1)
    del world.machine.runs["s1"]
    found = ended(tick(world.ports(), world.given())).decision
    assert (found.action, found.reason) == (Action.RUNNING, "session s2 runs")


@holds(
    "test_gate_live_pauses::test_s116_15_two",
    "test_gate_host_preflight::test_s116_15",
)
def test_each_live_session_has_its_claims_renewed_and_its_new_lease_recorded() -> None:
    newest, live = claimed(FIRST, 3, minutes=10), claimed(SECOND, 4, minutes=10)
    world = beside(max_sessions=2, newest=newest, live=(live,))
    hub = claims(world, newest, live)
    tick(world.ports(), world.given())
    assert standing(hub) == {3: ("gate s1", 60), 4: ("gate s2", 60)}
    assert world.launches.kept == Launches(claimed(FIRST, 3), (claimed(SECOND, 4),))


def test_a_stalled_live_session_keeps_the_lease_it_has() -> None:
    live = claimed(SECOND, 4, minutes=10)
    world = beside(live=(live,))
    world.machine.runs["s2"] = runs(live, stalled=True)
    hub = claims(world, live)
    tick(world.ports(), world.given())
    assert standing(hub) == {4: ("gate s2", 10)}


@holds(
    "test_gate_live_launches::test_s116_4_an_ended",
    "test_gate_live_launches::test_s116_5_a_stalled_live",
    "test_gate_live_launches::test_s116_4_a_dry_run",
)
@pytest.mark.parametrize("dry_run", [False, True])
def test_an_ended_live_launch_settles_its_own_hands_and_claims_alone(dry_run: bool) -> None:
    live = claimed(SECOND, 4)
    world = beside(live=(live,))
    del world.machine.runs["s2"]
    world.machine.ends["s2"] = End.ERROR
    mine, other = Hand(GateSession("s2"), NOW - 30 * MINUTE), Hand(GateSession("s1"), NOW - 10 * MINUTE)
    before = world.hands.kept = Handed({"ISSUES NEW #4": mine, "ISSUES NEW #3": other})
    hub = claims(world, live, others=[(9, 60)], dry_run=dry_run)
    tick(world.ports(), world.given(dry_run=dry_run))
    if dry_run:
        assert (world.hands.kept, world.launches.kept) == (before, Launches(FIRST, (live,)))
        assert standing(hub)[4] == ("gate s2", 60)
        return
    kept = world.hands.kept.hands
    assert (kept["ISSUES NEW #4"].ended, kept["ISSUES NEW #4"].errors) == (End.ERROR, 1)
    assert kept["ISSUES NEW #3"].ended is None
    assert world.launches.kept == Launches(FIRST, ())
    assert standing(hub) == {9: ("amy-laptop", 60)}


def test_the_last_live_launch_to_end_after_max_sessions_went_to_1_leaves_no_live_key() -> None:
    """S-116-2: `gate.json` is again as one written at max_sessions 1"""
    world = beside(max_sessions=1)
    del world.machine.runs["s2"]
    tick(world.ports(), world.given())
    assert world.launches.kept == Launches(FIRST)


# -- a dry run that walks past a running session


@holds(
    "test_gate_running_reads::test_a_dry_run_with_walk_lists",
    "test_gate_running_reads::test_a_dry_run_with_walk_keeps",
)
def test_a_dry_run_with_walk_lists_on_past_a_running_session_and_says_running() -> None:
    """#3220"""
    world = World()
    world.launches.kept = Launches(FIRST)
    world.machine.runs["s1"] = runs(FIRST)
    found = ended(tick(world.ports(), world.given(dry_run=True, walk=True))).decision
    assert (found.action, found.reason) == (Action.RUNNING, "session s1 runs")
    assert found.walk is not None and found.walk.listing is not None and "tier 6" in world.seen
    for given in (world.given(dry_run=True), world.given(walk=True)):
        world.seen.clear()
        assert ended(tick(world.ports(), given)).decision.walk is None
        assert "tier 6" not in world.seen


# -- the claims of a session that ended, and a usage limit's report


@dataclass
class Report:
    """What a limit end's report writes; each write or read fails when told to"""

    trees: Sequence[Unpushed] = ()
    unread: bool = False
    refused: frozenset[int] = frozenset()
    writes: bool = True
    said: dict[int, str] = field(default_factory=dict)
    warned: list[str] = field(default_factory=list)

    def ended(self, launch: Launch, now: dt.datetime) -> dt.datetime:
        return now - MINUTE

    def unpushed(self, launched: dt.datetime, ended: dt.datetime) -> Sequence[Unpushed]:
        if self.unread:
            raise ShipmillError("git worktree list failed\nmore")
        return self.trees

    def writer(self) -> Callable[[int, str], object] | None:
        return self.write if self.writes else None

    def write(self, number: int, text: str) -> None:
        if number in self.refused:
            raise ShipmillError("HTTP 502")
        self.said[number] = text

    def warn(self, line: str) -> None:
        self.warned.append(line)


def limit_end(end: End = End.LIMIT) -> World:
    """The newest launch, with claims on #3 and #5, ended so"""
    world, last = World(), claimed(FIRST, 3, 5)
    world.launches.kept = Launches(last)
    world.machine.ends["s1"] = end
    return world


@holds(
    "test_gate_claims::test_s102_9_the_tick_that_records",
    "test_gate_limit_end_claims::test_s157_2",
    "test_gate_limit_end_claims::test_s157_1_a_limit_ends_tick",
    "test_gate_limit_end_report::test_s157_3",
)
@pytest.mark.parametrize("dry_run", [False, True])
def test_the_tick_after_a_session_releases_its_claims_and_no_one_elses(dry_run: bool) -> None:
    world, report = limit_end(), Report()
    world.report = report
    hub = claims(world, claimed(FIRST, 3, 5), others=[(9, 60)], dry_run=dry_run)
    tick(world.ports(), world.given(dry_run=dry_run))
    assert (sorted(standing(hub)), sorted(report.said)) == (([3, 5, 9], []) if dry_run else ([9], [3, 5]))
    assert world.launches.kept == Launches(claimed(FIRST, 3, 5) if dry_run else FIRST)


@holds("test_gate_real_ticks::test_a_renewal_whose_ref")
def test_a_claim_another_writer_moved_is_left_to_it() -> None:
    world = limit_end(End.OK)
    hub = claims(world, claimed(FIRST, 3, 5))
    hub.race = hub.refs["refs/shipmill/claims/5"]
    tick(world.ports(), world.given())
    assert world.launches.kept == Launches(FIRST)
    assert hub.refs["refs/shipmill/claims/3"] == hub.race


@holds("test_gate_limit_end_report::test_s157_4", "test_gate_limit_end_report::test_s157_6_each")
def test_a_limit_ends_comment_names_the_worktrees_of_its_own_item() -> None:
    world = limit_end()
    world.report = report = Report([Unpushed(".claude/worktrees/a", "fix/3-a", "abcdef0" + "1" * 33, 2)])
    claims(world, claimed(FIRST, 3, 5))
    tick(world.ports(), world.given())
    assert "ended on Claude's usage limit at 2026-10-04 11:59 UTC" in report.said[3]
    assert "- branch `fix/3-a` @ `abcdef0` (2 commits), worktree `.claude/worktrees/a`" in report.said[3]
    assert report.said[5].endswith("It left no unpushed worktree naming this item.")


@holds("test_gate_uncovered::test_a_limit_ends_report", "test_gate_limit_end_report::test_s157_6_a_failed")
def test_a_limit_ends_failed_read_or_write_is_warned_and_stops_nothing() -> None:
    world = limit_end()
    world.report = report = Report(unread=True, refused=frozenset({3}))
    claims(world, claimed(FIRST, 3, 5))
    assert ended(tick(world.ports(), world.given())).decision.action is Action.QUIET
    assert report.said[5].endswith("so unpushed commits may remain there.")
    assert report.warned == [
        "session s1's worktrees can't be read for its limit report: git worktree list failed",
        "#3's status comment after session s1's limit end: HTTP 502",
    ]


@holds("test_gate_limit_end_report::test_s157_7", "test_gate_limit_end_report::test_s157_6_a_repo")
@pytest.mark.parametrize(("end", "writes"), [(End.OK, True), (End.AUTH, True), (End.LIMIT, False)])
def test_another_end_or_a_repo_with_no_writer_posts_nothing(end: End, writes: bool) -> None:
    world = limit_end(end)
    world.report = report = Report(writes=writes)
    hub = claims(world, claimed(FIRST, 3, 5))
    tick(world.ports(), world.given())
    assert (report.said, standing(hub)) == ({}, {})


def test_a_live_launchs_limit_end_is_reported_too() -> None:
    live = claimed(SECOND, 4)
    world = beside(live=(live,))
    del world.machine.runs["s2"]
    world.machine.ends["s2"] = End.LIMIT
    world.report = report = Report()
    claims(world, live)
    tick(world.ports(), world.given())
    assert list(report.said) == [4]


# -- a gate with no claims to read


@pytest.mark.parametrize("working", [True, False])
def test_a_gate_whose_claims_have_no_hub_goes_on_without_them(working: bool) -> None:
    """Its last session's claims are neither renewed nor released, and no claim takes an item"""
    world, launch = calm(), claimed(launched("s1"), 3, minutes=5)
    world.claims = TickClaims(lambda: None, world.timed, NOW, False)
    world.launches.kept = Launches(launch)
    world.files.swept_kept = None  # so the tick sweeps, and would delete the lapsed ones
    world.lists(an_issue(4, NOW))
    if working:
        world.machine.runs["s1"] = runs(launch)
    else:
        world.state.tiers[6] = [issue(4)]
    found = tick(world.ports(), world.given()).decision
    assert found.action is (Action.RUNNING if working else Action.LAUNCH)
    assert world.launches.kept == Launches(launch)


# -- a gate that has a live key, and none of its own sessions


@pytest.mark.parametrize(("shown", "left"), [("s1", 60), ("x", 10)])
def test_with_a_live_key_at_max_sessions_1_a_listed_session_renews_its_own_claims_alone(shown: str, left: int) -> None:
    world, last = World(), claimed(FIRST, 3, minutes=10)
    world.launches.kept = Launches(last, ())
    world.sessions.found = (listed(shown),)
    hub = claims(world, last)
    assert ended(tick(world.ports(), world.given())).decision.action is Action.RUNNING
    assert standing(hub) == {3: ("gate s1", left)}


def test_under_the_cap_a_session_the_gate_did_not_launch_is_named_beside_an_ended_one() -> None:
    world = World(config(max_sessions=3))
    world.launches.kept = Launches(FIRST, ())
    world.sessions.found = (listed("x"),)
    found = ended(tick(world.ports(), world.given())).decision
    assert found.action is Action.QUIET and "1 of 3 sessions running: session x" in found.reason


def test_at_a_cap_other_sessions_fill_the_tick_says_running() -> None:
    world = World(config(max_sessions=2))
    world.launches.kept = Launches(FIRST, ())
    world.sessions.found = (listed("x"), listed("y"))
    found = ended(tick(world.ports(), world.given())).decision
    assert found.action is Action.RUNNING and found.reason.startswith("2 of 2 sessions running: ")


def test_at_the_cap_a_stalled_live_session_is_named_when_the_newest_ended() -> None:
    world = beside(max_sessions=2)
    del world.machine.runs["s1"]
    world.machine.runs["s2"] = runs(SECOND, stalled=True)
    world.sessions.found = (listed("x"),)
    found = ended(tick(world.ports(), world.given())).decision
    assert found.action is Action.STALLED
    assert found.reason.startswith("2 of 2") and "; session s2 is stalled" in found.reason


@pytest.mark.parametrize("raced", [False, True])
def test_the_claims_are_read_again_only_when_another_writer_moved_one(raced: bool) -> None:
    world = limit_end(End.OK)
    world.state.tiers[6] = [issue(4)]
    hub = claims(world, claimed(FIRST, 3, 5))
    if raced:
        hub.race = hub.refs["refs/shipmill/claims/5"]
    tick(world.ports(), world.given())
    assert hub.calls.count("matching-refs") == (2 if raced else 1)


def test_a_deleted_claim_is_no_ref_to_the_rest_of_the_tick() -> None:
    """A launch later in the tick makes such a ref, since there is none left to move"""
    world = World()
    hub = claims(world, others=[(8, -5), (9, 40)])
    assert world.claims is not None and {r.number.value for r in world.claims.reads()} == {8, 9}
    assert world.claims.prune(()) is not None
    assert {r.number.value for r in world.claims.reads()} == {9} and "refs/shipmill/claims/8" not in hub.refs


@pytest.mark.parametrize(("running", "walks"), [(False, "hand"), (True, "due")])
def test_a_listing_hands_nothing_while_a_session_holds_the_repo(running: bool, walks: str) -> None:
    world, head = World(), Head("a" * 40, "SUCCESS")
    world.launches.kept = Launches(FIRST)
    if running:
        world.machine.runs["s1"] = runs(FIRST)
    world.state.tiers[3] = [WatchRow("PRS_OPEN", REPO, "#8", False, ((8, head.sha),), "land")]
    world.state.found = Changes("sig", pulls={8: Pull(head, NOW)})
    found = tick(world.ports(), world.given(dry_run=True, walk=True)).decision
    assert found.walk is not None and found.walk.listing is not None
    (reading,) = found.walk.listing.readings
    assert reading.walk == walks


def test_a_hand_whose_end_is_on_record_is_not_settled_again_by_its_live_launchs_end() -> None:
    """S-089-11: a second count would double its back-off"""
    world = beside()
    del world.machine.runs["s2"]
    world.machine.ends["s2"] = End.ERROR
    backs_off = Hand(GateSession("s2"), NOW - HOUR, ended=End.ERROR, errors=1, until=NOW + MINUTE)
    world.hands.kept = Handed({"ISSUES NEW #4": backs_off})
    tick(world.ports(), world.given())
    assert world.hands.kept.hands["ISSUES NEW #4"] == backs_off and world.launches.kept == Launches(FIRST, ())


def test_the_newests_end_is_not_read_while_it_runs_under_the_cap() -> None:
    world = beside(max_sessions=3)
    world.sessions.dead = Dead("s1", Path("/log"), 40, False, "boom", Deaths(1, NOW), end=End.ERROR)
    found = ended(tick(world.ports(), world.given())).decision
    assert (found.action, found.facts.dead) == (Action.QUIET, None)
