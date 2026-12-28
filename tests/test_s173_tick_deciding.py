"""Spec 173, slice 16: a tick from its walk to its launch (`reconcile/deciding.py`, `reconcile/ready.py`, steps 27
to 38): the claims it reads, the files it leaves whatever it decides, what it says, and the checks before a launch.
`holds` names the old whole-tick cases each test holds"""

from dataclasses import dataclass, replace
from pathlib import Path

import pytest

from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.change_check import Changes, Pull
from shipmill.domain.gate.credential import ClaudeAuth
from shipmill.domain.gate.depends import ListedPull
from shipmill.domain.gate.gate_records import Action, End, Flight, Hand, Handed, Head
from shipmill.domain.gate.gate_session import GateSession
from shipmill.domain.gate.launch import Launches
from shipmill.domain.gate.session_state import Dead, Deaths
from shipmill.domain.gate.session_waits import Asked
from shipmill.domain.gate.walk_records import Swept
from shipmill.domain.gate.watch_row import WatchRow
from shipmill.domain.items.label import Labels
from shipmill.domain.reference import ItemRef
from shipmill.policy.agents import AgentsConfig, Login, Mode, RoleName
from shipmill.policy.roles import ResolvedRole
from shipmill.reconcile.tick import tick

from .old_cases import holds
from .tick_world import (
    HOUR,
    NOW,
    REPO,
    Rereading,
    World,
    an_issue,
    claimed,
    claims,
    config,
    ended,
    issue,
    launched,
    listed,
    prechecked,
    ready,
    runs,
    standing,
)

ISSUE = "ISSUES NEW #3"


def due(*numbers: int) -> World:
    """A tick whose walk finds those new issues"""
    world = World()
    world.walked_before()
    world.state.found = Changes("sig", updated=numbers or (3,))
    world.state.tiers[6] = [issue(n) for n in numbers]
    return world


# -- the room a refreshed config leaves, and the claims


@holds("test_gate_uncovered::test_a_refresh_that_lowers")
def test_a_refresh_that_lowers_max_sessions_starts_nothing_beside_a_running_session() -> None:
    world, last = due(3), launched()
    world.launches.kept = Launches(last, ())
    world.machine.runs["s1"] = runs(last)
    read: list[AgentsConfig] = [config(), config(max_sessions=2)]
    found = ended(tick(replace(world.ports(), settings=lambda: read.pop()), world.given())).decision
    assert found.action is Action.RUNNING and found.reason.startswith("1 of 2 sessions running: session s1")
    assert "change check" not in world.seen


@holds(
    "test_gate_claims::test_s102_4_with_every",
    "test_gate_claims::test_s102_5",
    "test_gate_claims::test_s102_7",
    "test_gate_claims::test_s102_4_a_subject",
    "test_gate_claims::test_s102_4_the_land",
)
def test_another_sessions_claim_takes_an_item_until_it_lapses() -> None:
    world = due(3)
    world.hands.kept = Handed({ISSUE: Hand(GateSession("s0"), NOW - 30 * HOUR, ended=End.OK)})
    claims(world, others=[(3, 40)])
    found = ended(tick(world.ports(), world.given())).decision
    assert found.action is Action.UNCHANGED and "claimed by amy-laptop until" in found.reason
    walked = world.files.kept_walk
    assert walked is not None and walked.cursor is not None and walked.cursor.claims_until is not None
    assert (walked.cursor.claims_until - NOW, walked.handed.hands) == (40 * HOUR / 60, {})
    claims(world, others=[(3, 0)])
    assert ready(tick(world.ports(), world.given())).decision.action is Action.LAUNCH


@holds("test_gate_claims::test_s102_10")
@pytest.mark.parametrize(("numbers", "reads"), [((3, 4, 5), 1), ((), 0)])
def test_the_claims_are_read_once_and_only_for_an_item_with_subjects(numbers: tuple[int, ...], reads: int) -> None:
    world = due(*numbers)
    hub = claims(world, others=[(n, 40) for n in numbers])
    ended(tick(world.ports(), world.given()))
    assert hub.calls.count("matching-refs") == reads


