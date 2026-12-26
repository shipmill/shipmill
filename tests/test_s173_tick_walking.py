"""Spec 173, slice 16: a tick's change check, sweep and walk (`reconcile/walking.py`, steps 29 to 32): what it reads,
what it does to the hands, and the files it leaves. The reasons to walk, each alone, are in
`test_s173_tick_changes.py`, and the walk's own rules in `reconcile/walk.py`'s tests. `holds` names the old
whole-tick cases each test holds"""

import datetime as dt
from dataclasses import replace
from pathlib import Path

import pytest

from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.change_check import BASE_READ, Changes, Marker, Pull
from shipmill.domain.gate.depends import ListedPull
from shipmill.domain.gate.gate_records import Action, End, Hand, Handed, Head, WaitedItem
from shipmill.domain.gate.gate_session import GateSession
from shipmill.domain.gate.item_identity import item_key
from shipmill.domain.gate.launch import Launches
from shipmill.domain.gate.session_state import Dead, Deaths
from shipmill.domain.gate.sweep_writes import Notice, Proposals
from shipmill.domain.gate.walk_records import Cursor, ListedMark, Questions, SweepFailed, Swept
from shipmill.domain.gate.watch_row import WatchRow
from shipmill.domain.items.label import Labels
from shipmill.domain.reference import ItemRef
from shipmill.policy.agents import Mode
from shipmill.reconcile.tick import tick
from shipmill.reconcile.walking import SweepError

from .old_cases import holds
from .tick_world import (
    HOUR,
    MINUTE,
    NOW,
    REPO,
    Asking,
    Did,
    Failing,
    NoHands,
    World,
    an_issue,
    calm,
    config,
    ended,
    hand,
    issue,
    launched,
    listed,
    moved,
    ready,
    runs,
    walk_of,
)

S0, S1 = GateSession("s0"), GateSession("s1")
ISSUE = "ISSUES NEW #3"
PULL = "PRS_OPEN #8"
OLD, NEW = Head("a" * 40, "SUCCESS"), Head("b" * 40, "SUCCESS")


# -- no change


@holds(
    "test_gate_walk::test_s046_1",
    "test_gate_in_flight::test_s048_23",
    "test_gate_auth::test_a_tick_with_nothing_to_launch",
    "test_gate_plugin::test_a_tick_that_launches_nothing",
    "test_hooks_selftest::test_s026_16_a_tick_that_launches_nothing",
    "test_gate_headless::test_d21_an_interactive_tick_that_launches_nothing",
)
def test_a_tick_with_no_change_reads_the_change_check_alone_and_leaves_its_cursor() -> None:
    world = calm()
    found = ended(tick(world.ports(), world.given())).decision
    assert (found.action, found.reason) == (Action.QUIET, "no change since 2026-10-04T11:00+00:00")
    reads = [s for s in world.seen if s.startswith(("change", "tier", "sweep", "login", "github", "hooks"))]
    assert reads == ["change check"]
    assert walk_of(world).cursor is None and walk_of(world).swept is None


@holds("test_gate_walk::test_s046_19", "test_gate_precheck::test_s103_11_walk_and_sweep")
@pytest.mark.parametrize("flag", ["walk", "sweep"])
def test_a_flag_walks_with_no_change(flag: str) -> None:
    world = calm()
    ended(tick(world.ports(), world.given(walk=flag == "walk", sweep=flag == "sweep")))
    assert "tier 6" in world.seen and ("sweep" in world.seen) is (flag == "sweep")


@holds(
    "test_questions_limit::test_s120_7_a_tick_with_no_change",
    "test_questions_limit::test_s120_7_a_limit_the_config",
    "test_questions_limit::test_s120_4_an_unchanged",
)
@pytest.mark.parametrize(("limit", "said"), [(1, True), (2, False), (None, False)])
def test_a_tick_with_no_change_repeats_the_questions_limit_the_config_still_sets(limit: int | None, said: bool) -> None:
    world = calm()
    world.agents = replace(config(), questions=limit)
    world.files.questions_kept = kept = Questions(1, (5,))
    found = ended(tick(world.ports(), world.given())).decision
    assert (kept.line() in found.reason) is said
    assert found.walk is not None and (found.walk.said.questions == kept) is said


# -- the sweep


