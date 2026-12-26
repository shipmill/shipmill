"""Spec 173, slice 16: a tick between its sessions and its state read (`reconcile/settling.py`,
`reconcile/pausing.py`, steps 17 to 28): the last session's end, the QUIET of a pre-check that wants nothing, the
refreshed config, the pauses an end writes and the App. `holds` names the old whole-tick cases each test holds"""

import datetime as dt
from dataclasses import replace
from pathlib import Path

import pytest

from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.checkout import Detached
from shipmill.domain.gate.credential import ApiKey, Credential, CredentialKind, KeySource, Token, TokenSource
from shipmill.domain.gate.credential_pause import CredentialPause
from shipmill.domain.gate.gate_records import Action, End, Hand, Handed, Head, InFlight, LastResult
from shipmill.domain.gate.gate_session import GateSession, ItemLine
from shipmill.domain.gate.host_pause import HostPause
from shipmill.domain.gate.launch import Launch, Launches
from shipmill.domain.gate.precheck import digest_of
from shipmill.domain.gate.preflight_pause import Preflight, PreflightPause
from shipmill.domain.gate.session_state import Dead, Deaths
from shipmill.domain.gate.walk_records import Questions
from shipmill.policy.agents import AgentsConfig, Login, Mode, RoleName
from shipmill.policy.autonomy import Hold
from shipmill.policy.roles import ResolvedRole
from shipmill.reconcile.tick import tick
from shipmill.reconcile.tick_ports import Given

from .old_cases import holds
from .tick_world import (
    HOUR,
    MINUTE,
    NOW,
    REPO,
    CredentialSide,
    World,
    claimed,
    claims,
    config,
    ended,
    launched,
    prechecked,
    runs,
    standing,
)

LAST = launched("s1")
RESULT = LastResult(GateSession("s1"), ItemLine("NEW #3"), NOW - MINUTE)
KEY = Path("/keys/console-key")


def after(last: Launch = LAST, end: End | None = None) -> World:
    """The tick after that launch's session: it ended dead with that end, or with None well"""
    world = World()
    world.launches.kept = Launches(last)
    if end is not None:
        world.sessions.dead = Dead(last.session, Path("/log"), 40, False, "boom", Deaths(1, last.at), end=end)
        world.machine.ends[last.session] = end
    return world


# -- the last session's end


@holds(
    "test_gate_in_flight::test_s048_24_the_first_tick",
    "test_gate_in_flight::test_s048_24_an_interactive_session_listed",
)
def test_the_first_tick_after_a_result_records_it_and_says_it() -> None:
    world = after()
    world.sessions.result = RESULT
    found = ended(tick(world.ports(), world.given())).decision
    assert (world.files.result, found.action) == (RESULT, Action.QUIET)
    assert found.in_flight is None or found.in_flight.result == RESULT
    world.seen.clear()
    tick(world.ports(), world.given())
    assert "write last-result.json" not in world.seen


@holds(
    "test_gate_api_key_pause::test_s100_12_a_dead",
    "test_gate_token::test_s035_13",
    "test_gate_in_flight::test_s048_24_a_dead",
    "test_gate_in_flight::test_s048_24_a_session_without",
)
def test_a_session_that_died_or_gave_no_result_records_none() -> None:
    dead = after(end=End.ERROR)
    dead.sessions.result = RESULT
    none = after()
    for world in (dead, none):
        tick(world.ports(), world.given())
        assert world.files.result is None


def test_a_dead_sessions_end_names_the_credential_file_the_gate_uses() -> None:
    """Spec 035: the fix of a refused credential is the file's, not the login's"""
    world = after(end=End.ERROR)
    world.credential = Credential(TokenSource(KEY), Token(KEY, "made-up", NOW))
    dead = ended(tick(world.ports(), world.given())).decision.facts.dead
    assert dead is not None and (dead.token, dead.credential) == (KEY, CredentialKind.TOKEN_FILE)
    world.credential = None
    dead = ended(tick(world.ports(), world.given())).decision.facts.dead
    assert dead is not None and dead.token is None


# -- the QUIET of a pre-check that wants nothing


def kept_flight(world: World, flight: InFlight) -> None:
    assert world.precheck is not None
    world.precheck = replace(world.precheck, kept=replace(world.precheck.kept, flight=flight))


