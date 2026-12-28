"""S-173-37: the cases of the old gate's whole-tick tests that no other test of `reconcile.tick` held, each a
tick in `tick_world` or a launch in `launch_world`"""

from collections.abc import Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, replace

import pytest

from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.change_check import Changes, Marker
from shipmill.domain.gate.gate_records import Action, End, Flight, Handed, InFlight, WaitedItem
from shipmill.domain.gate.launch import Launch, Launches
from shipmill.domain.gate.walk_records import Swept
from shipmill.domain.gate.watch_row import WatchRow
from shipmill.domain.reference import ItemRef
from shipmill.policy.agents import Mode
from shipmill.policy.autonomy import Hold
from shipmill.reconcile.launching import launch_all
from shipmill.reconcile.tick import tick

from .launch_world import LaunchWorld, handing, launch
from .tick_world import (
    HOUR,
    MINUTE,
    NOW,
    REPO,
    World,
    calm,
    claimed,
    claims,
    config,
    ended,
    hand,
    issue,
    launched,
    listed,
    moved,
    prechecked,
    ready,
    runs,
    standing,
    walk_of,
)

LAND_DUE = WatchRow("LAND_DUE", "#8", "Deploy: the land window is open; queued since 07:00 UTC", False)
ISSUE = "ISSUES NEW #3"
LOGGED_OUT = "claude_auth: logged out"


# -- a tick that stops before it reads anything


def test_s173_37_a_session_that_waits_on_the_user_moves_no_checkout() -> None:
    world = World(config(Mode.INTERACTIVE))
    world.sessions.found = (listed("s1", "blocked"),)
    assert ended(tick(world.ports(), world.given())).decision.action is Action.WAITING
    assert not {"refresh", "change check"} & set(world.seen)


# proves: S-005-12
def test_s173_37_a_tick_that_reads_no_state_reads_no_config_and_records_no_question() -> None:
    working = World()
    working.launches.kept = Launches(launched())
    working.machine.runs["s1"] = runs(launched())
    waiting = World(config(Mode.INTERACTIVE))
    waiting.sessions.found = (listed("s1", "blocked"),)
    held = World()
    held.github.holding = Hold(("#1 stop",))
    for world, action in ((working, Action.RUNNING), (waiting, Action.WAITING), (held, Action.HELD)):
        assert ended(tick(world.ports(), world.given())).decision.action is action
        assert world.files.recorded == []
    assert "settings" not in working.seen


# proves: S-103-11
def test_s173_37_a_quiet_pre_check_asks_no_pause_what_holds() -> None:
    @dataclass
    class Unasked:
        def note(self, launch: Launch, end: End | None) -> None:
            raise AssertionError("a quiet pre-check reads no end")

        def holds(self, noted: object, retry: object) -> str | None:
            raise AssertionError("a quiet pre-check runs no usage probe")

    world = calm()
    prechecked(world, runs=False)
    world.pauses.credentials = Unasked()  # type: ignore[assignment]
    world.pauses.host = world.host
    assert ended(tick(world.ports(), world.given())).decision.action is Action.QUIET
    assert world.host.noted == []


# proves: S-113-1
def test_s173_37_a_quiet_pre_check_times_itself_and_no_other_phase() -> None:
    world, phases = calm(), []

    @contextmanager
    def timed(phase: str) -> Iterator[None]:
        phases.append(phase)
        yield

    prechecked(world, runs=False)
    ports = replace(world.ports(), timed=timed)
    assert ended(tick(ports, world.given())).decision.action is Action.QUIET
    assert phases == ["precheck"]


def test_s173_37_a_quiet_tick_reads_no_login() -> None:
    """D-21: the login names who a launch asks, so only a launch reads it"""
    world = calm()
    world.agents = config(Mode.INTERACTIVE)
    world.github.login_error = ShipmillError("gh can't read the login")
    assert ended(tick(world.ports(), world.given())).decision.action is Action.QUIET
    world.state.tiers[6] = [issue(3)]
    with pytest.raises(ShipmillError, match="gh can't read the login"):
        tick(moved(world).ports(), world.given())


# proves: S-048-23
def test_s173_37_a_dry_run_that_walks_past_a_running_session_says_running_under_a_hold() -> None:
    world = World()
    world.launches.kept = Launches(launched())
    world.machine.runs["s1"] = runs(launched())
    world.github.holding = Hold(("#1 stop",))
    found = ended(tick(world.ports(), world.given(dry_run=True, walk=True))).decision
    assert (found.action, found.reason, found.walk) == (Action.RUNNING, "session s1 runs", None)


# -- the claims of running sessions while the host is paused


