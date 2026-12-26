"""Spec 173, slice 16: a tick up to its first reads (`reconcile/opening.py`, steps 1 to 11). `holds` names the
old whole-tick cases each test holds"""

import datetime as dt
from pathlib import Path

import pytest

from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.credential import (
    ApiKey,
    Credential,
    CredentialKind,
    KeySource,
    Token,
    TokenRefused,
    TokenSource,
)
from shipmill.domain.gate.gate_records import Action, LastResult
from shipmill.domain.gate.gate_session import GateSession, ItemLine
from shipmill.domain.gate.launch import Launches
from shipmill.domain.gate.session_waits import Waiting
from shipmill.policy.agents import Mode
from shipmill.policy.autonomy import Hold
from shipmill.reconcile.tick import tick

from .old_cases import holds
from .tick_world import HOUR, MINUTE, NOW, World, config, ended, launched, listed, prechecked, runs

KEY = Path("/keys/console-key")
HELD = Hold(("#9 stop",))


def waited(session: str, stopped: bool) -> Waiting:
    return Waiting(GateSession(session), "shipmill acme/app", NOW - HOUR, 60, stopped)


# -- the checkout and Claude's credential


@holds("test_gate::test_a_checkout_of_another", "test_product_token::test_s038_3")
def test_a_checkout_of_another_repo_fails_the_tick_before_it_reads_a_session() -> None:
    world = World()
    world.checkout.refused = ShipmillError("origin is another repo", "clone it")
    with pytest.raises(ShipmillError, match="origin is another repo"):
        tick(world.ports(), world.given())
    assert world.seen == ["checkout"]


@holds(
    "test_gate_token::test_s035_5",
    "test_gate_token::test_s035_6",
    "test_gate_token::test_s035_7",
    "test_gate_token::test_s035_8",
    "test_gate_token::test_s035_9",
    "test_gate_api_key::test_s100_4",
    "test_gate_api_key::test_s100_5",
    "test_gate_api_key::test_s100_6",
    "test_gate_api_key::test_s100_21",
    "test_gate_reads_as::test_s093_12",
)
@pytest.mark.parametrize(
    ("source", "kind"), [(TokenSource(KEY), CredentialKind.TOKEN_FILE), (KeySource(KEY), CredentialKind.API_KEY)]
)
def test_a_refused_credential_file_ends_the_tick_before_the_sessions(
    source: TokenSource | KeySource, kind: CredentialKind
) -> None:
    world = World(credential=Credential(source, None, TokenRefused(KEY, "has mode 0644", "chmod 600 it")))
    found = ended(tick(world.ports(), world.given())).decision
    assert (found.action, found.facts.credential) == (Action.CLAUDE_AUTH, kind)
    assert "has mode 0644" in found.reason and "chmod 600 it" in found.reason
    assert found.checks.login is not None and found.checks.login.token == KEY
    assert world.seen == ["checkout"]


@holds("test_gate_api_key::test_s100_8")
@pytest.mark.parametrize("mode", list(Mode))
def test_an_api_key_starts_headless_sessions_alone(mode: Mode) -> None:
    world = World(config(mode), Credential(KeySource(KEY), ApiKey(KEY, "made-up", NOW)))
    found = ended(tick(world.ports(), world.given())).decision
    if mode is Mode.INTERACTIVE:
        assert (found.action, found.facts.headless) == (Action.CLAUDE_AUTH, False)
        assert "sessions" not in world.seen
    else:
        assert (found.action, found.facts.credential) == (Action.QUIET, CredentialKind.API_KEY)


def test_a_subscription_token_may_start_interactive_sessions() -> None:
    """S-100-8 is the API key's rule, not the token's"""
    world = World(config(Mode.INTERACTIVE), Credential(TokenSource(KEY), Token(KEY, "made-up", NOW)))
    assert ended(tick(world.ports(), world.given())).decision.action is Action.QUIET


# -- a session that runs or waits


@holds(
    "test_gate::test_a_busy_session",
    "test_gate::test_a_working_session",
    "test_gate_running_reads::test_s103_31",
    "test_app::test_with_app_id_set_a_tick_that_reads_no_state",
)
def test_a_working_session_ends_the_tick_before_the_pre_check_and_the_hold() -> None:
    world = World()
    prechecked(world)
    world.github.holding = HELD
    world.sessions.found = (listed("a"),)
    found = ended(tick(world.ports(), world.given())).decision
    assert (found.action, found.reason) == (Action.RUNNING, "session a is still working: claude attach a")
    assert not {"pre-check", "hold", "refresh"} & set(world.seen)


@holds("test_gate_auth::test_an_interactive_session_that_waits")
@holds("test_gate_running::test_s048_15_an_interactive", "test_gate_stalled::test_s048_16_json_names_an_interactive")
def test_the_gates_own_interactive_session_names_its_item_and_minutes() -> None:
    world = World()
    world.launches.kept = Launches(launched("a", minutes=25))
    world.sessions.found = (listed("a"),)
    found = ended(tick(world.ports(), world.given())).decision
    assert found.reason == "session a on NEW #3, running 25 min: claude attach a"
    assert found.running is not None and (found.running.item, found.running.minutes) == ("NEW #3", 25)