@holds(
    "test_gate_precheck::test_s103_1_an_unchanged",
    "test_gate_precheck_move::test_s138_12_an_unchanged",
    "test_gate_precheck::test_s103_11_a_tick_without",
    "test_gate_fetch_once::test_2502_a_quiet_tick",
    "test_questions_limit::test_s120_7_an_unchanged_pre_check",
)
def test_a_pre_check_that_wants_nothing_reads_nothing_else_and_is_quiet() -> None:
    world = World()
    prechecked(world, runs=False)
    world.files.questions_kept = Questions(1, (5,))
    found = ended(tick(world.ports(), world.given())).decision
    assert found.action is Action.QUIET
    assert found.reason.startswith("no change since 2026-10-04T11:00+00:00; pre-check unchanged; ")
    assert found.walk is not None and found.walk.said.questions == Questions(1, (5,))
    assert found.walk.said.run.precheck is not None
    assert not {"refresh", "settings", "change check", "hold"} & set(world.seen)


@holds(
    "test_gate_precheck::test_s103_1_the_quiet_line",
    "test_gate_quiet_handed::test_s138_10_a_pre_checks",
    "test_gate_quiet_handed::test_s138_11",
)
def test_that_quiet_names_what_was_in_flight_with_its_hands_and_the_last_result() -> None:
    world = World()
    prechecked(world, runs=False)
    world.files.result = RESULT
    kept_flight(world, InFlight(ci=(7,), failing=(8,)))
    hand = Hand(GateSession("s1"), NOW - HOUR, Head("abc", "FAILURE"), ended=End.OK)
    world.hands.kept = Handed({"PRS_OPEN #8": hand})
    found = ended(tick(world.ports(), world.given())).decision
    assert found.in_flight is not None and found.in_flight.result == RESULT
    assert [h.number for h in found.in_flight.handed] == [8]
    assert "#7" in found.reason and "#8" in found.reason


def test_that_quiet_reads_no_hand_when_nothing_in_flight_is_an_agents() -> None:
    """S-138-10: pull requests waiting on CI alone need no `handed.json`, and no settings"""
    world = World()
    prechecked(world, runs=False)
    kept_flight(world, InFlight(ci=(7,)))
    found = ended(tick(world.ports(), world.given())).decision
    assert found.in_flight is not None and found.in_flight.handed == ()
    assert "settings" not in world.seen


@holds("test_gate_quiet_handed::test_s138_10_a_pull_request_a_live")
def test_that_quiet_holds_a_live_sessions_pull_request_while_it_runs() -> None:
    world = World(config(max_sessions=2))
    prechecked(world, runs=False)
    world.launches.kept = Launches(LAST, ())
    world.machine.runs["s1"] = runs(LAST)
    kept_flight(world, InFlight(failing=(8,)))
    world.hands.kept = Handed({"PRS_OPEN #8": Hand(GateSession("s1"), NOW - 48 * HOUR, Head("abc", "FAILURE"))})
    found = ended(tick(world.ports(), world.given())).decision
    assert "1 of 2 sessions running: session s1" in found.reason
    live = found.in_flight
    del world.machine.runs["s1"]
    gone = ended(tick(world.ports(), world.given())).decision.in_flight
    assert live is not None and gone is not None and live.handed != gone.handed


@holds("test_gate_held::test_s130_14_a_malformed_held_json_fails")
@pytest.mark.parametrize("runs_check", [True, False])
def test_a_malformed_held_json_fails_a_walking_tick_and_a_quiet_one(runs_check: bool) -> None:
    world = World()
    prechecked(world, runs=runs_check)
    world.files.held = ShipmillError("held.json is malformed", "remove it")
    with pytest.raises(ShipmillError, match=r"held\.json is malformed"):
        tick(world.ports(), world.given())
    assert "refresh" not in world.seen


# -- the refreshed config


@holds("test_app::test_s004_2_app_key_is", "test_app::test_s004_2_app_key_without_app_id")
def test_an_app_key_without_an_app_id_fails_the_tick_after_the_refresh() -> None:
    world = World()
    with pytest.raises(ShipmillError, match="sets no app_id") as failed:
        tick(world.ports(), Given(REPO, NOW, app_key_named=True))
    assert failed.value.fix == "set [agents] app_id in .github/shipmill.toml, or drop --app-key"
    assert "refresh" in world.seen and "change check" not in world.seen


def test_a_refresh_that_makes_the_gate_interactive_stops_an_api_key() -> None:
    """S-100-8 again, by the config the refresh brought"""
    world = World(credential=Credential(KeySource(KEY), ApiKey(KEY, "made-up", NOW)))
    read: list[AgentsConfig] = [config(Mode.INTERACTIVE), config()]
    found = ended(tick(replace(world.ports(), settings=lambda: read.pop()), world.given())).decision
    assert (found.action, found.facts.headless, read) == (Action.CLAUDE_AUTH, False, [])