@holds(
    "test_gate_claims::test_s102_4_the_gates_own",
    "test_gate_max_sessions::test_s116_7_a_claim",
    "test_gate_uncovered::test_an_item_a_live",
)
def test_a_claim_of_the_gates_own_sessions_takes_nothing_as_another_holders() -> None:
    last, live = claimed(launched("s1"), 3), claimed(launched("s2", pid=8), 4)
    world = due(3, 4)
    world.agents = config(max_sessions=3)
    world.launches.kept = Launches(last, (live,))
    world.machine.runs["s2"] = runs(live)
    claims(world, last, live)
    found = ready(tick(world.ports(), world.given())).decision
    assert found.walk is not None and found.walk.taken is None
    assert found.handing is not None and found.handing.item == issue(3)


@holds("test_gate_claims::test_s102_18", "test_gate_uncovered::test_a_sweep_that_finds")
@pytest.mark.parametrize(("sweep", "dry_run"), [(True, False), (False, False), (True, True)])
def test_a_sweep_deletes_the_lapsed_claims_of_closed_items(sweep: bool, dry_run: bool) -> None:
    world = due(3)
    world.lists(an_issue(3, NOW))
    hub = claims(world, others=[(3, 40), (8, -5), (9, 40)], dry_run=dry_run)
    ended(tick(world.ports(), world.given(sweep=sweep, dry_run=dry_run)))
    gone = "refs/shipmill/claims/8" not in hub.refs
    assert gone is (sweep and not dry_run)
    assert {3, 9} <= set(standing(hub))
    swept = world.files.swept_kept
    assert swept is not None and (swept.claims is not None) is gone


# -- what stands whatever the tick decides


@holds(
    "test_gate_precheck::test_s103_8_a_change_check",
    "test_gate_precheck_move::test_s138_12_a_move",
    "test_gate_precheck::test_s103_5_a_wait",
)
@pytest.mark.parametrize(("waits", "outside"), [("acme/lib", True), ("Acme/App", False), (None, False)])
def test_a_change_check_that_went_through_settles_the_pre_check(waits: str | None, outside: bool) -> None:
    """S-103-8, #2483: a wait on another repo's item, which no pre-check read sees, keeps the 60-minute floor"""
    world = due()
    prechecked(world)
    if waits is not None:
        world.github.pulled = (ListedPull(8, (ItemRef(waits, 4),), Labels(), ()),)
    ended(tick(world.ports(), world.given()))
    kept = world.prechecks[-1]
    assert (kept.checked, kept.outside, [r.digest for r in kept.reads]) == (NOW, outside, ["new"])


@pytest.mark.parametrize(("repo", "outside"), [("acme/lib", True), (REPO, False)])
def test_a_hand_that_waits_on_another_repos_item_keeps_that_floor_too(repo: str, outside: bool) -> None:
    """#2483"""
    world = due(3)
    world.state.updated[3] = NOW - 40 * HOUR
    prechecked(world)
    waits = Hand(GateSession("s0"), NOW - 2 * HOUR, idle=True, ended=End.OK, waits=ItemRef(repo, 4))
    world.hands.kept = Handed({ISSUE: waits})
    ended(tick(world.ports(), world.given()))
    assert world.prechecks[-1].outside is outside


ASKS = WatchRow("NEEDS_DECISION", REPO, "#5 #6", False)


@holds(
    "test_gate_decisions::test_s005_12_a_launching",
    "test_gate_decisions::test_s005_12_a_newly",
    "test_gate_decisions::test_s005_15_json",
    "test_gate_decisions::test_s005_13_an_item",
)
def test_the_items_that_wait_on_a_decision_are_recorded_as_tier_4_read_them() -> None:
    world = due()
    world.state.tiers[4] = [ASKS]
    found = ended(tick(world.ports(), world.given())).decision
    assert world.files.recorded == [(5, 6)]
    assert found.walk is not None and found.walk.asked == (Asked(5, NOW, 0), Asked(6, NOW, 0))