@holds(
    "test_gate_walk::test_s046_8",
    "test_gate_walk::test_s112_12",
    "test_gate_walk::test_s112_15",
    "test_gate_backoff::",
)
def test_a_due_sweep_is_read_first_kept_and_ends_a_back_off() -> None:
    world = calm()
    world.files.swept_kept = Swept(NOW - 48 * HOUR, (), None)
    world.files.failed = SweepFailed(NOW - 40 * HOUR, 1, "HTTP 502")
    world.state.swept = [WatchRow("PLANS", REPO, "2 plans", False)]
    ended(tick(world.ports(), world.given()))
    assert world.seen.index("sweep") < world.seen.index("tier 1")
    assert world.files.swept_kept == Swept(NOW, tuple(world.state.swept), None)
    assert world.files.failed is None


@holds("test_gate_walk::test_s112_13", "test_gate_walk::test_s046_11")
def test_a_failed_sweep_fails_the_tick_and_is_counted_with_nothing_else_written() -> None:
    world = moved(calm())
    world.files.swept_kept = before = Swept(NOW - 48 * HOUR, (), None)
    error = ShipmillError("HTTP 502\nmore", "wait")
    world.github.source = Failing(world.state, error)
    ports = world.ports()
    for count in (1, 2):
        with pytest.raises(SweepError) as failed:
            tick(ports, world.given())
        assert (str(failed.value), failed.value.fix) == ("HTTP 502\nmore", "wait")
        assert world.files.failed == SweepFailed(NOW, count, "HTTP 502")
        world.files.failed = replace(world.files.failed, at=NOW - 5 * HOUR)
    assert world.files.swept_kept == before
    assert not {"write the walk", "write proposed.json", "write sweep.json", "tier 1"} & set(world.seen)


@holds("test_gate_walk::test_s112_16", "test_gate_precheck::test_s112_14")
@pytest.mark.parametrize("known", [Swept(NOW - 48 * HOUR, (), None), None])
def test_a_sweep_that_backs_off_is_said_and_the_walk_reads_the_last_rows(known: Swept | None) -> None:
    world = moved(calm())
    world.files.swept_kept = known
    world.files.failed = SweepFailed(NOW - MINUTE, 3, "HTTP 502")
    found = ended(tick(world.ports(), world.given())).decision
    assert found.walk is not None and found.walk.said.run.backoff is not None
    assert (found.walk.said.run.backoff.until, found.walk.said.run.backoff.count) == (NOW + 59 * MINUTE, 3)
    assert "sweep" not in world.seen and "tier 6" in world.seen
    assert "write sweep.json" not in world.seen


@holds("test_proposed_on_change::test_s047_21_s060_16_the_first", "test_permission_notice::test_s060_8")
@pytest.mark.parametrize("walks", [False, True])
def test_the_two_due_writes_are_kept_in_the_last_sweeps_record(walks: bool) -> None:
    """D-171: they run on a change of the version or the config, sweep or none"""
    world = moved(calm()) if walks else calm()
    proposals, notice = Proposals((), "HTTP 502"), Notice(("filed #4",))
    world.github.due.proposal = Did(proposals, "upgrades failed: HTTP 502")
    world.github.due.notice = Did(notice, "permissions: filed #4")
    found = ended(tick(world.ports(), world.given())).decision
    assert world.files.swept_kept == Swept(NOW, (), None, proposals, notice)
    assert found.walk is not None
    assert (found.walk.said.upgrades, found.walk.said.permissions) == (
        "upgrades failed: HTTP 502",
        "permissions: filed #4",
    )
    assert world.seen.index("write proposed.json") < world.seen.index("write sweep.json")


def test_one_due_write_leaves_the_others_record_as_it_was() -> None:
    world, notice = calm(), Notice(("filed #4",))
    world.files.swept_kept = Swept(NOW, (), None, permissions=notice)
    world.github.due.proposal = Did(Proposals(()), "none")
    tick(world.ports(), world.given())
    assert world.files.swept_kept == Swept(NOW, (), None, Proposals(()), notice)


# -- the hands, once their sessions' ends are read


def after(*hands: tuple[str, Hand], end: End = End.OK, dead: Dead | None = None) -> World:
    """The tick after `s1`, whose log says that end, with those hands on record"""
    world = calm()
    world.launches.kept = Launches(launched("s1"))
    world.hands.kept = Handed(dict(hands))
    world.sessions.ends["s1"] = end
    world.sessions.dead = dead
    return world


def died(count: int = 1, end: End = End.ERROR) -> Dead:
    return Dead("s1", Path("/log"), 40, False, "boom", Deaths(count, NOW - HOUR), end=end)