@holds("test_gate_prune::test_a_refresh")
def test_a_gate_worktree_the_refresh_detached_is_said() -> None:
    """#247"""
    world = World()
    world.checkout.detached = Detached(Path("/gates/app"), "fix/3-a")
    assert ended(tick(world.ports(), world.given())).decision.facts.detached == world.checkout.detached


@holds(
    "test_gate_config_once::test_2502_a_walk",
    "test_gate_fetch_once::test_2502_a_tick_whose_head",
    "test_gate_uncovered::test_2502_a_checkout",
)
def test_a_pre_check_that_saw_origins_head_spares_the_state_read_its_fetch() -> None:
    """D-158: the landing branch is current when the kept digest is the head's"""
    world = World()
    read, seen = {"refs/remotes/origin/main": "abc"}, digest_of("abc")
    for shas, head, settled in ((read, seen, True), ({}, seen, False), (read, "another", False), (read, None, False)):
        world.checkout.origin.shas = shas
        prechecked(world, head=head)
        world.seen.clear()
        tick(world.ports(), world.given())
        assert ("settled main" in world.seen) is settled
        assert world.github.reads[-1].fetched == ("main" if settled else None)


# -- the pauses an end writes


def limit(session: str = "s1") -> CredentialPause:
    return CredentialPause(End.LIMIT, session, NOW)


@holds(
    "test_gate_pause::test_s089_6_while",
    "test_gate_pause::test_s089_6_any",
    "test_gate_limit_end_claims::test_s157_1_a_limit",
    "test_gate_api_key_pause::test_s100_14_a_login",
    "test_gate_github_auth::test_s048_5",
)
def test_a_paused_credential_starts_nothing_once_the_claims_are_let_go() -> None:
    last = claimed(LAST, 3)
    world = after(last, End.LIMIT)
    hub = claims(world, last)
    world.pauses.credentials = CredentialSide(reason="limit: a usage limit stopped session s1")
    found = ended(tick(world.ports(), world.given())).decision
    assert (found.action, found.reason) == (Action.PAUSED, "limit: a usage limit stopped session s1")
    assert found.facts.dead is not None and found.facts.headless is True
    assert standing(hub) == {}
    assert not {"app", "change check", "login check"} & set(world.seen)


@holds("test_gate_uncovered::test_another_credentials", "test_gate_live_pauses::test_s116_13_a_limit")
def test_only_an_end_on_this_gates_credential_is_handed_to_its_pause() -> None:
    for ran_with, seen in (("login", limit()), ("0123456789abcdef", None)):
        world = after(replace(LAST, credential=ran_with), End.LIMIT)
        side = world.pauses.credentials = Noting({"s1": limit()})
        tick(world.ports(), world.given())
        assert side.asked == [seen]


class Noting(CredentialSide):
    """The pauses it was asked by: what this tick wrote for the gate's own credential"""

    def __init__(self, notes: dict[str, CredentialPause]) -> None:
        super().__init__(notes=notes)
        self.asked: list[CredentialPause | None] = []

    def holds(self, noted: CredentialPause | None, retry: dt.timedelta) -> str | None:
        self.asked.append(noted)
        return super().holds(noted, retry)


@holds("test_gate_live_pauses::test_s116_13_the_end_is_read_once")
def test_a_live_launchs_end_on_this_credential_counts_when_the_newest_wrote_none() -> None:
    world = after()
    world.agents = config(max_sessions=3)
    world.launches.kept = Launches(LAST, (replace(launched("s2", pid=8), credential="login"),))
    side = world.pauses.credentials = Noting({"s2": limit("s2")})
    tick(world.ports(), world.given())
    assert side.asked == [limit("s2")]


HOST = HostPause(End.DISK, "s1", NOW)
NETWORK = PreflightPause(Preflight.NETWORK, "host", NOW, REPO, "no route", "wait", session="s2")
REFUSED = PreflightPause(Preflight.REFUSED, "login", NOW, REPO, "403", "ask", session="s2")


@holds(
    "test_gate_limit_end_claims::test_s157_1_a_github_limit",
    "test_gate_limit_end_claims::test_s157_1_a_tick_held",
    "test_gate_uncovered::test_a_session_whose_end_paused",
    "test_gate_outside_ends::test_s095_3",
)
@pytest.mark.parametrize("end", [End.DISK, End.GITHUB_LIMIT, End.NETWORK])
def test_an_end_that_pauses_the_host_keeps_its_claims_until_that_pause_is_over(end: End) -> None:
    last = claimed(LAST, 3)
    world = after(last, end)
    hub = claims(world, last)
    world.pauses.host = world.host
    world.host.paused = "the host is paused"
    found = ended(tick(world.ports(), world.given())).decision
    assert (found.action, found.reason) == (Action.PAUSED, "the host is paused")
    assert (standing(hub), world.launches.kept) == ({3: ("gate s1", 60)}, Launches(last))
    world.host.paused, world.sessions.dead = None, None
    tick(world.ports(), world.given())
    assert (standing(hub), world.launches.kept) == ({}, Launches(LAST))


