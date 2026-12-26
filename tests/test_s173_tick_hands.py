"""Spec 173, slice 16: which subjects a tick's walk hands, by what became of the hand each one had: idle with nothing
changed, due again after idle_days, free once what it waited on closed, held by the questions limit. `holds` names
the old whole-tick cases each test holds"""

import datetime as dt
from dataclasses import replace
from pathlib import Path

import pytest

from shipmill.domain.gate.change_check import Changes, Pull
from shipmill.domain.gate.decision import TickDecision
from shipmill.domain.gate.depends import ListedPull
from shipmill.domain.gate.gate_records import Action, End, Hand, Handed, Head, WaitedItem
from shipmill.domain.gate.item_identity import item_key
from shipmill.domain.gate.launch import Launches
from shipmill.domain.gate.session_state import Dead, Deaths
from shipmill.domain.gate.walk_records import Questions, Swept
from shipmill.domain.gate.watch_row import WatchRow
from shipmill.domain.items.label import Labels
from shipmill.domain.items.listing import Blocker
from shipmill.domain.reference import ItemRef
from shipmill.policy.agents import Mode
from shipmill.policy.autonomy import Autonomy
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
    hand,
    issue,
    launched,
    moved,
    runs,
    walk_of,
)

ISSUE, PULL = "ISSUES NEW #3", "PRS_OPEN #8"
OLD, NEW = Head("a" * 40, "SUCCESS"), Head("b" * 40, "SUCCESS")
INCIDENT = WatchRow("INCIDENT_OPEN", "#9", "down", True)
LAND_DUE = WatchRow("LAND_DUE", "#8", "Deploy: the land window is open; queued since 07:00 UTC", False)
LIB = ItemRef("acme/lib", 12)


def pull_row(number: int = 8, head: Head = OLD) -> WatchRow:
    return WatchRow("PRS_OPEN", REPO, f"#{number}", False, ((number, head.sha),), "land")


def decided(world: World) -> TickDecision:
    return tick(world.ports(), world.given()).decision


def one_issue(found: Hand, wrote: dt.datetime) -> World:
    """Issue #3, last written on then, that had that hand"""
    world = moved(calm())
    world.hands.kept = Handed({ISSUE: found})
    world.state.tiers[6] = [issue(3)]
    world.state.updated[3] = wrote
    return world


def one_pull(found: Hand, head: Head = OLD, wrote: dt.datetime | None = None, conflicting: bool = False) -> World:
    """Pull request #8 at that head, that had that hand"""
    world = moved(calm())
    world.hands.kept = Handed({PULL: found})
    world.state.tiers[3] = [pull_row(head=head)]
    read = Pull(head, found.at - HOUR if wrote is None else wrote, conflicting=conflicting)
    world.state.found = replace(world.state.found, pulls={8: read})
    return world


# -- nothing changed since the hand


@holds(
    "test_gate_hands::test_s061_4",
    "test_gate_hands::test_s061_10",
    "test_gate_hands::test_s061_8",
    "test_idle_wake::test_s092_8_with_idle_days_0_a_walk",
)
def test_an_issue_nobody_wrote_on_since_its_hand_turns_idle_once_retry_hours_passed() -> None:
    world = one_issue(hand("s0", hours=30, ended=End.OK), NOW - 40 * HOUR)
    found = decided(world)
    assert found.action is Action.UNCHANGED
    assert "went to session s0, which wrote nothing on it; it waits for a change" in found.reason
    assert walk_of(world).handed.hands[ISSUE].idle


@holds("test_gate_hands::test_s061_6")
@pytest.mark.parametrize("wrote", [NOW - HOUR, None], ids=["written on", "GitHub gives no date"])
def test_an_issue_somebody_wrote_on_since_its_hand_is_handed_again(wrote: dt.datetime | None) -> None:
    world = one_issue(hand("s0", hours=30, ended=End.OK), NOW - HOUR)
    if wrote is None:
        world.state.updated.clear()
    assert decided(world).action is Action.LAUNCH


