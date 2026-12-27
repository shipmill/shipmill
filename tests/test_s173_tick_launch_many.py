"""Spec 173, slice 17: above max_sessions 1, a session for each item a tick's walk held (`reconcile/launching.py`):
their order, their worktrees, what gate.json holds of the live ones, and what only the first of them does. `holds`
names the old whole-tick cases each test holds"""

from dataclasses import replace
from pathlib import Path

import pytest

from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.gate_records import Action, Hand, Handed
from shipmill.domain.gate.gate_session import GateSession
from shipmill.domain.gate.item_identity import item_key
from shipmill.domain.gate.launch import Claimed, Launch, Launches
from shipmill.domain.gate.session_state import Dead, Deaths
from shipmill.domain.gate.watch_row import WatchRow
from shipmill.ops.session_start import Confined

from .launch_world import FIRST, SECOND, THIRD, LaunchWorld, Tree, handing, issues, launch, only, raced, two, verifying
from .old_cases import holds
from .tick_world import HOUR, MINUTE, NOW, REPO, Rereading, claims, issue, launched, listed, own, runs, standing

INCIDENT = WatchRow("INCIDENT_OPEN", "#9", "down", True)
LAND_DUE = WatchRow("LAND_DUE", "#8", "Deploy: the land window is open; queued since 07:00 UTC", False)
PULL = WatchRow("PRS_OPEN", REPO, "#8", False, ((8, "a" * 40),), "land")


def tree(session: str) -> Path:
    return Path(f"/gates/app/.claude/worktrees/gate-{session}")


def beside(made: LaunchWorld, session: str = "s1", item: str = "NEW #9") -> Launch:
    """A session of the gate that runs on, with what is left of its hour"""
    live = launched(session, item)
    made.world.launches.kept = Launches(live, ())
    made.world.machine.runs[session] = runs(live)
    return live


def started(made: LaunchWorld) -> list[str]:
    return [str(start.session) for start in made.starts.begun]


@holds(
    "test_gate_max_sessions::test_s116_8_with_room_r",
    "test_gate_max_sessions::test_s116_9_above",
    "test_gate_session_worktrees::test_s116_10_each",
    "test_gate_live_launches::",
)
def test_s173_23_each_item_gets_its_session_in_walk_order_in_a_worktree_of_its_own() -> None:
    made = handing(issues(5, 6), max_sessions=3)
    made.world.state.tiers[1] = [INCIDENT]
    hub = claims(made.world)
    found = only(made)
    assert found.session == FIRST and started(made) == [FIRST, SECOND, THIRD]
    assert [start.tree for start in made.starts.begun] == [tree(FIRST), tree(SECOND), tree(THIRD)]
    assert made.hands() == {item_key(INCIDENT): FIRST, "ISSUES NEW #5": SECOND, "ISSUES NEW #6": THIRD}
    assert standing(hub) == {5: (f"gate {SECOND}", 60), 6: (f"gate {THIRD}", 60)}
    also = f"; also session {SECOND[:8]} on {issues(5).brief()} (tier 6)"
    assert found.decision.reason.endswith(f"{also}; also session {THIRD[:8]} on {issues(6).brief()} (tier 6)")
    kept = made.world.launches.kept
    assert kept is not None and (kept.newest.session, kept.newest.worktree) == (THIRD, tree(THIRD))
    assert [(o.session, o.worktree) for o in kept.others] == [(FIRST, tree(FIRST)), (SECOND, tree(SECOND))]


def test_s173_23_above_1_a_hand_is_on_record_before_its_session_starts() -> None:
    made = two()
    only(made)
    seen = made.world.seen
    assert seen[seen.index(f"add gate-{FIRST}") :] == [
        f"add gate-{FIRST}",
        "sandbox",
        "clear the drafts",
        "write snapshot.json",
        "write the walk",
        f"start {FIRST}",
        "write gate.json",
        f"add gate-{SECOND}",
        "sandbox",
        "write the walk",
        f"start {SECOND}",
        "write gate.json",
    ]


@holds("test_gate_session_worktrees::test_s116_11", "test_sandbox_grant_labels::test_s087_25_a_grant")
def test_s173_23_a_session_is_boxed_to_its_own_worktree() -> None:
    made = two()
    made.starts.boxed = Confined("the box")
    only(made)
    assert made.starts.asked == [(5, None, tree(FIRST)), (6, None, tree(SECOND))]
    assert [start.box for start in made.starts.begun] == ["the box", "the box"]