@holds(
    "test_gate_headless::test_s005_20_a_running",
    "test_gate_headless::test_s005_20_a_headless",
    "test_gate_headless::test_s005_20_it_still",
    "test_gate_running::test_s048_15_a_headless",
    "test_gate_stalled::test_s048_16_json_names_a_headless",
    "test_gate_auth::test_a_session_that_still_runs",
)
def test_a_headless_launch_whose_process_runs_ends_the_tick() -> None:
    world, last = World(), launched()
    world.launches.kept = Launches(last)
    world.machine.runs["s1"] = runs(last)
    found = ended(tick(world.ports(), world.given())).decision
    assert (found.action, found.reason, found.running) == (Action.RUNNING, "session s1 runs", runs(last).running)
    assert "hold" not in world.seen


@holds("test_gate::test_a_blocked", "test_gate_decisions::test_s005_15_the_session")
@holds(
    "test_gate_waiting::test_a_held_tick_still_records",
    "test_gate::test_a_hold_names",
    "test_gate_waiting::test_s003_15",
)
def test_a_session_that_waits_on_the_user_lets_the_hold_decide_first() -> None:
    world = World()
    world.sessions.found = (listed("b", "blocked"),)
    world.sessions.waiting = (waited("b", stopped=False),)
    asks = ended(tick(world.ports(), world.given()))
    assert (asks.decision.action, asks.waiting) == (Action.WAITING, world.sessions.waiting)
    assert asks.decision.reason == "session b waits on you: claude attach b"
    world.github.holding = HELD
    held = ended(tick(world.ports(), world.given()))
    assert (held.decision.action, held.waiting) == (Action.HELD, world.sessions.waiting)
    assert held.decision.reason.endswith("; still open: claude stop b")


@holds("test_gate_waiting::test_s003_12", "test_gate_waiting::test_s003_17")
def test_a_session_stopped_for_waiting_too_long_is_gone_for_the_rest_of_the_tick() -> None:
    world = World()
    world.sessions.found = (listed("b", "blocked"), listed("c", "blocked"))
    world.sessions.waiting = (waited("b", stopped=True), waited("c", stopped=False))
    world.github.holding = HELD
    found = ended(tick(world.ports(), world.given()))
    assert found.decision.reason.endswith("; still open: claude stop c")
    assert [w.session for w in found.waiting] == ["b", "c"]


# -- the hold


@holds(
    "test_gate::test_a_hold_starts",
    "test_gate::test_a_hold_launches",
    "test_gate_decisions::test_s005_12_a_tick_that_reads_no_state",
    "test_gate_decisions::test_s005_15_a_tick_that_reads_no_config",
    "test_gate_refused::test_s052_10_a_tick_that_reads_no_config",
)
def test_a_hold_starts_nothing_and_reads_no_state() -> None:
    world = World()
    world.github.holding = HELD
    found = ended(tick(world.ports(), world.given())).decision
    assert (found.action, found.reason) == (Action.HELD, "held by shipmill-hold #9: no session starts")
    assert not {"refresh", "settings", "change check", "login check", "github check"} & set(world.seen)


@holds("test_gate_running_reads::test_a_held_repo_with_its_session_stalled")
def test_a_hold_names_a_stalled_session_and_stops_none() -> None:
    """D-15"""
    world, last = World(), launched()
    world.launches.kept = Launches(last)
    world.machine.runs["s1"] = runs(last, stalled=True)
    world.github.holding = HELD
    assert ended(tick(world.ports(), world.given())).decision.action is Action.HELD
    assert "stop s1" not in world.seen


@holds("test_gate_precheck::test_s103_7_a_tick_without")
def test_a_pre_check_that_wants_nothing_decides_the_hold_from_the_kept_one() -> None:
    world = World()
    prechecked(world, runs=False, hold=HELD.issues)
    assert ended(tick(world.ports(), world.given())).decision.action is Action.HELD
    assert "hold" not in world.seen
    assert [r.digest for r in world.prechecks[-1].reads] == ["new"]


@holds("test_gate_precheck::test_s103_7_no_launch")
def test_a_pre_check_that_runs_reads_the_hold_and_keeps_it() -> None:
    """S-103-7: the hold as read now, not as kept, is what decides and what precheck.json holds"""
    world = World()
    prechecked(world, runs=True, hold=("#1 old",))
    world.github.holding = HELD
    assert "#9" in ended(tick(world.ports(), world.given())).decision.reason
    assert [kept.hold for kept in world.prechecks] == [HELD.issues, HELD.issues]
    world.github.holding = Hold()
    assert ended(tick(world.ports(), world.given())).decision.action is Action.QUIET


# -- the host's pauses