@holds("test_gate_hands::test_s061_7")
@pytest.mark.parametrize(("hours", "asked"), [(30, [(3, 4)]), (1, [])], ids=["past retry hours", "within them"])
def test_when_issues_were_written_on_is_one_read_and_none_within_retry_hours(
    hours: int, asked: list[tuple[int, ...]]
) -> None:
    world = moved(calm())
    world.state.tiers[6] = [WatchRow("ISSUES", REPO, "NEW #3 #4", True)]
    world.hands.kept = Handed({ISSUE: hand("s0", hours=hours), "ISSUES NEW #4": hand("s0", hours=hours)})
    decided(world)
    assert world.state.dated == asked


@holds("test_gate_hands::test_s061_3")
def test_an_item_whose_every_subject_is_held_names_when_the_first_is_handed_again() -> None:
    world = moved(calm())
    world.state.tiers[6] = [WatchRow("ISSUES", REPO, "NEW #3 #4", True)]
    world.hands.kept = Handed({ISSUE: hand("s0"), "ISSUES NEW #4": hand("s9")})
    found = decided(world)
    again = (NOW + 23 * HOUR).isoformat(timespec="minutes")
    assert found.action is Action.UNCHANGED
    assert f"(tier 6), went to session s0; retried after {again};" in found.reason


@holds("test_gate_hands::test_s061_9")
def test_an_idle_hand_goes_once_a_walk_of_every_tier_finds_its_subject_nowhere() -> None:
    world = one_issue(hand("s0", hours=30, idle=True, ended=End.OK), NOW - 40 * HOUR)
    world.hands.kept = Handed({**world.hands.kept.hands, "ISSUES NEW #4": hand("s0", hours=30, idle=True)})
    decided(world)
    assert set(walk_of(world).handed.hands) == {ISSUE}


@holds(
    "test_gate_hands::test_s061_5",
    "test_gate_ended_hands::test_s089_3",
    "test_gate_ended_hands::test_s089_14_an_ok_end_leaves",
)
def test_a_pull_request_at_the_head_its_hand_had_turns_idle_and_a_new_head_is_handed() -> None:
    world = one_pull(hand("s0", hours=30, head=OLD, ended=End.OK))
    assert decided(world).action is Action.UNCHANGED
    assert walk_of(world).handed.hands[PULL].idle
    assert decided(one_pull(hand("s0", hours=30, head=OLD, ended=End.OK), NEW)).action is Action.LAUNCH


@holds("test_conflict_never_idle::")
def test_a_pull_request_that_conflicts_is_handed_again_with_nothing_changed() -> None:
    """D-168"""
    assert decided(one_pull(hand("s0", hours=30, head=OLD, ended=End.OK), conflicting=True)).action is Action.LAUNCH


@holds("test_gate_ended_hands::test_s089_14_an_ok_end_holds")
@pytest.mark.parametrize(("hours", "action"), [(1, Action.UNCHANGED), (24, Action.LAUNCH)])
def test_an_item_with_no_subject_is_held_for_retry_hours_alone(hours: int, action: Action) -> None:
    world = moved(calm())
    world.state.tiers[1] = [INCIDENT]
    world.hands.kept = Handed({item_key(INCIDENT): hand("s0", hours=hours, ended=End.OK)})
    assert decided(world).action is action


@holds("test_gate_ended_hands::test_s089_4")
def test_a_hold_after_deaths_outlives_a_later_session_on_another_item() -> None:
    """Dropped then, two items that take turns to die would never reach their streak"""
    world, key = moved(calm()), item_key(INCIDENT)
    world.state.tiers[1] = [INCIDENT]
    world.state.tiers[6] = [issue(3)]
    world.hands.logs["s1"] = NOW - MINUTE
    capped = hand("s0", ended=End.ERROR)
    world.hands.kept = Handed({key: capped, ISSUE: hand("s1", hours=0.5)})
    world.launches.kept = Launches(launched("s1", minutes=30))
    world.sessions.ends["s1"] = End.ERROR
    world.sessions.dead = Dead("s1", Path("/log"), 40, False, "boom", Deaths(1, NOW - HOUR), end=End.ERROR)
    assert decided(world).action is Action.SESSION_DEAD
    kept = walk_of(world).handed.hands
    assert (kept[key], kept[ISSUE].errors) == (capped, 1)


