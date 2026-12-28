"""Spec 173, slice 17: a tick's one session (`reconcile/launching.py`): what comes before it starts, its prompt, its
sandbox and claims, and what the gate records of it. `holds` names the old whole-tick cases each test holds"""

import datetime as dt
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import replace

import pytest

from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.change_check import Changes, Pull
from shipmill.domain.gate.claim import Holder
from shipmill.domain.gate.gate_records import Action, End, Hand, Handed, Head
from shipmill.domain.gate.gate_session import GateSession
from shipmill.domain.gate.item_identity import item_key
from shipmill.domain.gate.launch import Claimed, Launch, Launches, Process
from shipmill.domain.gate.prompt import CUT_LINE
from shipmill.domain.gate.session_state import Dead, Deaths
from shipmill.domain.gate.walk_order import tier_of
from shipmill.domain.gate.watch_row import WatchRow
from shipmill.domain.items.listing import Blocker
from shipmill.ops.session_start import Confined
from shipmill.policy.agents import Login, RoleName
from shipmill.policy.agents import Mode as SessionMode
from shipmill.policy.autonomy import Autonomy, AutonomyPolicy
from shipmill.policy.roles import ResolvedRole
from shipmill.reconcile.launching import launch_all
from shipmill.reconcile.tick import tick

from .claims_hub import FakeHub
from .launch_world import FIRST, STARTED, LaunchWorld, handing, issues, launch, only, raced, verifying
from .old_cases import holds
from .tick_world import (
    HOUR,
    MINUTE,
    NOW,
    REPO,
    Rereading,
    an_issue,
    claims,
    hand,
    issue,
    launched,
    listed,
    prechecked,
    ready,
    standing,
)

INTERACTIVE = SessionMode.INTERACTIVE
INCIDENT = WatchRow("INCIDENT_OPEN", "#9", "down", True)
LAND_DUE = WatchRow("LAND_DUE", "#8", "Deploy: the land window is open; queued since 07:00 UTC", False)
HANDOFF = WatchRow("ISSUES", REPO, "HANDOFF_DUE #4 #5", True)
SHA = "a" * 40


def interactive(*rows: WatchRow, **agents: object) -> LaunchWorld:
    return handing(*rows, agents={"mode": INTERACTIVE, **agents})


def since(made: LaunchWorld, first: str) -> list[str]:
    """What the launch asked and wrote, from that step on"""
    return made.world.seen[made.world.seen.index(first) :]


def claimed_by(made: LaunchWorld, others: tuple[tuple[int, int], ...] = ()) -> FakeHub:
    return claims(made.world, others=others)


@holds("test_gate_waiting::test_s003_10_a_session_past")
def test_s173_23_a_headless_session_starts_after_its_sandbox_claims_and_snapshot() -> None:
    made = handing(issue(3))
    made.world.sessions.found = (listed("old", "done"),)
    hub = claimed_by(made)
    found = only(made)
    assert (found.decision.action, found.session) == (Action.LAUNCH, FIRST)
    assert since(made, "sandbox") == [
        "sandbox",
        "clear the drafts",
        "write snapshot.json",
        "stop old",
        f"start {FIRST}",
        "write gate.json",
        "write the walk",
    ]
    assert standing(hub) == {3: (f"gate {FIRST}", 60)}


def test_s173_23_an_interactive_session_starts_with_no_sandbox_and_leaves_the_drafts() -> None:
    made = interactive(issue(3))
    found = only(made)
    assert (found.session, found.follow, made.starts.begun) == ("s9", None, [])
    assert since(made, "write snapshot.json") == [
        "write snapshot.json",
        "start an interactive session",
        "write gate.json",
        "write the walk",
    ]
    assert "sandbox" not in made.world.seen and "clear the drafts" not in made.world.seen