@holds("test_github_budget::test_s114_9", "test_gate_outside_ends::test_s095_4")
def test_the_buckets_pause_ends_the_tick_before_any_github_read() -> None:
    """S-114-9"""
    world = World()
    prechecked(world)
    world.pauses.host = world.host
    world.host.early = "github_limit: at the reserve"
    found = ended(tick(world.ports(), world.given())).decision
    assert (found.action, found.reason) == (Action.PAUSED, "github_limit: at the reserve")
    assert not {"pre-check", "hold", "the host's own pauses"} & set(world.seen)


@holds("test_gate_host_preflight::test_after_one_gates")
def test_the_hosts_own_pause_is_read_before_the_pre_check_with_no_session_to_settle() -> None:
    """D-167"""
    world = World()
    prechecked(world)
    world.pauses.host = world.host
    world.host.late = "hooks_failed: exit 1"
    assert ended(tick(world.ports(), world.given())).decision.reason == "hooks_failed: exit 1"
    assert not {"pre-check", "hold"} & set(world.seen)


@holds("test_gate_host_preflight::test_a_finished")
def test_an_end_not_recorded_yet_is_recorded_before_the_hosts_own_pause_decides() -> None:
    """#2492"""
    world, last = World(), launched()
    world.launches.kept = Launches(last)
    world.sessions.result = LastResult(GateSession("s1"), ItemLine("NEW #3"), NOW - MINUTE)
    world.pauses.host = world.host
    world.host.late = "claude_auth: logged out"
    assert ended(tick(world.ports(), world.given())).decision.action is Action.PAUSED
    assert world.seen.index("write last-result.json") < world.seen.index("the host's own pauses")
    again = world.seen.copy()
    world.seen.clear()
    assert ended(tick(world.ports(), world.given())).decision.action is Action.PAUSED
    assert "write last-result.json" in again and "write last-result.json" not in world.seen
    assert "hold" not in world.seen


@holds(
    "test_gate_live_pauses::test_s116_14_under_the_cap",
    "test_gate_live_pauses::test_s116_14_a_session_the_gate",
    "test_gate_uncovered::test_a_bucket_pause",
)
def test_above_max_sessions_1_an_early_pause_names_the_live_sessions_and_stops_none() -> None:
    """S-116-14"""
    world, last = World(config(max_sessions=3)), launched()
    world.launches.kept = Launches(last, ())
    world.machine.runs["s1"] = runs(last)
    world.sessions.found = (listed("x"),)
    world.pauses.host = world.host
    world.host.early = "github_limit: paused"
    found = ended(tick(world.ports(), world.given())).decision
    assert found.action is Action.PAUSED
    assert found.reason.startswith("github_limit: paused; still running, left to end on their own: ")
    assert "session s1" in found.reason and "session x" in found.reason
    assert found.running is not None and found.running.session == "s1"
    assert "stop s1" not in world.seen


@holds("test_gate_live_pauses::test_s116_14_at_max_sessions_1")
def test_at_max_sessions_1_a_pause_names_no_session() -> None:
    world, last = World(), launched()
    world.launches.kept = Launches(last)
    world.machine.runs["s1"] = runs(last)
    world.pauses.host = world.host
    world.host.early = "github_limit: paused"
    found = ended(tick(world.ports(), world.given())).decision
    assert (found.reason, found.running) == ("github_limit: paused", None)


def test_the_time_a_pause_is_read_is_the_ticks() -> None:
    """The minutes a paused tick names go by the tick's start"""
    world, last = World(config(max_sessions=2)), launched(minutes=42)
    world.launches.kept = Launches(last, ())
    world.machine.runs["s1"] = runs(last)
    world.pauses.host = world.host
    world.host.early = "paused"
    assert "running 42 min" in ended(tick(world.ports(), world.given())).decision.reason
    assert last.at == NOW - dt.timedelta(minutes=42)


def test_a_hold_names_the_sessions_still_open_and_no_ended_one() -> None:
    world = World(config(max_sessions=3))
    world.sessions.found = (listed("x"), listed("b", "blocked"), listed("d", "done"))
    world.github.holding = HELD
    found = ended(tick(world.ports(), world.given())).decision
    assert found.action is Action.HELD
    assert found.reason.endswith("; still open: claude stop x, claude stop b")


def test_above_max_sessions_1_an_ended_live_launch_is_recorded_before_the_hosts_own_pause_decides() -> None:
    """#2492: its end is read on this tick alone, so the pause waits for it"""
    world, last, live = World(config(max_sessions=3)), launched(), launched("s2", pid=8)
    world.launches.kept = Launches(last, (live,))
    world.machine.runs["s1"] = runs(last)
    world.pauses.host = world.host
    world.host.late = "claude_auth: logged out"
    found = ended(tick(world.ports(), world.given())).decision
    assert found.action is Action.PAUSED and "session s1" in found.reason and "s2" not in found.reason
    assert world.launches.kept == Launches(last, ())


def test_a_pre_check_that_wants_nothing_keeps_what_it_read_though_no_hold_stands() -> None:
    world = World()
    prechecked(world, runs=False)
    assert ended(tick(world.ports(), world.given())).decision.action is Action.QUIET
    assert world.precheck is not None and world.prechecks == [world.precheck.kept]