@holds("test_gate_decisions::test_s005_12_interactive")
def test_an_interactive_gate_records_no_waiting_item() -> None:
    world = due()
    world.agents = config(Mode.INTERACTIVE)
    world.state.tiers[4] = [ASKS]
    ended(tick(world.ports(), world.given()))
    assert world.files.recorded == []


@holds("test_gate_walk::test_s046_11_a_failed_tier_4", "test_gate_decisions::test_s005_12_a_later")
@pytest.mark.parametrize(
    ("found", "asked", "reads", "kept"),
    [
        (Changes("sig"), (5,), False, (5,)),
        (Changes("sig"), (), False, ()),
        (Changes("sig", updated=(5,)), (5,), True, (5, 6)),
        (Changes("sig", updated=(4,)), (5,), False, (5,)),
        (Changes("sig", updated=(4,), asked=True), (), True, (5, 6)),
        (Changes("sig", forced=True), (), True, (5, 6)),
    ],
    ids=["no change", "none kept", "a kept one moved", "another moved", "one is asked", "a source that can't tell"],
)
def test_a_walk_that_stopped_before_tier_4_reads_it_only_when_an_answer_may_be_there(
    found: Changes, asked: tuple[int, ...], reads: bool, kept: tuple[int, ...]
) -> None:
    """S-046-17"""
    world = due()
    world.state.found, world.files.asked = found, asked
    world.state.tiers[1] = [WatchRow("INCIDENT_OPEN", "#9", "down", True)]
    world.state.tiers[4] = [ASKS]
    tick(world.ports(), world.given())
    assert (world.seen.count("tier 4") == 1) is reads
    assert world.files.recorded == [kept]


# -- what a tick that starts nothing says more


def failing(*numbers: int) -> Flight:
    return Flight(failing=numbers)


@holds(
    "test_gate_in_flight::test_s048_22",
    "test_gate_in_flight::test_s048_25",
    "test_gate_quiet_handed::test_s138_10_a_quiet",
)
def test_a_quiet_tick_names_what_is_in_flight_and_any_other_names_none() -> None:
    world = due()
    world.state.found = Changes("sig", flight=failing(8))
    quiet = ended(tick(world.ports(), world.given())).decision
    assert quiet.in_flight is not None and quiet.in_flight.failing == (8,) and "#8" in quiet.reason
    world.state.found = Changes("sig", updated=(3,), flight=failing(8))
    world.state.tiers[6] = [issue(3)]
    assert ready(tick(world.ports(), world.given())).decision.in_flight is None


def dead(count: int = 3) -> Dead:
    return Dead("s1", Path("/log"), 40, False, "boom", Deaths(count, NOW - HOUR), end=End.ERROR)


@holds(
    "test_gate_backoff::test_s089_11_the_hold",
    "test_gate_auth::test_a_third_dead_session",
    "test_gate_claims::test_s102_9_the_tick",
)
def test_a_walk_with_every_item_handed_after_a_death_says_the_session_died() -> None:
    world = due(3)
    world.launches.kept = Launches(launched("s1"))
    world.sessions.dead, world.sessions.ends["s1"] = dead(), End.ERROR
    world.hands.kept = Handed({ISSUE: Hand(GateSession("s1"), NOW - HOUR)})
    found = ended(tick(world.ports(), world.given())).decision
    assert found.action is Action.SESSION_DEAD
    assert found.reason.startswith("session s1 ended 40 s after its launch, 3 in a row since 2026-10-04T11:00")
    assert "no session starts for the same item until " in found.reason
    assert world.files.kept_walk is not None and not world.checks.refusals