# proves: S-102-9
def test_s173_37_a_running_session_renews_its_claims_before_the_hosts_pause_is_read() -> None:
    world, last = World(), claimed(launched(), 3, minutes=10)
    world.launches.kept = Launches(last)
    world.machine.runs["s1"] = runs(last)
    world.pauses.host, world.host.late = world.host, LOGGED_OUT
    hub = claims(world, last)
    assert ended(tick(world.ports(), world.given())).decision.action is Action.RUNNING
    assert standing(hub) == {3: ("gate s1", 60)} and "the host's own pauses" not in world.seen


# proves: S-116-15
@pytest.mark.parametrize(("cap", "action"), [(2, Action.RUNNING), (3, Action.PAUSED)])
def test_s173_37_live_sessions_renew_their_claims_under_the_hosts_pause(cap: int, action: Action) -> None:
    newest, live = claimed(launched("s1"), 3, minutes=10), claimed(launched("s2", pid=8), 4, minutes=10)
    world = World(config(max_sessions=cap))
    world.launches.kept = Launches(newest, (live,))
    world.machine.runs = {o.session: runs(o) for o in (newest, live)}
    world.pauses.host, world.host.late = world.host, LOGGED_OUT
    hub = claims(world, newest, live)
    found = ended(tick(world.ports(), world.given())).decision
    assert found.action is action
    assert standing(hub) == {3: ("gate s1", 60), 4: ("gate s2", 60)}


# proves: S-157-1
def test_s173_37_a_tick_the_hosts_pause_stops_releases_no_claim_of_the_session_that_ended() -> None:
    world, last = World(), claimed(launched(), 3, 5)
    world.launches.kept = Launches(last)
    world.machine.ends["s1"] = End.LIMIT
    world.pauses.host, world.host.late = world.host, LOGGED_OUT
    world.sessions.found = ()
    hub = claims(world, last)
    found = ended(tick(world.ports(), world.given())).decision
    assert (found.action, found.reason) == (Action.PAUSED, LOGGED_OUT)
    assert standing(hub) == {3: ("gate s1", 60), 5: ("gate s1", 60)}
    assert world.launches.kept == Launches(last)


# proves: S-102-9
def test_s173_37_a_renewal_another_writer_beat_leaves_the_tick_running() -> None:
    world, last = World(), claimed(launched(), 3, minutes=10)
    world.launches.kept = Launches(last)
    world.machine.runs["s1"] = runs(last)
    hub = claims(world, last)
    hub.race = hub.create_commit("another writer's", ())
    assert ended(tick(world.ports(), world.given())).decision.action is Action.RUNNING
    assert "update" in hub.calls and list(hub.refs.values()) == [hub.race]


# -- the claims a walk honours


# proves: S-102-4
def test_s173_37_the_land_windows_head_another_holder_claims_is_taken_until_the_claim_lapses() -> None:
    world = moved(calm())
    world.state.tiers[3] = [LAND_DUE]
    claims(world, others=[(8, 40)])
    found = ended(tick(world.ports(), world.given())).decision
    assert found.action is Action.UNCHANGED and "claimed by amy-laptop until" in found.reason
    cursor = walk_of(world).cursor
    assert cursor is not None and cursor.claims_until == NOW + 40 * MINUTE
    claims(world, others=[(8, 0)])
    assert ready(tick(world.ports(), world.given())).decision.action is Action.LAUNCH


# proves: S-102-7
def test_s173_37_the_cursor_names_the_first_of_the_claims_to_lapse() -> None:
    world = moved(calm())
    world.state.tiers[6] = [issue(3), issue(4)]
    claims(world, others=[(3, 45), (4, 30)])
    assert ended(tick(world.ports(), world.given())).decision.action is Action.UNCHANGED
    cursor = walk_of(world).cursor
    assert cursor is not None and cursor.claims_until == NOW + 30 * MINUTE


# proves: S-102-18
def test_s173_37_a_sweep_whose_walk_read_no_claim_deletes_none() -> None:
    world = moved(calm())
    world.lists()
    hub = claims(world, others=[(8, -5)])
    ended(tick(world.ports(), world.given(sweep=True)))
    assert world.files.swept_kept is not None and world.files.swept_kept.claims is None
    assert hub.calls == [] and list(hub.refs) == ["refs/shipmill/claims/8"]


# -- a read that fails leaves the pre-check's move for the next tick