@holds(
    "test_gate_running::test_s048_14",
    "test_gate_hands::test_s061_1_a_launch_of_tier_3",
    "test_gate_max_sessions::test_s116_9_at",
    "test_gate_headless::test_s005_3_each",
)
def test_s173_23_a_headless_launch_records_its_process_its_item_and_a_hand_for_each_subject() -> None:
    made = handing(issues(5, 6))
    found = only(made)
    assert found.follow == f"tail -f /state/logs/{FIRST}.log"
    row = issues(5, 6)
    assert made.kept() == Launch(item_key(row), FIRST, NOW, Process(101, STARTED), item=row.brief(), credential="login")
    assert made.world.launches.kept is not None and made.world.launches.kept.live is None
    assert made.hands() == {"ISSUES NEW #5": FIRST, "ISSUES NEW #6": FIRST}
    assert str(made.starts.begun[0].session) == FIRST and made.starts.begun[0].tree is None


@holds("test_gate_running::test_s048_14")
def test_s173_23_an_interactive_launch_records_claudes_own_id_and_no_process() -> None:
    made = interactive(issue(3))
    only(made)
    assert made.kept() == Launch(item_key(issue(3)), "s9", NOW, item=issue(3).brief(), credential="login")
    assert made.hands() == {"ISSUES NEW #3": "s9"}


@holds("test_gate_hands::test_s061_1_a_launch_of_tier_1")
def test_s173_23_an_item_of_tier_1_is_one_hand_under_its_own_key() -> None:
    made = handing(INCIDENT, tier=1)
    only(made)
    assert made.hands() == {item_key(INCIDENT): FIRST}


@holds("test_gate_hands::test_s061_1_a_launch_of_tier_3", "test_pr_waits_wake::test_s137_14")
def test_s173_23_a_pull_requests_hand_keeps_the_head_it_was_handed_at() -> None:
    row = WatchRow("PRS_OPEN", REPO, "#8", False, ((8, SHA),), "land")
    head = Head(SHA, "SUCCESS")
    made = handing(row, tier=3, agents={"autonomy": AutonomyPolicy(land=Autonomy.ACT)})
    made.world.state.found = Changes("new", pulls={8: Pull(head, NOW - HOUR)})
    only(made)
    walk = made.world.files.kept_walk
    assert walk is not None and walk.handed == Handed({"PRS_OPEN #8": Hand(GateSession(FIRST), NOW, head)})


@holds("test_gate_hands::test_s061_2")
@pytest.mark.parametrize("taken", [False, True])
def test_s173_23_the_prompt_and_the_hands_are_of_the_item_as_it_was_cut(taken: bool) -> None:
    made = handing(issues(5, 6))
    if taken:
        made.world.hands.kept = Handed({"ISSUES NEW #5": hand("s0")})
    found = only(made)
    (start,) = made.starts.begun
    handed = found.decision.handing
    assert handed is not None and handed.subjects == ((6,) if taken else ())
    assert (f"\n- ISSUES NEW {REPO}: {'#6' if taken else '#5 #6'} (tier 6)" in start.text, CUT_LINE in start.text) == (
        True,
        taken,
    )
    assert made.hands() == {"ISSUES NEW #5": "s0" if taken else FIRST, "ISSUES NEW #6": FIRST}


@holds(
    "test_gate_headless::test_329",
    "test_gate_headless::test_d21",
    "test_gate_snapshot::test_s103_13",
    "test_gate::test_s040",
    "test_gate::test_3490",
)
@pytest.mark.parametrize("mode", list(SessionMode))
def test_s173_23_the_prompt_names_the_login_the_snapshot_the_levels_and_the_modes_last_word(mode: SessionMode) -> None:
    levels = AutonomyPolicy(triage=Autonomy.PROPOSE, fix=Autonomy.OBSERVE, land=Autonomy.ACT)
    made = handing(issue(3), agents={"mode": mode, "autonomy": levels})
    only(made)
    headless = mode is SessionMode.HEADLESS
    text = made.starts.begun[0].text if headless else made.starts.texts[0][0]
    assert "\n\nAutonomy: triage propose, fix observe, land act\n\n" in text
    assert "--snapshot /state/snapshot.json " in text and "uvx shipmill==1.2.3 state watch" in text
    last = text.split("\n\n")[-1]
    assert last.startswith("Headless:" if headless else "Gate session:") and "@amy" in last
    assert "--bot-login" not in text