# -- an idle hand, idle_days old


@holds(
    "test_idle_wake::test_s092_10",
    "test_idle_wake::test_s092_5",
    "test_idle_wake::test_s092_7",
    "test_idle_wake::test_s092_8_with_idle_days_0_no",
    "test_idle_wake::test_s092_9",
)
@pytest.mark.parametrize(
    ("days", "idle_days", "wake", "wakes"),
    [(3, 3, False, True), (2.9, 3, False, False), (2, 2, False, True), (400, 0, False, False), (30, 3, True, False)],
    ids=["3 days", "not yet", "the key's days", "turned off", "woken once"],
)
def test_an_idle_subject_is_handed_once_more_after_idle_days(
    days: float, idle_days: int, wake: bool, wakes: bool
) -> None:
    """With nothing else changed, so the due hand itself is what makes the tick walk"""
    world = one_issue(hand("s0", hours=days * 24, idle=True, ended=End.OK, wake=wake), NOW - 500 * 24 * HOUR)
    world.state.found = Changes("sig")
    world.agents = replace(config(), idle_days=idle_days)
    found = decided(world)
    assert ("tier 6" in world.seen) is wakes
    assert found.action is (Action.LAUNCH if wakes else Action.QUIET)
    if wakes:
        assert found.handing is not None and found.handing.idle == ((3, int(days)),)


# -- what a subject waited on closed


@holds("test_pr_waits_wake::test_s137_7", "test_pr_waits_wake::test_s137_8", "test_pr_waits_wake::test_s137_9")
@pytest.mark.parametrize("past", [False, True], ids=["within retry hours", "past them"])
@pytest.mark.parametrize(
    ("first", "last", "freed"),
    [(-1, 0.5, True), (-2, -1, False), (0.5, None, False)],
    ids=["the last closed after the hand", "all closed before it", "one still open"],
)
def test_a_pull_request_is_free_once_all_it_depends_on_closed_after_its_hand(
    past: bool, first: float, last: float | None, freed: bool
) -> None:
    given, own = hand("s0", hours=30 if past else 2, head=OLD, ended=End.OK), ItemRef(REPO, 40)
    world = one_pull(given)
    world.github.pulled = (ListedPull(8, (LIB, own), Labels(), ()),)

    def closed(hours: float) -> WaitedItem:
        return WaitedItem(given.at + hours * HOUR, True, given.at + hours * HOUR)

    world.state.items[LIB] = closed(first)
    world.state.items[own] = WaitedItem(NOW, False) if last is None else closed(last)
    found = decided(world)
    assert found.action is (Action.LAUNCH if freed else Action.UNCHANGED)
    if not freed:
        assert walk_of(world).handed.hands[PULL].idle is past


@holds(
    "test_pr_waits_wake::test_s137_10",
    "test_pr_waits_wake::test_s137_11",
    "test_pr_waits_wake::test_s137_12",
    "test_pr_waits_wake::test_s137_13",
)
@pytest.mark.parametrize(
    ("rollup", "end", "action", "names"),
    [
        ("SUCCESS", End.OK, Action.LAUNCH, False),
        ("FAILURE", End.OK, Action.LAUNCH, False),
        ("PENDING", End.OK, Action.UNCHANGED, True),
        (None, End.OK, Action.UNCHANGED, True),
        ("SUCCESS", None, Action.UNCHANGED, False),
        ("SUCCESS", End.ERROR, Action.UNCHANGED, False),
    ],
)
def test_a_push_is_reviewed_once_its_checks_finished_after_an_ok_end(
    rollup: str | None, end: End | None, action: Action, names: bool
) -> None:
    had = hand("s0", hours=2, head=OLD, ended=end)
    if end is End.ERROR:
        had = replace(had, errors=1, until=NOW + 10 * MINUTE)
    world = one_pull(had, Head(NEW.sha, rollup), NOW - HOUR)
    found = decided(world)
    assert found.action is action
    assert (f"(or once the checks on {NEW.sha[:7]} finish)" in found.reason) is names