@holds("test_gate_max_sessions::test_s116_8_the_tiers")
def test_s173_23_a_walk_that_held_fewer_items_than_the_room_starts_as_many() -> None:
    made = handing(issue(3), max_sessions=3)
    found = only(made)
    assert started(made) == [FIRST] and "also" not in found.decision.reason


@holds("test_gate_max_sessions::test_s116_8_one")
def test_s173_23_a_pull_request_due_to_land_is_handed_once() -> None:
    made = handing(LAND_DUE, PULL, tier=3, max_sessions=3)
    only(made)
    assert started(made) == [FIRST]


@holds(
    "test_gate_max_sessions::test_s116_6_under",
    "test_gate_max_sessions::test_s116_8_with_room_1",
    "test_gate_max_sessions::test_s116_9_with_room_1",
    "test_gate_session_worktrees::test_s116_10_a_tick",
    "test_gate_journal_gaps::test_s173_23_a_launch_beside",
)
def test_s173_23_beside_a_live_session_the_room_left_is_filled_and_the_drafts_stay() -> None:
    made = handing(issues(5, 6), max_sessions=2)
    live = beside(made)
    made.world.hands.kept = Handed({"ISSUES NEW #9": Hand(GateSession("s1"), live.at)})
    found = only(made)
    assert started(made) == [FIRST] and made.hands() == {"ISSUES NEW #9": "s1", "ISSUES NEW #5": FIRST}
    assert "1 of 2 sessions running: session s1 on NEW #9" in found.decision.reason
    kept = made.world.launches.kept
    assert kept is not None and (kept.newest.session, kept.others) == (FIRST, (live,))
    assert "refresh" in made.world.seen and "clear the drafts" not in made.world.seen


@holds("test_gate_journal_gaps::test_s173_23_a_launch_at_max")
def test_s173_23_at_max_sessions_1_a_launch_leaves_no_list_of_live_ones() -> None:
    made = handing(issue(3))
    made.world.launches.kept = Launches(launched("s1", "NEW #9"), (launched("s2", "NEW #10"),))
    only(made)
    kept = made.world.launches.kept
    assert kept is not None and (kept.newest.session, kept.live) == (FIRST, None)


# a start or a claim that fails


@holds("test_gate_session_worktrees::test_s116_10_a_launch", "test_gate_max_sessions::test_s116_8_a_launch")
def test_s173_23_a_second_start_that_fails_leaves_the_first_session_and_nothing_of_its_own() -> None:
    made = two()
    made.starts.fails_at = 2
    with pytest.raises(ShipmillError, match="could not be started"):
        launch(made)
    assert made.hands() == {"ISSUES NEW #5": FIRST} and made.kept().session == FIRST
    assert made.trees.there == [tree(FIRST)] and made.world.seen[-3:] == [
        f"remove gate-{SECOND}",
        "put the walk back",
        "write the walk",
    ]


def test_s173_23_a_worktree_with_changes_outlives_the_start_that_failed() -> None:
    made = two()
    made.starts.fails_at = 1
    made.trees.found = Tree(("?? notes.md",))
    with pytest.raises(ShipmillError, match="could not be started"):
        launch(made)
    why = "uncommitted changes (1 path)"
    assert made.said == [f"shipmill: kept gate session {FIRST[:8]}'s worktree {tree(FIRST)}: {why}"]


@holds("test_gate_launch_gaps::test_s173_23_a_later")
def test_s173_23_a_later_launch_that_loses_its_claim_is_named_and_leaves_no_worktree() -> None:
    made = two()
    raced(made, 6)
    found = only(made)
    assert (found.session, started(made), made.trees.there) == (FIRST, [FIRST], [tree(FIRST)])
    assert found.decision.reason.endswith("; #6 claimed by another holder meanwhile; the next tick walks again")
    assert made.hands() == {"ISSUES NEW #5": FIRST}


@holds("test_gate_launch_gaps::test_s173_23_a_first", "test_gate_journal_gaps::test_s173_23_the_second")
def test_s173_23_the_second_launch_leads_when_the_first_lost_its_claim() -> None:
    made = two()
    made.world.sessions.found = (listed("old", "done"),)
    raced(made, 5)
    found = only(made)
    assert (found.decision.action, found.session, made.trees.there) == (Action.LAUNCH, SECOND, [tree(SECOND)])
    assert found.decision.reason.startswith("ISSUES NEW acme/app needs an agent (tier 6)")
    assert "#5 claimed by another holder meanwhile" in found.decision.reason
    assert found.decision.handing is not None and found.decision.handing.finished == ("old",)
    kept = made.world.launches.kept
    assert kept is not None and (kept.newest.session, kept.others) == (SECOND, ())
    assert made.world.seen.count("stop old") == made.world.seen.count("write snapshot.json") == 1