@holds(
    "test_gate_ends::test_s089_2_a_headless",
    "test_gate_ends::test_s089_2_a_quiet",
)
def test_a_sessions_end_is_recorded_on_every_hand_it_had_and_no_other() -> None:
    world = after((ISSUE, hand()), ("ISSUES NEW #4", hand()), ("ISSUES NEW #5", hand("s0", ended=End.OK)))
    tick(world.ports(), world.given())
    kept = walk_of(world).handed.hands
    assert {k: h.ended for k, h in kept.items()} == {ISSUE: End.OK, "ISSUES NEW #4": End.OK, "ISSUES NEW #5": End.OK}


@holds("test_gate_ends::test_s089_2_an_interactive")
def test_an_interactive_gates_hands_get_no_end() -> None:
    world = after((ISSUE, hand()))
    world.agents = config(Mode.INTERACTIVE)
    tick(world.ports(), world.given())
    assert walk_of(world).handed.hands[ISSUE].ended is None


@holds("test_gate_walk::test_s046_15", "test_gate_walk::test_s046_2_a_dead", "test_gate_auth::test_a_session_that_ran")
def test_an_interactive_death_hands_its_item_again_and_an_end_that_ran_does_not() -> None:
    world = after((ISSUE, hand()), dead=died(end=End.ERROR))
    world.agents = config(Mode.INTERACTIVE)
    world.state.tiers[6] = [issue(3)]
    assert ready(tick(world.ports(), world.given())).decision.action is Action.LAUNCH
    ran = moved(after((ISSUE, hand())))
    ran.agents = config(Mode.INTERACTIVE)
    ran.state.tiers[6] = [issue(3)]
    assert ended(tick(ran.ports(), ran.given())).decision.action is Action.UNCHANGED


@holds("test_gate_auth::test_a_third_dead_interactive")
def test_at_its_streak_an_interactive_death_keeps_its_hand() -> None:
    world = moved(after((ISSUE, hand()), dead=died(3)))
    world.agents = config(Mode.INTERACTIVE)
    world.state.tiers[6] = [issue(3)]
    found = ended(tick(world.ports(), world.given())).decision
    assert found.action is Action.SESSION_DEAD


@holds("test_gate::test_a_launch_is_recorded")
@pytest.mark.parametrize(("hours", "held"), [(1, True), (25, False)])
def test_with_no_hands_on_record_the_last_launch_still_holds_its_item(hours: int, held: bool) -> None:
    """A gate from before `handed.json` names its launch in `gate.json` alone"""
    world = moved(calm())
    row = WatchRow("INCIDENT_OPEN", "#9", "down", True)
    world.launches.kept = Launches(replace(launched("s1", minutes=hours * 60), fingerprint=item_key(row)))
    world.state.tiers[1] = [row]
    ports = replace(world.ports(), files=NoHands(world.seen, world.hands, cursor_kept=world.files.cursor_kept))
    found = tick(ports, world.given()).decision
    assert (found.action is Action.UNCHANGED) is held


@holds("test_gate_real_ticks::test_a_dead_sessions")
@holds("test_session_network_end::test_a_network_end", "test_gate_auth::test_a_quick_session")
@pytest.mark.parametrize(
    ("end", "errors", "walks"), [(End.ERROR, 3, False), (End.LIMIT, None, True), (End.OK, 0, False)]
)
def test_an_end_acts_on_its_hand_once(end: End, errors: int | None, walks: bool) -> None:
    """S-089-11: an error end backs its item off by the run before it; a limit's drops the hand, so the tick walks"""
    world = after((ISSUE, hand(errors=0)), end=end, dead=None if end is End.OK else died(3, end))
    ended(tick(world.ports(), world.given()))
    kept = walk_of(world).handed.hands.get(ISSUE)
    assert (None if kept is None else kept.errors) == errors
    assert ("tier 6" in world.seen) is walks


@holds("test_gate_outside_ends::test_s095_9_the_tick")
def test_an_end_that_never_reached_github_walks_once() -> None:
    world = after((ISSUE, hand()), end=End.NO_GITHUB, dead=died(end=End.NO_GITHUB))
    tick(world.ports(), world.given())
    assert "tier 6" in world.seen