@holds("test_gate_headless::test_329_with_an")
@pytest.mark.parametrize("mode", list(SessionMode))
def test_s173_23_with_an_app_the_prompt_names_its_bot(mode: SessionMode) -> None:
    made = handing(issue(3), agents={"mode": mode, "app_id": 7})
    only(made)
    text = made.starts.begun[0].text if mode is SessionMode.HEADLESS else made.starts.texts[0][0]
    assert "--bot-login 'app-bot[bot]'" in text


@holds("test_app::test_with", "test_gate_app::test_s004_7")
def test_s173_23_without_an_app_id_the_app_is_never_asked() -> None:
    made = interactive(issue(3))
    only(made)
    assert "app" not in made.world.seen


@holds("test_roles_wiring::test_s036_5_the")
def test_s173_23_the_prompt_names_each_role_the_read_passed() -> None:
    made = interactive(issue(3))
    made.world.github.resolved = (ResolvedRole(RoleName("maintainer"), (Login("bob"),), (), False),)
    only(made)
    ((text, _),) = made.starts.texts
    assert "bob" in text


@holds("test_questions_limit::test_s120_8")
@pytest.mark.parametrize("mode", list(SessionMode))
def test_s173_23_at_the_questions_limit_the_prompt_says_to_start_no_build_work(mode: SessionMode) -> None:
    made = handing(issue(3), agents={"mode": mode, "questions": 1})
    made.world.state.tiers[4] = [WatchRow("NEEDS_DECISION", REPO, "#7", False)]
    only(made)
    text = made.starts.begun[0].text if mode is SessionMode.HEADLESS else made.starts.texts[0][0]
    assert "Questions limit" in text


@holds("test_questions_limit::test_s120_5_without", "test_questions_limit::test_s120_2_below")
@pytest.mark.parametrize("limit", [None, 2])
def test_s173_23_below_the_questions_limit_build_work_starts_and_the_prompt_says_nothing(limit: int | None) -> None:
    made = handing(issue(3, "NEEDS_PR"), agents={"questions": limit})
    made.world.state.tiers[4] = [WatchRow("NEEDS_DECISION", REPO, "#7", False)]
    found = only(made)
    assert found.session == FIRST and made.world.files.questions_kept is None
    assert "Questions limit" not in made.starts.begun[0].text


@holds(
    "test_gate_snapshot::test_s103_12_a_later",
    "test_gate_snapshot::test_s103_12_a_launch",
    "test_gate_snapshot::test_s103_12_the",
)
def test_s173_23_the_snapshot_is_what_this_walk_read() -> None:
    made = handing(issue(3))
    prechecked(made.world)
    only(made)
    (kept,) = made.files.kept
    assert (kept.flags, kept.rows) == (("--trusted-only",), (issue(3),))
    assert [read.digest for read in kept.reads] == ["new"] and kept.tiers == (1, 2, 3, 4, 5, 6)


@holds("test_gate_snapshot::test_s103_12_a_tick")
def test_s173_23_a_tick_that_starts_nothing_leaves_no_snapshot() -> None:
    made = handing(issue(3))
    raced(made, 3)
    assert only(made).session is None
    assert made.files.kept == [] and made.world.files.kept_walk is None


# the sandbox


@holds("test_sandbox_grant_labels::test_s087_22_a", "test_sandbox_grant_labels::test_s087_25_a_launch")
def test_s173_23_a_session_starts_in_the_box_built_for_its_one_subject_and_says_what_was_granted() -> None:
    made = handing(issue(3))
    grant = ("sandbox grant #3: domains by @amy", "sandbox grant refused: sandbox:write by @bob")
    made.starts.boxed = Confined("the box", grant)
    found = only(made)
    assert made.starts.asked == [(3, None, None)] and found.grant == grant
    assert made.starts.begun[0].box == "the box" and made.kept().sandboxed


@holds("test_sandbox_grant_labels::test_an_item")
def test_s173_23_an_item_of_several_subjects_asks_for_no_grant() -> None:
    made = handing(issues(3, 4))
    only(made)
    assert made.starts.asked == [(None, None, None)]


@holds("test_sandbox_grant_labels::test_an_interactive")
def test_s173_23_an_interactive_launch_asks_for_no_sandbox() -> None:
    made = interactive(issue(3))
    assert only(made).grant == () and made.starts.asked == []