@holds("test_gate_waits_on_maintainer::", "test_gate_uncovered::test_a_walk_that_met")
@pytest.mark.parametrize("claim", [False, True])
def test_a_walk_whose_every_hand_waits_on_the_maintainer_says_so(claim: bool) -> None:
    """#2602; never when a claim of another session took an item too"""
    world = due(*((4,) if claim else ()))
    old = Head("a" * 40, "SUCCESS")
    world.state.found = Changes("sig", updated=(8,), pulls={8: Pull(old, NOW - 40 * HOUR, asked=True)})
    world.state.tiers[3] = [WatchRow("PRS_OPEN", REPO, "#8", True, ((8, old.sha),))]
    world.hands.kept = Handed({"PRS_OPEN #8": Hand(GateSession("s0"), NOW - 2 * HOUR, old, True, End.OK)})
    if claim:
        claims(world, others=[(4, 40)])
    found = ended(tick(world.ports(), world.given())).decision
    assert found.action is Action.UNCHANGED
    assert ("maintainer" in found.reason) is not claim


# -- the checks before a launch


@dataclass
class Probe:
    """A GitHub or hooks verdict"""

    problem: str | None = None
    skipped: bool = False
    outage: bool = False
    fix: str | None = None
    unread: bool = False
    notices: tuple[str, ...] = ()

    @property
    def ok(self) -> bool:
        return self.problem is None

    @property
    def failed(self) -> bool:
        return self.problem is not None

    def reason(self) -> str:
        return f"it fails: {self.problem}"

    def line(self) -> str:
        return f"{self.problem}: {self.fix}"

    def record(self) -> dict[str, object]:
        return {"ok": self.ok, "problem": self.problem}


@holds(
    "test_gate_github_auth::test_s048_1_a_launch",
    "test_gate_github_auth::test_s048_2",
)
@pytest.mark.parametrize("mode", list(Mode))
def test_a_launch_every_check_lets_through_is_ready_and_leaves_its_walk_unwritten(mode: Mode) -> None:
    world = due(3)
    world.agents = config(mode)
    world.checks.auth, world.checks.reaches = ClaudeAuth(None), Probe()
    found = ready(tick(world.ports(), world.given()))
    decision = found.decision
    assert (decision.action, decision.checks.login, decision.checks.github) == (
        Action.LAUNCH,
        world.checks.auth,
        world.checks.reaches,
    )
    assert (decision.writes_as, decision.asks_as) == (None, "amy" if mode is Mode.HEADLESS else None)
    order = [s for s in world.seen if s in ("login check", "login passes", "github check", "prepare", "plugin read")]
    assert order == ["login check", "login passes", "github check", "prepare", "plugin read"]
    assert "write the walk" not in world.seen and not world.checks.refusals


@holds("test_gate_headless::test_s005_11_headless_with_an_app", "test_gate_headless::test_s005_2")
def test_an_apps_sessions_write_as_its_bot_and_ask_as_nobody_else() -> None:
    world = due(3)
    world.agents = replace(config(), app_id=7)
    decision = ready(tick(world.ports(), world.given())).decision
    assert (decision.writes_as, decision.asks_as) == ("app-bot[bot]", None)


@holds(
    "test_gate_auth::test_a_lost_login",
    "test_gate_auth::test_claude_missing",
    "test_gate_auth::test_the_tick_record",
    "test_gate_github_auth::test_s048_1_a_failing",
    "test_gate_github_auth::test_s048_3",
    "test_gate_token::test_s035_12",
    "test_gate_api_key::test_s100_11",
)
@pytest.mark.parametrize("which", ["login", "github"])
def test_a_check_that_fails_stops_the_launch_pauses_the_host_and_leaves_the_change_unread(which: str) -> None:
    world = due(3)
    prechecked(world)
    if which == "login":
        world.checks.auth = ClaudeAuth("logged out")
    else:
        world.checks.reaches = Probe("HTTP 404")
    action = {"login": Action.CLAUDE_AUTH, "github": Action.GITHUB_AUTH}[which]
    found = ended(tick(world.ports(), world.given())).decision
    assert found.action is action
    (refused,) = world.checks.refusals
    assert (refused.action, refused.auth, refused.github) == (action, world.checks.auth, world.checks.reaches)
    assert ("github check" in world.seen) is (which == "github") and "plugin read" not in world.seen
    assert "write the walk" not in world.seen
    assert [r.digest for r in world.prechecks[-1].reads] == ["old"]