@holds(
    "test_gate_max_sessions::test_s116_7_the_live",
    "test_gate_max_sessions::test_s116_8_a_tick_beside",
    "test_gate_max_sessions::test_s116_7_a_live_sessions",
)
def test_a_live_sessions_hands_get_no_end_and_stay_past_retry_hours() -> None:
    world = moved(after((ISSUE, hand("s2", hours=30))))
    live = launched("s2", minutes=30 * 60, pid=8)
    world.agents = config(max_sessions=3)
    world.launches.kept = Launches(launched("s1"), (live,))
    world.machine.runs["s2"] = runs(live)
    world.sessions.ends["s2"] = End.ERROR
    world.state.tiers[6] = [issue(3)]
    assert ended(tick(world.ports(), world.given())).decision.action is Action.UNCHANGED
    assert walk_of(world).handed.hands == {ISSUE: hand("s2", hours=30)}


# -- a question an ended session left, and what a hand waits on


def asked_pull(world: World) -> None:
    world.state.found = Changes("sig", pulls={8: Pull(OLD, NOW, asked=True)})


@holds("test_gate_hands::test_1447")
@pytest.mark.parametrize(("session", "dropped"), [("s1", True), ("s0", False)])
def test_a_pull_request_the_ended_session_left_a_question_on_loses_its_hand(session: str, dropped: bool) -> None:
    world = after((PULL, hand(session, head=OLD, ended=End.OK)))
    asked_pull(world)
    tick(world.ports(), world.given())
    assert (PULL not in walk_of(world).handed.hands) is dropped


@holds("test_parked_wakes::test_s092_3", "test_parked_wakes::test_s092_4", "test_gate_parked_holds::test_s092_18")
@pytest.mark.parametrize(
    ("updated", "walks"), [(NOW, True), (NOW - 3 * HOUR, False), (None, False)], ids=["moved", "same", "null"]
)
def test_an_idle_hand_wakes_when_the_item_it_waits_on_moves(updated: dt.datetime | None, walks: bool) -> None:
    world, item = calm(), ItemRef("acme/lib", 12)
    world.hands.kept = Handed({ISSUE: hand(hours=2, idle=True, ended=End.OK, waits=item)})
    if updated is not None:
        world.state.items[item] = WaitedItem(updated, closed=False)
    tick(world.ports(), world.given())
    assert ("tier 6" in world.seen) is walks


@holds("test_gate_parked_holds::test_s092_17", "test_gate_uncovered::test_a_dry_runs_listing")
def test_what_the_hands_and_pull_requests_wait_on_is_one_read_and_none_without_any() -> None:
    world = calm()
    asked: list[tuple[ItemRef, ...]] = []
    world.github.source = Asking(world.state, asked)
    tick(world.ports(), world.given())
    assert asked == []
    world.hands.kept = Handed({ISSUE: hand(idle=True, ended=End.OK, waits=ItemRef("acme/lib", 12))})
    world.github.pulled = (ListedPull(8, (ItemRef("acme/lib", 4), ItemRef("acme/lib", 12)), Labels(), ()),)
    tick(world.ports(), world.given())
    both = (ItemRef("acme/lib", 4), ItemRef("acme/lib", 12))
    assert asked == [both]
    tick(world.ports(), world.given(dry_run=True, walk=True))  # its listing reads them no second time
    assert asked == [both, both]


@holds(
    "test_gate_parked_holds::test_s092_19", "test_gate_parked_holds::test_s092_20", "test_gate_uncovered::test_a_linked"
)
@pytest.mark.parametrize(("linked", "walks"), [({5}, True), ({6}, False), (set(), False)])
def test_a_closed_issue_walks_only_when_a_kept_reading_links_it(linked: set[int], walks: bool) -> None:
    world = calm()
    world.state.found = Changes("sig", closed=(5,))
    world.files.links = frozenset(linked)
    world.files.mark = ListedMark(NOW - HOUR, frozenset())
    world.lists(an_issue(3, NOW - 2 * HOUR))
    tick(world.ports(), world.given())
    assert ("tier 6" in world.seen) is walks


@holds("test_gate_waits_on::test_s089_12", "test_parked_wakes::test_s092_2")
def test_a_hand_past_retry_hours_reads_its_marker_and_turns_idle() -> None:
    world, item = calm(), ItemRef("acme/lib", 12)
    world.hands.kept = Handed({ISSUE: hand(hours=30, ended=End.OK)})
    world.state.tiers[6] = [issue(3)]
    world.state.updated[3] = NOW - 40 * HOUR
    world.state.markers[3] = Marker(item, WaitedItem(NOW - 40 * HOUR, closed=False))
    found = ended(tick(world.ports(), world.given())).decision
    kept = walk_of(world).handed.hands[ISSUE]
    assert (found.action, kept.idle, kept.waits) == (Action.UNCHANGED, True, item)


# -- the tick's two walks, and the files a walk leaves