@holds("test_sandbox_preflight::test_s087_13_without")
def test_s173_23_without_a_sandbox_the_session_starts_unboxed() -> None:
    made = handing(issue(3))
    only(made)
    assert made.starts.begun[0].box is None and not made.kept().sandboxed


@holds(
    "test_sandbox_preflight::test_s087_13_a_",
    "test_sandbox_preflight::test_s087_13_the",
    "test_sandbox_preflight::test_s087_17",
    "test_sandbox_grant_labels::test_a_labels",
)
def test_s173_23_a_sandbox_that_cant_be_built_ends_the_tick_before_any_session_is_stopped_or_started() -> None:
    made = handing(issue(3))
    made.world.sessions.found = (listed("old", "done"),)
    hub = claimed_by(made)
    made.starts.unconfined = ShipmillError("the sandbox can't start on this host", fix="install socat")
    with pytest.raises(ShipmillError, match="can't start on this host") as caught:
        launch(made)
    assert caught.value.fix == "install socat"
    assert since(made, "sandbox") == ["sandbox"]
    assert standing(hub) == {} and made.world.launches.kept is None and made.world.files.kept_walk is None


# the claims


@holds("test_gate_claims::test_s102_8_a_launch", "test_gate_claims::test_s102_8_an_interactive")
@pytest.mark.parametrize("mode", list(SessionMode))
def test_s173_23_each_subject_is_claimed_as_the_session_and_the_session_is_told_its_holder(mode: SessionMode) -> None:
    made = handing(issues(5, 6), agents={"mode": mode, "claim_minutes": 90})
    hub = claimed_by(made)
    only(made)
    holder = Holder(f"gate {FIRST}")
    assert standing(hub) == {5: (str(holder), 90), 6: (str(holder), 90)}
    given = made.starts.begun[0].holder if mode is SessionMode.HEADLESS else made.starts.texts[0][1]
    assert given == holder and made.kept().claims == Claimed(holder, (5, 6), NOW + 90 * MINUTE)


@holds("test_gate_claims::test_s102_8_a_land")
@pytest.mark.parametrize("lost", [False, True])
def test_s173_23_a_due_landing_claims_its_pull_request(lost: bool) -> None:
    made = handing(LAND_DUE, tier=3)
    hub = raced(made, *((8,) if lost else ()))
    found = only(made)
    assert (found.session is None, standing(hub)) == (lost, {} if lost else {8: (f"gate {FIRST}", 60)})
    if lost:
        assert found.decision.reason == "#8 claimed by another holder meanwhile; the next tick walks again"


@holds("test_gate_claims::test_s102_8_an_item", "test_gate_claims::test_s102_8_a_factory")
@pytest.mark.parametrize("why", ["it names no subject", "the gate has no writer of claims"])
def test_s173_23_a_launch_without_a_claim_starts_and_names_no_holder(why: str) -> None:
    made = handing(INCIDENT, tier=1)
    hub = claimed_by(made)
    if why != "it names no subject":
        made = handing(issue(3))
        claims(made.world)
        before = made.world.claims
        assert before is not None
        made.world.claims = replace(before, make=lambda: None)
    assert only(made).session == FIRST
    assert made.starts.begun[0].holder is None and made.kept().claims is None and hub.calls == []


@holds("test_gate_claims::test_s102_3_a_subject")
def test_s173_23_a_subject_claimed_meanwhile_is_cut_and_the_rest_start() -> None:
    made = handing(issues(5, 6))
    hub = raced(made, 5)
    found = only(made)
    handed = found.decision.handing
    assert handed is not None and (handed.item, handed.subjects) == (issues(6), (6,))
    assert made.hands() == {"ISSUES NEW #6": FIRST} and standing(hub) == {6: (f"gate {FIRST}", 60)}
    (start,) = made.starts.begun
    assert "#5" not in start.text and CUT_LINE in start.text