@holds("test_s168_ordering_hold::")
@pytest.mark.parametrize(("closed", "action"), [(True, Action.LAUNCH), (False, Action.UNCHANGED)])
def test_an_issue_is_free_once_what_it_depends_on_closed_after_its_hand(closed: bool, action: Action) -> None:
    world = one_issue(hand("s0", ended=End.OK), NOW - 40 * HOUR)
    blocker = Blocker(REPO, 2, closed, NOW - MINUTE if closed else None)
    world.lists(replace(an_issue(3, NOW), blockers=(blocker,)))
    assert decided(world).action is action


# -- a live session's work, and rows no session is started for


@holds("test_gate_max_sessions::test_s116_7_the_queues_head", "test_gate_max_sessions::test_s116_7_the_pull_request")
@pytest.mark.parametrize("by", ["claim", "hand"])
@pytest.mark.parametrize("row", [LAND_DUE, pull_row()], ids=["the queue's head", "an open one"])
def test_a_pull_request_a_live_session_works_on_is_handed_to_no_other(by: str, row: WatchRow) -> None:
    world, live = moved(calm()), launched("s1")
    if by == "claim":
        live = claimed(live, 8)
        claims(world, live)
    else:
        world.hands.kept = Handed({PULL: hand("s1", head=OLD)})
    world.agents = config(max_sessions=2)
    world.launches.kept = Launches(live, ())
    world.machine.runs["s1"] = runs(live)
    world.state.tiers[3] = [row]
    found = decided(world)
    assert found.action is Action.UNCHANGED and "went to session s1" in found.reason


@holds("test_gate::test_s040_9", "test_gate_real_ticks::test_an_agents_draft")
@pytest.mark.parametrize("state", ["PRS_OPEN", "AGENT_DRAFT"])
@pytest.mark.parametrize(("land", "action"), [(Autonomy.OBSERVE, Action.QUIET), (Autonomy.PROPOSE, Action.LAUNCH)])
def test_pull_requests_start_a_session_only_when_the_gate_may_land(state: str, land: Autonomy, action: Action) -> None:
    world = moved(calm())
    world.agents = replace(config(), autonomy=replace(config().autonomy, land=land))
    world.state.tiers[3] = [replace(pull_row(), state=state)]
    assert decided(world).action is action


@holds("test_gate_walk::test_d69", "test_watch_goal_report::", "test_class_of_service::")
def test_a_swept_row_nobody_hands_is_no_item_and_a_plan_is() -> None:
    world = moved(calm())
    old = WatchRow("UNANNOUNCED", "v1.0.0", "#5 (since v0.9.0)", True)
    due = WatchRow("DIRECTION_DUE", REPO, "G-1 met for 4 weeks", True)
    klass = WatchRow("CLASS_DUE", REPO, "#6", False)
    world.files.swept_kept = Swept(NOW, (old, due, klass), None)
    assert decided(world).action is Action.QUIET
    plans = WatchRow("PLANS", REPO, "G-1", True)
    world.files.swept_kept = Swept(NOW, (old, due, klass, plans), None)
    found = decided(world)
    assert found.handing is not None and found.handing.item == plans


# -- the questions limit


WAITS = WatchRow("NEEDS_DECISION", REPO, "#8 #12", False)


def limited(world: World, limit: int = 2) -> World:
    world.agents = replace(config(), questions=limit)
    world.state.tiers[4] = [WAITS]
    world.state.tiers[6] = [issue(7, "NEEDS_PR"), issue(10, "UNBLOCKED")]
    return world