@holds(
    "test_gate_walk::test_s046_4_a_walk",
    "test_gate_walk::test_s046_5_an",
    "test_gate_walk::test_s046_14",
    "test_gate_walk::test_926",
)
def test_a_walk_that_read_every_tier_drops_the_hand_of_an_item_it_no_longer_finds() -> None:
    world = moved(calm())
    world.hands.kept = Handed({ISSUE: hand(ended=End.OK), "ISSUES NEW #4": hand(ended=End.OK)})
    world.state.tiers[6] = [issue(3)]
    assert ended(tick(world.ports(), world.given())).decision.action is Action.UNCHANGED
    assert set(walk_of(world).handed.hands) == {ISSUE}
    cursor = walk_of(world).cursor
    assert cursor is not None and (cursor.at, cursor.signature) == (NOW - 5 * MINUTE, "sig")


def test_a_walk_that_stopped_at_an_item_keeps_the_hands_of_the_tiers_below() -> None:
    world = moved(calm())
    world.hands.kept = Handed({"ISSUES NEW #4": hand(ended=End.OK)})
    world.state.tiers[1] = [WatchRow("INCIDENT_OPEN", "#9", "down", True)]
    found = ready(tick(world.ports(), world.given()))
    assert set(found.walked.handed.hands) == {"ISSUES NEW #4"}
    assert "tier 6" not in world.seen


@holds("test_base_red_row::")
@pytest.mark.parametrize(("last", "reads"), [(True, True), (None, True), (False, False)])
def test_the_default_branch_is_read_again_until_its_last_reading_was_green(last: bool | None, reads: bool) -> None:
    world = moved(calm())
    assert world.files.cursor_kept is not None
    world.files.cursor_kept = replace(world.files.cursor_kept, base_red=last)
    world.state.found = replace(world.state.found, known={BASE_READ: False})
    ended(tick(world.ports(), world.given()))
    assert walk_of(world).changes.known[BASE_READ] is reads
    cursor = walk_of(world).cursor
    assert cursor is not None and cursor.base_red is False


@holds(
    "test_tier_skip_every_repo::test_s131_1",
    "test_tier_skip_every_repo::test_s131_2",
    "test_state_from_labels::test_s123_5",
    "test_state_from_labels::test_s123_6",
)
def test_tiers_4_and_6_are_read_only_when_the_list_shows_an_item_due() -> None:
    world = moved(calm())
    world.files.mark = ListedMark(NOW - HOUR, frozenset({3}))
    world.hands.kept = Handed({ISSUE: hand(ended=End.OK)})
    world.lists(an_issue(3, NOW - 2 * HOUR))
    tick(world.ports(), world.given())
    assert not {"tier 4", "tier 6"} & set(world.seen) and world.seen.count("list") == 1
    skipped = walk_of(world)
    assert (skipped.listed, skipped.unlisted, set(skipped.handed.hands)) == (None, False, {ISSUE})
    world.lists(an_issue(3, NOW))
    tick(world.ports(), world.given())
    assert {"tier 4", "tier 6"} <= set(world.seen)
    assert walk_of(world).listed == ListedMark(NOW - 5 * MINUTE, frozenset({3}))


@holds("test_tier_skip_every_repo::")
@holds("test_state_from_labels::test_s123_6_a_skip")
def test_a_walk_that_hands_from_a_listed_tier_drops_the_list_mark() -> None:
    world = moved(calm())
    world.lists(an_issue(3, NOW))
    world.state.tiers[6] = [issue(3)]
    found = ready(tick(world.ports(), world.given())).walked
    assert (found.listed, found.unlisted) == (None, True)


@holds("test_s141_listing::", "test_s141_queue::", "test_s149_walk_items::")
def test_a_dry_runs_listing_walks_twice_over_one_read_of_each_tier() -> None:
    world = calm()
    world.lists(an_issue(3, NOW - 2 * HOUR), an_issue(4, NOW - 2 * HOUR))
    world.state.tiers[6] = [issue(3), issue(4)]
    found = ended(tick(world.ports(), world.given(dry_run=True, walk=True))).decision
    assert found.walk is not None and found.walk.listing is not None and found.walk.items is not None
    (met,) = world.github.met
    assert (sorted(met.trace), len(met.listed.more)) == ([3, 4], 1)
    assert world.seen.count("tier 6") == 1 and world.seen.count("list") == 1
    real = calm()
    real.lists()
    walk = ended(tick(real.ports(), real.given(walk=True))).decision.walk
    assert walk is not None and walk.listing is None and walk.items is not None