@holds("test_gate_claims::test_s102_3_of")
def test_s173_23_a_launch_that_loses_every_claim_starts_nothing_and_records_nothing() -> None:
    made = handing(issue(3))
    made.world.sessions.found = (listed("old", "done"),)
    raced(made, 3)
    found = launch(made)
    assert (found.chosen.decision.action, found.chosen.decision.reason) == (
        Action.QUIET,
        "#3 claimed by another holder meanwhile; the next tick walks again",
    )
    assert found.chosen.decision.handing is None and (found.begun, found.ready) == ((), ())
    assert since(made, "sandbox") == ["sandbox", "clear the drafts"]
    assert made.world.launches.kept is None and made.world.files.kept_walk is None


@holds("test_gate_journal_gaps::test_s173_23_a_launch_lost")
def test_s173_23_a_launch_that_loses_its_claims_leaves_the_pre_check_wanting_a_walk() -> None:
    made = handing(issue(3))
    prechecked(made.world)
    raced(made, 3)
    pre = made.world.precheck
    launch(made)
    assert pre is not None and made.world.prechecks[-1] == pre.kept


@holds("test_gate_claims::test_s102_6")
def test_s173_23_a_lapsed_claim_is_taken_over() -> None:
    made = handing(issue(3))
    hub = claimed_by(made, ((3, -1),))
    assert only(made).session == FIRST and hub.calls[-2:] == ["commit", "update"]
    assert standing(hub) == {3: (f"gate {FIRST}", 60)}


class Offline(FakeHub):
    def create_commit(self, message: str, parents: object) -> str:
        raise ShipmillError("error connecting to api.github.com")


@holds("test_gate_real_ticks::test_a_claim_that")
def test_s173_23_a_claim_that_cant_be_written_ends_the_tick_before_the_session() -> None:
    made = handing(issue(3))
    claims(made.world)
    before = made.world.claims
    assert before is not None
    made.world.claims = replace(before, make=Offline)
    with pytest.raises(ShipmillError, match="error connecting"):
        launch(made)
    assert made.starts.begun == [] and made.world.launches.kept is None


# a start that fails, and a hand-off read again


@pytest.mark.parametrize("mode", list(SessionMode))
def test_s173_23_a_start_that_fails_leaves_no_hand_no_launch_and_no_walk(mode: SessionMode) -> None:
    made = handing(issue(3), agents={"mode": mode})
    made.starts.fails_at = 1
    with pytest.raises(ShipmillError, match="could not be started"):
        launch(made)
    assert made.world.launches.kept is None and made.world.files.kept_walk is None


@holds("test_gate_hands::test_s061_13")
def test_s173_23_a_hand_off_no_longer_due_starts_nothing_and_records_nothing() -> None:
    made = handing(HANDOFF)
    made.world.github.source = Rereading(made.world.state, [[], [HANDOFF]])
    found = only(made).decision
    reason = "HANDOFF_DUE #4 #5 read again: no longer due; the next tick walks again"
    assert (found.action, found.reason) == (Action.QUIET, reason)
    assert made.starts.begun == [] and made.world.files.kept_walk is None and made.world.launches.kept is None


@holds("test_gate_launch_gaps::test_s173_23_a_hand_off")
def test_s173_23_a_hand_off_all_still_due_starts_whole() -> None:
    made = handing(HANDOFF)
    found = only(made).decision
    assert found.handing is not None and (found.handing.item, found.handing.subjects) == (HANDOFF, ())
    assert CUT_LINE not in made.starts.begun[0].text


# a launch after a session that died


def died(made: LaunchWorld, end: End, before: Deaths | None = None, item: WatchRow | None = None) -> Dead:
    """The gate's last session, on the item it now hands, ended dead"""
    row = issue(3) if item is None else item
    last = replace(launched("s1", row.brief()), fingerprint=item_key(row), deaths=before)
    count = Deaths(1 if before is None else before.count + 1, last.at if before is None else before.since)
    dead = Dead("s1", None, 3, end is End.AUTH, "gone", count, end=end)
    made.world.launches.kept = Launches(last)
    made.world.sessions.dead = dead
    return dead


@holds("test_gate_auth::")
@pytest.mark.parametrize("before", [None, Deaths(1, NOW - HOUR)])
def test_s173_23_a_launch_after_a_death_names_it_and_counts_the_run(before: Deaths | None) -> None:
    made = handing(issue(3))
    dead = died(made, End.ERROR, before)
    found = only(made)
    assert (found.decision.action, found.session) == (Action.SESSION_DEAD, FIRST)
    assert found.decision.reason == f"{dead.summary()}; starting another for 1 finding(s); fix: {dead.fix}"
    assert made.kept().deaths == dead.deaths