@holds(
    "test_questions_limit::test_s120_2_at_the_limit",
    "test_questions_limit::test_s120_2_an_expedite",
    "test_questions_limit::test_s120_2_a_held_build",
    "test_questions_limit::test_s120_4",
)
def test_at_the_questions_limit_no_build_row_is_handed_an_expedite_one_neither() -> None:
    world = limited(moved(calm()))
    world.state.tiers[6].append(replace(issue(11, "NEEDS_PR"), expedite=True))
    found = decided(world)
    assert found.action is Action.QUIET
    assert world.files.questions_kept == Questions(2, (8, 12), (7, 10, 11))
    assert "the questions limit holds build work on #7 #10 #11: 2 wait on your answer" in found.reason
    assert walk_of(world).handed.hands == {}


@holds("test_questions_limit::test_s120_7_a_walk_that_finds", "test_questions_limit::test_s120_7_a_walk_that_stops")
@pytest.mark.parametrize("above", [False, True], ids=["an answer came", "the walk stopped before tier 4"])
def test_a_walk_that_doesnt_find_the_limit_reached_drops_the_kept_one(above: bool) -> None:
    world = limited(moved(calm()), 2 if above else 3)
    world.files.questions_kept = Questions(2, (8, 12), (7,))
    if above:
        world.state.tiers[1] = [INCIDENT]
    assert decided(world).action is Action.LAUNCH
    assert world.files.questions_kept is None


@holds("test_questions_limit::test_s120_2_a_held_subjects")
@pytest.mark.parametrize(("days", "kept"), [(4, False), (2, True)], ids=["due", "not yet due"])
def test_an_idle_hand_the_limit_holds_drops_once_it_is_due(days: int, kept: bool) -> None:
    """Kept, a due hand would be a change on every tick at the limit"""
    world, key = limited(moved(calm())), "ISSUES NEEDS_PR #7"
    world.agents = replace(world.agents, idle_days=3)
    world.hands.kept = Handed({key: hand("s0", hours=days * 24, idle=True, ended=End.OK)})
    world.state.updated[7] = NOW - 500 * HOUR
    decided(world)
    assert (key in walk_of(world).handed.hands) is kept


# -- the last session ended and didn't die


@holds(
    "test_gate_auth::test_an_interactive_session_done",
    "test_gate_auth::test_an_interactive_launch_claude",
    "test_gate_auth::test_a_healthy",
    "test_gate_outside_ends::test_s095_2",
)
@pytest.mark.parametrize("mode", list(Mode))
def test_a_session_that_ended_and_didnt_die_holds_its_item(mode: Mode) -> None:
    world = one_issue(hand("s1", hours=0.1), NOW - HOUR)
    world.agents = config(mode)
    world.launches.kept = Launches(launched("s1", minutes=5))
    found = decided(world)
    assert found.action is Action.UNCHANGED and "ended" not in found.reason


def test_an_item_whose_every_hand_is_idle_names_the_session_that_had_it_last() -> None:
    """#2602"""
    world = moved(calm())
    world.state.tiers[6] = [WatchRow("ISSUES", REPO, "NEW #3 #4", True)]
    world.state.updated = dict.fromkeys((3, 4), NOW - 90 * HOUR)
    idle = {"idle": True, "ended": End.OK}
    world.hands.kept = Handed({ISSUE: hand("s0", 50, **idle), "ISSUES NEW #4": hand("s9", 30, **idle)})
    assert "ISSUES NEW #4, went to session s9, which wrote nothing on it" in decided(world).reason


def test_a_quiet_tick_says_how_many_pull_requests_wait_while_landing_is_off() -> None:
    world = moved(calm())
    world.agents = replace(config(), autonomy=replace(config().autonomy, land=Autonomy.OBSERVE))
    world.state.tiers[3] = [pull_row()]
    assert "1 pull request(s) wait to land, landing off" in decided(world).reason