@holds("test_gate_waiting::test_s003_10_after")
def test_a_finished_session_is_named_for_the_launch_to_stop() -> None:
    world = moved(calm())
    world.sessions.found = (listed("a", "done"),)
    world.state.tiers[6] = [issue(3)]
    handing = ready(tick(world.ports(), world.given())).decision.handing
    assert handing is not None and handing.finished == ("a",)


@pytest.mark.parametrize(("updated", "walks"), [(NOW, True), (NOW - 3 * HOUR, False)], ids=["since", "before"])
def test_an_item_a_pull_request_depends_on_makes_the_tick_walk_once_it_moves(updated: dt.datetime, walks: bool) -> None:
    world, item = calm(), ItemRef("acme/lib", 12)
    world.github.pulled = (ListedPull(8, (item,), Labels(), ()),)
    world.state.found = Changes("sig", pulls={8: Pull(OLD, NOW - 3 * HOUR)})
    world.state.items[item] = WaitedItem(updated, closed=False)
    tick(world.ports(), world.given())
    assert ("tier 6" in world.seen) is walks


@pytest.mark.parametrize(("until", "reads"), [(NOW, True), (None, False)], ids=["a claim lapsed", "none did"])
def test_a_lapsed_claim_has_tiers_4_and_6_read_whatever_the_list_shows(until: dt.datetime | None, reads: bool) -> None:
    world = moved(calm())
    world.files.cursor_kept = Cursor(NOW - HOUR, "sig", base_red=False, claims_until=until)
    world.files.mark = ListedMark(NOW - HOUR, frozenset({4}))
    world.lists(an_issue(4, NOW - 2 * HOUR))
    tick(world.ports(), world.given())
    assert ("tier 6" in world.seen) is reads


def test_a_question_on_a_pull_request_leaves_the_hand_of_a_session_that_died() -> None:
    held = hand("s1", head=OLD, ended=End.ERROR, errors=1, until=NOW + HOUR)
    world = after((PULL, held), end=End.ERROR, dead=died())
    asked_pull(world)
    world.state.tiers[3] = [WatchRow("PRS_OPEN", REPO, "#8", False, ((8, OLD.sha),), "land")]
    tick(world.ports(), world.given())
    assert PULL in walk_of(world).handed.hands


def test_a_sweep_asked_for_says_no_back_off() -> None:
    """S-112-15"""
    world = calm()
    world.files.swept_kept = Swept(NOW - 48 * HOUR, (), None)
    world.files.failed = SweepFailed(NOW - MINUTE, 3, "HTTP 502")
    found = ended(tick(world.ports(), world.given(sweep=True))).decision
    assert found.walk is not None and "sweep" in world.seen
    assert (found.walk.said.run.sweep, found.walk.said.run.backoff) == (True, None)


@pytest.mark.parametrize("last", [True, False, None])
def test_a_walk_that_stopped_before_tier_2_keeps_the_last_reading_of_the_default_branch(last: bool | None) -> None:
    world = moved(calm())
    world.files.cursor_kept = Cursor(NOW - HOUR, "sig", base_red=last)
    world.state.tiers[1] = [WatchRow("INCIDENT_OPEN", "#9", "down", True)]
    cursor = ready(tick(world.ports(), world.given())).walked.cursor
    assert cursor is not None and cursor.base_red is last and "tier 2" not in world.seen


def test_a_walk_that_read_one_listed_tier_alone_leaves_the_list_mark_as_it_was() -> None:
    world = moved(calm())
    world.lists(an_issue(3, NOW))
    world.state.swept = [WatchRow("UPSTREAM_DUE", REPO, "due", True)]
    found = ready(tick(world.ports(), world.given(sweep=True))).walked
    assert "tier 4" in world.seen and "tier 6" not in world.seen
    assert (found.listed, found.unlisted) == (None, False)


def test_an_open_pull_request_of_the_repo_is_read_once_though_another_depends_on_it() -> None:
    """S-092-17: the change check read it"""
    world, asked = calm(), list[tuple[ItemRef, ...]]()
    world.state.found = replace(world.state.found, pulls={8: Pull(OLD, NOW), 9: Pull(NEW, NOW)})
    world.github.source = Asking(world.state, asked)
    world.github.pulled = (ListedPull(8, (ItemRef(REPO, 9), ItemRef(REPO, 12)), Labels(), ()),)
    tick(world.ports(), world.given())
    assert asked == [(ItemRef(REPO, 12),)]