@dataclass(frozen=True)
class Listed:
    """A plugin list as a launch reads it: folder, the one no install applies to"""

    folder: str | None

    def none_for(self) -> str | None:
        return self.folder

    def lines(self) -> list[str]:
        return []

    def record(self) -> dict[str, object]:
        return {}


@pytest.mark.parametrize("dry_run", [False, True])
def test_s031_32_no_headless_session_starts_where_no_install_applies(dry_run: bool) -> None:
    world = due(3)
    prechecked(world)
    world.checks.loaded = Listed("/work/web")
    found = ended(tick(world.ports(), world.given(dry_run=dry_run))).decision
    assert (found.action, found.reason) == (
        Action.PLUGIN_MISSING,
        "no shipmill@shipmill install applies to /work/web: no headless session starts;"
        " fix: claude plugin install shipmill@shipmill --scope user",
    )
    assert world.checks.refusals == [] and "write the walk" not in world.seen  # the host isn't paused
    if not dry_run:
        assert [r.digest for r in world.prechecks[-1].reads] == ["old"]  # the next tick walks again


@pytest.mark.parametrize(("mode", "folder"), [(Mode.INTERACTIVE, "/work/web"), (Mode.HEADLESS, None)])
def test_s031_32_an_interactive_session_starts_and_so_does_one_whose_list_names_no_gap(
    mode: Mode, folder: str | None
) -> None:
    world = due(3)
    world.agents = config(mode)
    world.checks.loaded = Listed(folder)
    assert ready(tick(world.ports(), world.given())).decision.action is Action.LAUNCH


# -- a dry run


@holds(
    "test_gate::test_a_dry_run_launches",
    "test_gate_headless::test_s005_19",
    "test_gate_auth::test_a_dry_run_asks",
    "test_gate_claims::test_s102_8_a_dry_run",
    "test_gate_app::test_s004_11",
)
def test_a_dry_runs_launch_reads_every_check_prepares_nothing_and_ends() -> None:
    world = due(3)
    world.checks.auth = ClaudeAuth(None)
    found = ended(tick(world.ports(), world.given(dry_run=True))).decision
    assert found.action is Action.LAUNCH and found.handing is not None and found.handing.item == issue(3)
    assert {"login check", "github check", "plugin read"} <= set(world.seen) and "prepare" not in world.seen


@holds("test_gate_auth::test_a_dead_session_while")
def test_a_dry_runs_launch_after_a_death_says_the_session_died() -> None:
    world = due(4)
    world.launches.kept = Launches(launched("s1"))
    world.sessions.dead = dead(1)
    found = ended(tick(world.ports(), world.given(dry_run=True))).decision
    assert found.action is Action.SESSION_DEAD and found.handing is not None
    assert found.reason.startswith("session s1 ended 40 s after its launch") and "starting another" in found.reason


@holds("test_gate_hands::test_s061_12")
@pytest.mark.parametrize(
    ("again", "detail", "cut"),
    [((3, 4), "HANDOFF_DUE #3 #4", ()), ((4,), "HANDOFF_DUE #4", (4,)), ((), None, ())],
    ids=["all due", "one due", "none due"],
)
def test_a_dry_runs_hand_off_is_read_again_and_cut_to_what_is_still_due(
    again: tuple[int, ...], detail: str | None, cut: tuple[int, ...]
) -> None:
    """S-061-12, S-061-13. One still due whole names no subjects: a prompt reads them as a cut"""
    world = due()

    def rows(numbers: tuple[int, ...]) -> list[WatchRow]:
        named = " ".join(f"#{n}" for n in numbers)
        return [WatchRow("ISSUES", REPO, f"HANDOFF_DUE {named}", True)] if numbers else []

    world.github.source = Rereading(world.state, [rows(again), rows((3, 4))])
    found = ended(tick(world.ports(), world.given(dry_run=True))).decision
    if detail is None:
        assert (found.action, found.handing) == (Action.QUIET, None)
        assert found.reason == "HANDOFF_DUE #3 #4 read again: no longer due; the next tick walks again"
        return
    assert found.action is Action.LAUNCH and found.handing is not None and found.handing.item.detail == detail
    assert found.handing.subjects == cut