@holds("test_gate_pause::test_s089_6", "test_gate_auth::test_a_session")
@pytest.mark.parametrize("end", [End.LIMIT, End.AUTH])
def test_s173_23_an_end_the_account_caused_counts_no_death(end: End) -> None:
    made = handing(issue(3))
    died(made, end)
    assert only(made).decision.action is Action.SESSION_DEAD and made.kept().deaths is None


def test_s173_23_an_end_the_account_caused_keeps_the_deaths_before_it() -> None:
    made = handing(issue(3))
    died(made, End.LIMIT, Deaths(2, NOW - HOUR))
    only(made)
    assert made.kept().deaths == Deaths(2, NOW - HOUR)


def test_s173_23_the_deaths_of_another_item_are_not_this_ones() -> None:
    made = handing(issue(3))
    died(made, End.ERROR, item=issue(9))
    only(made)
    assert made.kept().deaths is None


# the check of [agents] verify


COMMANDS = ("pnpm install", "pnpm test")


@holds("test_gate_verify::test_s064_6_a_headless", "test_gate_verify::test_s064_6_a_passing")
def test_s173_23_the_check_runs_before_the_session_which_starts_whatever_it_says() -> None:
    made = handing(issue(3), agents={"verify": COMMANDS})
    check = verifying(made)
    found = only(made)
    assert (found.session, found.verify) == (FIRST, "1 of 2 commands fail: pnpm test (not found)")
    assert since(made, "plugin read")[:3] == ["plugin read", "run the check", "sandbox"]
    assert check.planned == [COMMANDS] and check.kept == "f1"


@holds("test_gate_verify::test_s064_6_a_check")
def test_s173_23_a_check_that_couldnt_run_is_said_and_leaves_no_result() -> None:
    made = handing(issue(3), agents={"verify": COMMANDS})
    check = verifying(made, error=ShipmillError("git worktree add failed: no origin/main\nmore"))
    found = only(made)
    assert (found.session, found.verify) == (FIRST, "couldn't check: git worktree add failed: no origin/main")
    assert check.kept is None


@holds(
    "test_gate_verify::test_s064_7_a_passing", "test_gate_verify::test_s064_7_a_failing", "test_gate_verify::test_2487"
)
@pytest.mark.parametrize(("kept", "due", "ran"), [("f1", False, False), ("f1", True, True), ("f0", False, True)])
def test_s173_23_a_check_runs_again_once_its_result_is_due(kept: str, due: bool, ran: bool) -> None:
    made = handing(issue(3), agents={"verify": COMMANDS})
    verifying(made, kept=kept, due=due)
    found = only(made)
    assert found.session == FIRST and (found.verify is not None, "run the check" in made.world.seen) == (ran, ran)


@holds("test_gate_verify::test_s064_7_an_interactive")
@pytest.mark.parametrize("agents", [{"mode": INTERACTIVE, "verify": COMMANDS}, {"verify": ()}])
def test_s173_23_an_interactive_gate_or_an_empty_list_checks_nothing(agents: dict[str, object]) -> None:
    made = handing(issue(3), agents=agents)
    check = verifying(made)
    assert only(made).verify is None and check.planned == []


# when what a session was handed became ready


def waited(made: LaunchWorld) -> list[tuple[int | None, dt.datetime, str]]:
    return [(one.subject, one.at, one.source.value) for one in launch(made).ready]


@holds("test_gate_waits::test_s136_2")
@pytest.mark.parametrize(
    ("updated", "log_end", "expected"),
    [(1, None, (1, "updated")), (3, 2, (2, "session_end")), (1, 2, (1, "updated"))],
)
def test_s173_23_a_pull_request_is_ready_once_it_changed_and_its_last_session_ended(
    updated: float, log_end: float | None, expected: tuple[float, str]
) -> None:
    row = WatchRow("PRS_OPEN", REPO, "#8", False, ((8, SHA),), "land")
    made = handing(row, tier=3, agents={"autonomy": AutonomyPolicy(land=Autonomy.ACT)})
    made.world.hands.kept = Handed({"PRS_OPEN #8": hand("s0", 5, head=Head("b" * 40, "SUCCESS"), ended=End.OK)})
    made.world.state.found = Changes("new", pulls={8: Pull(Head(SHA, "SUCCESS"), NOW - updated * HOUR)})
    if log_end is not None:
        made.files.ends["s0"] = NOW - log_end * HOUR
    hours, source = expected
    assert waited(made) == [(8, NOW - hours * HOUR, source)]