def test_s173_23_with_every_claim_lost_the_first_items_reason_stands_and_names_the_others() -> None:
    made = two()
    raced(made, 5, 6)
    found = only(made)
    again = "claimed by another holder meanwhile; the next tick walks again"
    assert (found.decision.action, found.decision.reason) == (Action.QUIET, f"#5 {again}; #6 {again}")
    assert made.trees.there == [] and made.world.launches.kept is None and made.world.files.kept_walk is None


@holds("test_gate_launch_gaps::test_s173_23_an_item")
def test_s173_23_an_item_a_live_session_claimed_itself_is_lost_to_that_claim() -> None:
    made = handing(issue(5), max_sessions=2)
    live = beside(made)
    mine = replace(live, claims=Claimed(own("s1"), (9, 5), NOW + 50 * MINUTE))
    hub = claims(made.world, mine)
    made.world.launches.kept = Launches(replace(mine, claims=Claimed(own("s1"), (9,), NOW + 50 * MINUTE)), ())
    found = only(made)
    assert found.session is None and "#5 claimed by another holder meanwhile" in found.decision.reason
    assert standing(hub)[5] == (str(own("s1")), 50)


# what only the first does


@holds("test_gate_journal_gaps::test_s173_23_only_the_first_of_two_launches_clears")
def test_s173_23_only_the_first_clears_the_drafts_checks_the_commands_and_stops_the_finished() -> None:
    made = two(verify=("pnpm test",))
    made.world.sessions.found = (listed("old", "done"),)
    check = verifying(made)
    only(made)
    seen = made.world.seen
    assert started(made) == [FIRST, SECOND] and len(check.planned) == 1
    for once in ("clear the drafts", "run the check", "stop old", "write snapshot.json"):
        assert seen.count(once) == 1, once


@holds("test_gate_journal_gaps::test_s173_23_only_the_first_of_two_launches_names")
def test_s173_23_only_the_first_names_the_session_that_died() -> None:
    made = two()
    dead = dying(made)
    found = only(made)
    assert found.decision.action is Action.SESSION_DEAD and started(made) == [FIRST, SECOND]
    assert found.decision.reason.count(dead.summary()) == 1 and "; also session " in found.decision.reason


@holds("test_gate_journal_gaps::test_s173_23_a_second")
def test_s173_23_a_second_launch_that_leads_names_no_death() -> None:
    made = two()
    dying(made)
    raced(made, 5)
    found = only(made)
    assert (found.decision.action, found.session) == (Action.LAUNCH, SECOND)


def dying(made: LaunchWorld) -> Dead:
    dead = Dead("s1", None, 3, False, "gone", Deaths(1, NOW - HOUR))
    made.world.launches.kept = Launches(launched("s1", "NEW #9"), ())
    made.world.sessions.dead = dead
    return dead


@holds("test_gate_journal_gaps::test_s173_23_two")
def test_s173_23_two_hand_offs_share_one_read_again() -> None:
    four, five = (WatchRow("ISSUES", REPO, f"HANDOFF_DUE #{n}", True) for n in (4, 5))
    made = handing(four, five, max_sessions=2)
    reads = [[four, five], [four, five]]
    made.world.github.source = Rereading(made.world.state, reads)
    only(made)
    assert started(made) == [FIRST, SECOND] and reads == []


def test_s173_23_a_second_hand_off_no_longer_due_is_named_and_the_first_starts() -> None:
    four, five = (WatchRow("ISSUES", REPO, f"HANDOFF_DUE #{n}", True) for n in (4, 5))
    made = handing(four, five, max_sessions=2)
    made.world.github.source = Rereading(made.world.state, [[four], [four, five]])
    found = only(made)
    assert started(made) == [FIRST] and "; HANDOFF_DUE #5 read again: no longer due" in found.decision.reason


def test_s173_23_a_session_whose_process_start_is_unread_is_still_recorded() -> None:
    made = two()
    made.starts.process_read = False
    only(made)
    kept = made.world.launches.kept
    assert kept is not None and [o.session for o in (*kept.others, kept.newest)] == [FIRST, SECOND]
    assert kept.newest.process is not None and kept.newest.process.started is None