def test_a_swept_record_stands_though_a_check_stops_the_launch() -> None:
    """Every read went through, so the sweep isn't read again"""
    world = due(3)
    world.checks.auth = ClaudeAuth("logged out")
    ended(tick(world.ports(), world.given(sweep=True)))
    assert world.files.swept_kept == Swept(NOW, (), None) and "write the walk" not in world.seen


def test_why_the_item_cache_kept_no_list_is_said() -> None:
    world = due(3)
    world.lists(an_issue(3, NOW))
    world.github.unkept = "disk full"
    walk = ready(tick(world.ports(), world.given())).decision.walk
    assert walk is not None and walk.unkept == "disk full"


# -- how the state is read, and what a launch needs to know


@holds(
    "test_gate_headless::test_s005_11_headless_reads",
    "test_gate_headless::test_d21_interactive_passes",
    "test_roles_wiring::test_s036_5_a_gate_that_never",
)
@pytest.mark.parametrize("app", [False, True])
@pytest.mark.parametrize("mode", list(Mode))
def test_the_state_is_read_with_the_modes_trust_the_apps_login_and_the_roles(mode: Mode, app: bool) -> None:
    world = due()
    world.agents = replace(config(mode), app_id=7 if app else None)
    role = ResolvedRole(RoleName("maintainer"), (Login("amy"),), (), False)
    world.github.resolved = (role,)
    ended(tick(world.ports(), world.given()))
    (read,) = world.github.reads
    assert (read.trusted_only, read.bot_login) == (mode is Mode.HEADLESS, "app-bot[bot]" if app else None)
    assert read.roles == (role,)


@holds("test_gate_headless::test_d21_an_interactive_launch", "test_gate_headless::test_s005_6")
@pytest.mark.parametrize("dry_run", [False, True])
@pytest.mark.parametrize("mode", list(Mode))
def test_a_launch_that_cant_read_whose_login_it_is_starts_nothing(mode: Mode, dry_run: bool) -> None:
    world = due(3)
    world.agents = config(mode)
    world.github.login_error = ShipmillError("HTTP 401")
    with pytest.raises(ShipmillError, match="HTTP 401"):
        tick(world.ports(), world.given(dry_run=dry_run))
    assert "prepare" not in world.seen


@holds("test_gate_real_ticks::test_a_tick_after_a_failed")
@holds("test_gate_real_ticks::test_a_read_that_fails")
def test_a_state_read_that_fails_ends_the_tick_with_its_walk_unwritten() -> None:
    world = due()
    world.state.broken = ShipmillError("gh api graphql failed: error connecting")
    with pytest.raises(ShipmillError, match="error connecting"):
        tick(world.ports(), world.given())
    assert world.files.kept_walk is None and "write held.json" not in world.seen


@holds(
    "test_gate_held::test_s130_14_a_walk_that_read",
    "test_gate_held::test_s130_14_a_walk_that_skipped",
    "test_gate_held::test_s130_14_a_tick_with_no_change",
    "test_gate_held::test_s130_14_the_line",
)
def test_the_candidates_a_walk_held_are_kept_with_the_tiers_it_read() -> None:
    world = due()
    world.agents = replace(config(), questions=2)
    world.state.tiers[4] = [ASKS]
    world.state.tiers[6] = [issue(7, "NEEDS_PR")]
    found = ended(tick(world.ports(), world.given())).decision
    ((tiers, held),) = world.files.holding
    assert 6 in tiers and held is not None and [n for n, _ in held.held] == [7]
    assert "start held: #7 (questions)" in found.reason
    quiet = World()
    quiet.walked_before()
    ended(tick(quiet.ports(), quiet.given()))
    assert quiet.files.holding == [((), None)]