@holds("test_gate_waits::test_s136_5")
def test_s173_23_an_item_no_read_dates_is_ready_when_the_tick_saw_it() -> None:
    assert waited(handing(INCIDENT, tier=1)) == [(None, NOW, "seen")]


def test_s173_23_a_session_began_when_the_clock_said_so_after_its_start() -> None:
    made = handing(issue(3))
    made.clock = lambda: NOW + MINUTE
    ((session, at),) = [(one.session, one.at) for one in launch(made).begun]
    assert (session, at) == (FIRST, NOW + MINUTE)


@holds("test_gate_waits::test_s136_3_a_listed_issue_is")
@pytest.mark.parametrize(("closed", "expected"), [(1, (1, "blocker")), (3, (2, "updated"))])
def test_s173_23_a_listed_issue_is_ready_once_it_changed_and_its_last_blocker_closed(
    closed: float, expected: tuple[float, str]
) -> None:
    blockers = tuple(Blocker(REPO, n, True, NOW - at * HOUR) for n, at in ((2, closed), (4, closed + 1)))
    made = handing(issue(3))
    made.world.lists(replace(an_issue(3, NOW - 2 * HOUR), blockers=blockers))
    hours, source = expected
    assert waited(made) == [(3, NOW - hours * HOUR, source)]


@holds("test_gate_waits::test_s136_3_a_listed_issue_whose", "test_gate_waits::test_s136_4")
@pytest.mark.parametrize(
    ("before", "due"),
    [
        (hand("s0", 25, ended=End.NO_GITHUB), 1),  # past retry_hours
        (hand("s0", 5, ended=End.ERROR, errors=1, until=NOW - 2 * HOUR), 2),  # its back-off is over
        (hand("s0", 24 * 8, idle=True, ended=End.OK), 24),  # idle_days, 7 here
    ],
)
def test_s173_23_a_subject_handed_again_by_the_clock_is_ready_when_its_hand_fell_due(before: Hand, due: float) -> None:
    made = handing(issue(3), agents={"idle_days": 7})
    made.world.hands.kept = Handed({"ISSUES NEW #3": before})
    made.world.lists(an_issue(3, before.at - HOUR))
    made.world.state.updated[3] = before.at - HOUR
    made.files.ends["s0"] = before.at + 10 * MINUTE
    assert waited(made) == [(3, NOW - due * HOUR, "due")]


# which items start a session


LAND_ACTS = AutonomyPolicy(land=Autonomy.ACT)
READY_PULL = WatchRow("PRS_OPEN", REPO, "#8", False, ((8, SHA),), "land")


@holds("test_questions_limit::test_s120_3")
@pytest.mark.parametrize(
    ("tier", "row"),
    [
        (3, READY_PULL),
        (4, WatchRow("ISSUES", REPO, "DECIDED #4", True)),
        (6, issue(3)),
    ],
    ids=["landing", "an answer", "triage"],
)
def test_s173_23_at_the_questions_limit_landing_answers_and_triage_start(tier: int, row: WatchRow) -> None:
    made = handing(agents={"questions": 1, "autonomy": LAND_ACTS})
    made.world.state.tiers[4] = [WatchRow("NEEDS_DECISION", REPO, "#7", False)]
    made.world.state.tiers.setdefault(tier, []).append(row)
    found = only(made)
    assert found.session == FIRST and found.decision.handing is not None and found.decision.handing.item == row