# proves: S-103-8, S-138-13
@pytest.mark.parametrize("which", ["change check", "tier"])
def test_s173_37_a_read_that_fails_leaves_the_pre_checks_move_to_be_read_again(which: str) -> None:
    world, broken = moved(calm()), ShipmillError("HTTP 502")
    prechecked(world)
    if which == "tier":
        world.state.broken = broken
    else:

        def fails(since: object) -> Changes:
            raise broken

        world.state.changes = fails  # type: ignore[method-assign]
    with pytest.raises(ShipmillError, match="HTTP 502"):
        tick(world.ports(), world.given())
    kept = world.prechecks[-1]
    assert ([read.digest for read in kept.reads], kept.checked) == (["old"], NOW - HOUR)


# proves: S-046-11
def test_s173_37_a_failed_read_of_the_waiting_items_writes_no_sweep() -> None:
    world = calm()
    world.state.found = Changes("sig", updated=(3,), asked=True)
    world.state.tiers[1] = [WatchRow("INCIDENT_OPEN", "#9", "production: down 1 h", True)]
    before = world.files.swept_kept = Swept(NOW - 48 * HOUR, (), None)
    tier = world.state.tier

    def fails(number: int, changes: Changes) -> list[WatchRow]:
        if number == 4:
            raise ShipmillError("HTTP 502")
        return tier(number, changes)

    world.state.tier = fails  # type: ignore[method-assign]
    with pytest.raises(ShipmillError, match="HTTP 502"):
        tick(world.ports(), world.given())
    assert "sweep" in world.seen  # it ran, and is run again
    assert world.files.swept_kept == before and "write sweep.json" not in world.seen


# -- the item a subject waits on


# proves: S-089-12
@pytest.mark.parametrize(("hours", "asked"), [(1, []), (30, [(3,)])])
def test_s173_37_a_subjects_marker_is_read_only_once_its_hand_is_past_retry_hours(
    hours: float, asked: list[tuple[int, ...]]
) -> None:
    world, read = moved(calm()), []

    def waited(numbers: Sequence[int]) -> Mapping[int, Marker]:
        if numbers:
            read.append(tuple(numbers))
        return {}

    world.state.waited = waited  # type: ignore[method-assign]
    world.hands.kept = Handed({ISSUE: hand(hours=hours, ended=End.OK)})
    world.state.tiers[6] = [issue(3)]
    world.state.updated[3] = NOW - 40 * HOUR
    assert ended(tick(world.ports(), world.given())).decision.action is Action.UNCHANGED
    assert read == asked


# proves: S-089-12
def test_s173_37_an_idle_subject_whose_waited_item_moved_since_its_hand_is_handed_again() -> None:
    world, item = moved(calm()), ItemRef("acme/lib", 12)
    world.hands.kept = Handed({ISSUE: hand(hours=30, ended=End.OK, idle=True, waits=item)})
    world.state.tiers[6] = [issue(3)]
    world.state.updated[3] = NOW - 40 * HOUR
    world.state.markers[3] = Marker(item, WaitedItem(NOW - HOUR, closed=False))
    assert ready(tick(world.ports(), world.given())).decision.action is Action.LAUNCH


# proves: S-138-10
def test_s173_37_a_tick_with_no_change_names_the_hands_on_what_is_in_flight() -> None:
    world = calm()
    world.state.found = Changes("sig", flight=Flight(failing=(8,)))
    world.hands.kept = Handed({"PRS_OPEN #8": hand(ended=End.OK)})
    found = ended(tick(world.ports(), world.given())).decision
    assert found.action is Action.QUIET and isinstance(found.in_flight, InFlight)
    assert [(held.number, held.until) for held in found.in_flight.handed] == [(8, NOW + 23 * HOUR)]


# -- the launch


# proves: S-061-12
def test_s173_37_a_hand_off_starts_for_what_is_still_due_alone() -> None:
    row = WatchRow("ISSUES", REPO, "HANDOFF_DUE #4 #5", True)
    made = handing(row)
    world = made.world
    found = ready(tick(world.ports(), world.given()))
    world.state.tiers[6] = [replace(row, detail="HANDOFF_DUE #5")]
    launch_all(world.ports(), made.ports(), world.given(), found)
    [begun] = made.starts.begun
    assert "#5" in begun.text and "#4" not in begun.text
    assert set(made.hands()) == {"ISSUES HANDOFF_DUE #5"}


@pytest.mark.parametrize("mode", list(Mode))
def test_2219_a_headless_prompt_names_the_command_for_the_products_other_repos(mode: Mode) -> None:
    made: LaunchWorld = handing(issue(3), agents={"mode": mode})
    made.facts.product = "uvx shipmill==1.2.3 gh --product"
    launch(made)
    headless = mode is Mode.HEADLESS
    text = made.starts.begun[0].text if headless else made.starts.texts[0][0]
    assert (made.facts.product in text) is headless