@holds("test_gate_decisions::test_s005_13_a_watch_row")
def test_a_waiting_row_that_names_anything_but_items_fails_the_tick() -> None:
    world = due()
    world.state.tiers[4] = [WatchRow("NEEDS_DECISION", REPO, "#7 title", False)]
    with pytest.raises(ShipmillError, match="NEEDS_DECISION row lists 'title', not #N"):
        tick(world.ports(), world.given())


def test_a_hand_off_cut_before_its_launch_keeps_the_idle_days_of_what_is_still_due() -> None:
    world, days = due(), 4
    had = Hand(GateSession("s0"), NOW - days * 24 * HOUR, idle=True, ended=End.OK)
    world.hands.kept = Handed({f"ISSUES HANDOFF_DUE #{n}": had for n in (3, 4)})
    world.state.updated = dict.fromkeys((3, 4), NOW - 500 * HOUR)
    both, one = (WatchRow("ISSUES", REPO, f"HANDOFF_DUE {named}", True) for named in ("#3 #4", "#4"))
    world.github.source = Rereading(world.state, [[one], [both]])
    found = ended(tick(world.ports(), world.given(dry_run=True))).decision
    assert found.handing is not None
    assert (found.handing.subjects, found.handing.idle) == ((4,), ((4, days),))


def test_a_dry_run_sees_the_claims_the_last_session_still_has_as_the_gates_own() -> None:
    world, last = due(3), claimed(launched("s1"), 3)
    world.launches.kept = Launches(last)
    hub = claims(world, last, dry_run=True)
    assert ended(tick(world.ports(), world.given(dry_run=True))).decision.action is Action.LAUNCH
    assert standing(hub) == {3: ("gate s1", 60)}


def test_an_issue_a_live_session_claimed_itself_is_no_other_holders() -> None:
    """S-116-7: `gate.json` lists the claims of its launch alone, GitHub that one too"""
    last, live = launched("s1"), launched("s2", pid=8)
    world = due(5)
    world.agents = config(max_sessions=3)
    world.launches.kept = Launches(last, (claimed(live, 4),))
    world.machine.runs["s2"] = runs(live)
    claims(world, claimed(live, 4, 5))
    assert "claimed by" not in tick(world.ports(), world.given()).decision.reason


def test_a_launch_a_check_stopped_stops_no_finished_session() -> None:
    world = due(3)
    world.sessions.found = (listed("d", "done"),)
    found = ready(tick(world.ports(), world.given())).decision
    assert found.handing is not None and found.handing.finished == ("d",)
    world.checks.auth = ClaudeAuth("logged out")
    stopped = ended(tick(world.ports(), world.given())).decision
    assert stopped.handing is not None and stopped.handing.finished == ()


def test_a_hand_that_waits_on_nobody_keeps_the_maintainer_out_of_the_line() -> None:
    """#2602"""
    world, old = due(), Head("a" * 40, "SUCCESS")
    read = Pull(old, NOW - 40 * HOUR)
    world.state.found = Changes("sig", updated=(8,), pulls={8: replace(read, asked=True), 9: read})
    world.state.tiers[3] = [WatchRow("PRS_OPEN", REPO, "#8 #9", True, ((8, old.sha), (9, old.sha)))]
    given = Hand(GateSession("s0"), NOW - 2 * HOUR, old, ended=End.OK)
    world.hands.kept = Handed({"PRS_OPEN #8": given, "PRS_OPEN #9": given})
    found = ended(tick(world.ports(), world.given())).decision
    assert found.action is Action.UNCHANGED and "maintainer" not in found.reason