@holds("test_gate_uncovered::test_an_interactive")
def test_s173_23_an_interactive_sessions_death_leaves_its_subject_handed_again_and_never_idle() -> None:
    """Its death is on no hand, so only the dead session's name keeps the hand from reading idle"""
    made = interactive(issue(3))
    dead = died(made, End.ERROR, Deaths(2, NOW - 26 * HOUR))
    made.world.sessions.dead = replace(dead, end=None, state="failed")
    last = made.kept()
    made.world.launches.kept = Launches(replace(last, at=NOW - 25 * HOUR, process=None))
    made.world.hands.kept = Handed({"ISSUES NEW #3": hand("s1", 25)})
    made.world.state.updated[3] = NOW - 26 * HOUR
    assert only(made).session == "s9"
    walk = made.world.files.kept_walk
    assert walk is not None and walk.handed.hands["ISSUES NEW #3"] == Hand(GateSession("s9"), NOW)


ISSUE_STATES = ("LEGACY", "REVISIT", "SUSPECT_CLOSE", "MARKER_MALFORMED", "UNREAD", "VERIFY_CLOSED", "HOLD_UNLINKED")
OTHER_ROWS = (
    WatchRow("UPSTREAM_DUE", REPO, "#22 acme/lib#5", True),
    WatchRow("FEEDBACK_DUE", REPO, "2 discussions", True),
    WatchRow("NOT_PUBLISHED", REPO, "v1.2.0", True),
    WatchRow("BASE_RED", REPO, "main at aaaaaaa", True),
    WatchRow("DIRECTION_PENDING", REPO, "#23", True),
    WatchRow("WORK_BRANCH_STALE", REPO, "claude/old", True),
)


@holds("test_gate_real_ticks::test_each")
@pytest.mark.parametrize("row", [*(issue(21, state) for state in ISSUE_STATES), *OTHER_ROWS], ids=WatchRow.brief)
def test_s173_23_each_kind_real_gates_started_on_starts_a_session(row: WatchRow) -> None:
    made = handing(row, tier=tier_of(row))
    made.world.files.swept_kept = None  # so the sweep is due, which reads tier 5's rows and those of no tier
    made.world.state.swept = [row] if tier_of(row) in (5, 7) else []
    found = only(made)
    assert found.session == FIRST and found.decision.handing is not None and found.decision.handing.item == row


def test_s173_23_the_sandbox_is_told_the_apps_login_whose_labels_grant_nothing() -> None:
    made = handing(issue(3), agents={"app_id": 7})
    only(made)
    assert made.starts.asked == [(3, "app-bot[bot]", None)]


@pytest.mark.parametrize("mode", list(SessionMode))
def test_s173_23_a_launch_times_its_check_its_claims_and_its_start(mode: SessionMode) -> None:
    made = handing(issue(3), agents={"mode": mode, "verify": COMMANDS})
    verifying(made)
    claimed_by(made)
    phases: list[str] = []

    @contextmanager
    def timed(phase: str) -> Iterator[None]:
        phases.append(phase)
        yield

    given = made.world.given()
    found = ready(tick(made.world.ports(), given))
    launch_all(replace(made.world.ports(), timed=timed), made.ports(), given, found)
    assert phases == ["verify", "claims", "session_start"]


def test_s173_23_the_hand_of_a_subject_handed_after_idle_days_says_so() -> None:
    made = handing(issue(3), agents={"idle_days": 7})
    made.world.hands.kept = Handed({"ISSUES NEW #3": hand("s0", 24 * 8, idle=True, ended=End.OK)})
    made.world.state.updated[3] = NOW - 24 * 9 * HOUR
    only(made)
    walk = made.world.files.kept_walk
    assert walk is not None and walk.handed.hands["ISSUES NEW #3"] == Hand(GateSession(FIRST), NOW, wake=True)


@pytest.mark.parametrize("mode", list(SessionMode))
def test_s173_23_when_the_wip_limit_holds_every_build_item_the_prompt_says_so(mode: SessionMode) -> None:
    in_progress = WatchRow("ISSUES_IN_PROGRESS", REPO, "#1", False)
    made = handing(in_progress, issue(3, "NEEDS_PR"), issue(4), agents={"mode": mode, "wip": 1})
    only(made)
    text = made.starts.begun[0].text if mode is SessionMode.HEADLESS else made.starts.texts[0][0]
    assert "WIP limit: 1 of your agents' issues are in progress at the limit of 1" in text