@holds(
    "test_gate_limit_end_claims::test_s157_1_a_live",
    "test_gate_uncovered::test_a_live_launchs_network",
    "test_gate_live_pauses::test_s116_13_a_github_limit",
)
@pytest.mark.parametrize(
    ("host", "by_end", "kept"), [(HOST, None, True), (None, NETWORK, True), (None, REFUSED, False), (None, None, False)]
)
def test_a_live_launchs_end_that_pauses_the_host_keeps_the_newests_claims_too(
    host: HostPause | None, by_end: PreflightPause | None, kept: bool
) -> None:
    last = claimed(LAST, 3)
    world = after(last)
    world.agents = config(max_sessions=3)
    world.launches.kept = Launches(last, (launched("s2", pid=8),))
    hub = claims(world, last)
    world.pauses.host = world.host
    world.host.notes = {} if host is None else {"s2": host}
    world.host.end_notes = {} if by_end is None else {"s2": by_end}
    world.host.paused = "the host is paused"
    assert ended(tick(world.ports(), world.given())).decision.action is Action.PAUSED
    assert standing(hub) == ({3: ("gate s1", 60)} if kept else {})


@holds("test_session_network_end::test_an_api_403", "test_session_network_end::test_one_probe_gate")
def test_a_pause_by_an_end_is_asked_last_and_an_ok_end_may_lift_it() -> None:
    world = after()
    world.pauses.host = world.host
    world.host.by_end = "claude_refused: 403"
    assert ended(tick(world.ports(), world.given())).decision.reason == "claude_refused: 403"
    world.host.paused = "disk: full"
    assert ended(tick(world.ports(), world.given())).decision.reason == "disk: full"
    world.pauses.credentials = CredentialSide(reason="limit")
    assert ended(tick(world.ports(), world.given())).decision.reason == "limit"


@holds("test_gate_live_pauses::test_s116_14_a_live_session_still")
def test_a_pause_beside_live_sessions_names_them() -> None:
    world, live = after(), launched("s2", pid=8)
    world.agents = config(max_sessions=3)
    world.launches.kept = Launches(LAST, (live,))
    world.machine.runs["s2"] = runs(live)
    world.pauses.credentials = CredentialSide(reason="limit")
    found = ended(tick(world.ports(), world.given())).decision
    assert found.reason.startswith("limit; still running, left to end on their own: ") and "s2" in found.reason


# -- the App


class Verdict:
    problem: str | None = "the key is refused"
    fix: str | None = "download it again"
    ok = False
    outage = False
    notices = ()

    def reason(self) -> str:
        return f"GitHub can't be reached ({self.problem})"


@holds(
    "test_gate_github_auth::test_s048_4_a_failed_app_check",
    "test_gate_github_auth::test_s048_4_any_other",
    "test_gate_github_auth::test_s048_4_github_answering",
    "test_gate_github_auth::test_s048_4_github_rate_limiting",
    "test_gate_headless::test_s005_11_a_failing",
    "test_gate_headless::test_d21_an_interactive_tick_whose_app",
    "test_app::test_s004_3",
    "test_app::test_s004_5",
)
@pytest.mark.parametrize("mode", list(Mode))
def test_an_app_that_fails_its_check_reads_no_state_and_may_pause_the_host(mode: Mode) -> None:
    world = World(replace(config(mode), app_id=7))
    world.github.app_error, world.github.app_verdict = ShipmillError("HTTP 401"), Verdict()
    found = ended(tick(world.ports(), world.given())).decision
    assert (found.action, found.reason) == (Action.GITHUB_AUTH, "GitHub can't be reached (the key is refused)")
    assert found.checks.github is world.github.app_verdict
    assert [(r.action, r.github) for r in world.checks.refusals] == [(Action.GITHUB_AUTH, world.github.app_verdict)]
    assert "change check" not in world.seen


@holds("test_gate_headless::test_s005_11_headless_with_app_id_and_no_app")
def test_an_app_id_with_no_app_check_given_fails_the_tick() -> None:
    world = World(replace(config(), app_id=7))
    world.github.app_error = ShipmillError("app_id 7 is set, but no App check was given")
    with pytest.raises(ShipmillError, match="no App check was given"):
        tick(world.ports(), world.given())
    assert world.checks.refusals == [] and "change check" not in world.seen


def test_a_held_repo_asks_nothing_of_the_app() -> None:
    world = World(replace(config(), app_id=7))
    world.github.holding = Hold(("#9 stop",))
    assert ended(tick(world.ports(), world.given())).decision.action is Action.HELD
    assert "app" not in world.seen


# -- what an end wrote on the host's pauses


def host_after(last: Launch | None, end: End | None = None) -> World:
    world = World() if last is None else after(last, end)
    world.pauses.host = world.host
    return world


def test_with_no_launch_on_record_no_end_is_asked_to_pause_the_host() -> None:
    world = host_after(None)
    tick(world.ports(), world.given())
    assert (world.host.noted, world.host.ends) == ([None], [])


@pytest.mark.parametrize("newest", [True, False], ids=["the newest wrote one", "a live one alone"])
def test_the_host_holds_by_the_pause_this_tick_wrote_the_newests_first(newest: bool) -> None:
    world, own = host_after(LAST), HostPause(End.DISK, "s1", NOW)
    live = replace(own, session="s2")
    world.agents = config(max_sessions=3)
    world.launches.kept = Launches(LAST, (launched("s2", pid=8),))
    world.host.notes = {"s1": own, "s2": live} if newest else {"s2": live}
    tick(world.ports(), world.given())
    assert world.host.noted == [own if newest else live]


@holds("test_gate_live_pauses::test_s116_13_an_ok")
@pytest.mark.parametrize(
    ("last", "end", "asked"),
    [
        (LAST, None, [("s1", End.OK)]),
        (LAST, End.NETWORK, [("s1", End.NETWORK)]),
        (replace(LAST, process=None), None, []),
        (replace(LAST, process=None), End.NETWORK, [("s1", End.NETWORK)]),
    ],
    ids=["headless, ended well", "headless, died", "interactive, ended", "interactive, died"],
)
def test_an_end_is_asked_whether_it_pauses_the_host_unless_nobody_knows_it(
    last: Launch, end: End | None, asked: list[tuple[str, End]]
) -> None:
    world = host_after(last, end)
    tick(world.ports(), world.given())
    assert world.host.ends == asked


def test_a_death_with_no_known_end_pauses_no_host() -> None:
    world = host_after(LAST, End.NETWORK)
    assert world.sessions.dead is not None
    world.sessions.dead = replace(world.sessions.dead, end=None)
    tick(world.ports(), world.given())
    assert world.host.ends == []


def test_the_pauses_the_ends_wrote_are_handed_on_the_newests_first() -> None:
    world, own = host_after(LAST), replace(NETWORK, session="s1")
    world.agents = config(max_sessions=3)
    world.launches.kept = Launches(LAST, (launched("s2", pid=8),))
    world.host.end_notes = {"s1": own, "s2": REFUSED}
    tick(world.ports(), world.given())
    assert world.host.ended == [own, REFUSED]


def test_the_sweeps_writes_are_made_for_the_maintainers_alone() -> None:
    world = after()
    world.github.resolved = (
        ResolvedRole(RoleName("maintainer"), (Login("amy"),), (), False),
        ResolvedRole(RoleName("release"), (Login("bob"),), (), False),
    )
    tick(world.ports(), world.given())
    assert world.github.maintainers == ("amy",)


def test_a_pause_read_after_the_sessions_are_settled_still_says_the_last_one_died() -> None:
    world = host_after(LAST, End.ERROR)
    world.agents = config(max_sessions=3)
    world.launches.kept = Launches(LAST, ())
    world.host.late = "claude_auth: logged out"
    found = ended(tick(world.ports(), world.given())).decision
    assert found.action is Action.PAUSED and found.facts.dead == world.sessions.dead is not None


def test_of_two_live_ends_that_pause_the_host_the_first_holds() -> None:
    world, first = host_after(LAST), HostPause(End.DISK, "s2", NOW)
    world.agents = config(max_sessions=3)
    world.launches.kept = Launches(LAST, (launched("s2", pid=8), launched("s3", pid=9)))
    world.host.notes = {"s2": first, "s3": replace(first, session="s3")}
    tick(world.ports(), world.given())
    assert world.host.noted == [first]


def test_an_end_that_would_pause_the_host_releases_its_claims_once_no_pause_holds_the_tick() -> None:
    last = claimed(LAST, 3)
    world = host_after(last, End.NETWORK)
    hub = claims(world, last)
    assert ended(tick(world.ports(), world.given())).decision.action is not Action.PAUSED
    assert (standing(hub), world.launches.kept) == ({}, Launches(LAST))
