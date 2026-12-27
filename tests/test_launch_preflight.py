"""Which refused launch pauses the host for every gate (#2492, D-167), and what lifts such a pause"""

import datetime as dt

import pytest

from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.bucket import Bucket
from shipmill.domain.gate.credential import ClaudeAuth
from shipmill.domain.gate.gate_records import Action
from shipmill.domain.gate.launch_preflight import (
    LaunchRefusal,
    LaunchStop,
    LoadedPlugin,
    PausedBy,
    github_answers,
    hooks_stop,
    host_version,
    host_wide_pause,
    login_passes,
)
from shipmill.domain.gate.preflight_pause import Preflight
from shipmill.github_auth import GitHubAuth
from shipmill.hooks import HookTest

NOW = dt.datetime(2026, 12, 25, 9, 0, tzinfo=dt.UTC)
BY = PausedBy("acme/widget", "login", Bucket("host"), ("/gates/widget",))
USER = LoadedPlugin("1.2.3", keyed=False, project="/work/widget")
FAILED = HookTest("the hook let a push through", "update the plugin")
SLOW = HookTest("the Stop hook didn't finish: timed out after 10 s", "wait", timed_out=True)
OUTAGE = GitHubAuth("GitHub answers 502", "wait", outage=True)


def refusal(
    action: Action,
    *,
    auth: ClaudeAuth | None = None,
    github: GitHubAuth | None = None,
    hooks: HookTest | None = None,
    loaded: LoadedPlugin | None = USER,
) -> LaunchRefusal:
    return LaunchRefusal(action, auth, github, hooks, loaded)


@pytest.mark.parametrize(
    ("refused", "cause", "key", "version"),
    [
        (refusal(Action.CLAUDE_AUTH, auth=ClaudeAuth("not logged in")), Preflight.CLAUDE, "login", None),
        (refusal(Action.GITHUB_AUTH, github=OUTAGE), Preflight.GITHUB, "host", None),
        (refusal(Action.HOOKS_FAILED, hooks=FAILED), Preflight.HOOKS, None, "1.2.3"),
        (refusal(Action.HOOKS_FAILED, hooks=SLOW), Preflight.SLOW, None, "1.2.3"),  # #3739
    ],
)
def test_a_cause_of_the_host_pauses_it(
    refused: LaunchRefusal, cause: Preflight, key: str | None, version: str | None
) -> None:
    pause = host_wide_pause(refused, BY, NOW)
    assert pause is not None
    assert (pause.cause, pause.key, pause.version, pause.repo, pause.at) == (cause, key, version, "acme/widget", NOW)


@pytest.mark.parametrize(
    "refused",
    [
        pytest.param(refusal(Action.LAUNCH, github=OUTAGE, hooks=FAILED), id="a launch that goes on"),
        pytest.param(refusal(Action.GITHUB_AUTH, github=GitHubAuth("a 404", "install the App")), id="a refused App"),
        pytest.param(refusal(Action.HOOKS_FAILED, hooks=HookTest(None, None, skipped=True)), id="a skipped test"),
        pytest.param(refusal(Action.HOOKS_FAILED, hooks=HookTest("x", "y", unread=True)), id="an unread test"),
        pytest.param(refusal(Action.HOOKS_FAILED, hooks=FAILED, loaded=None), id="no install read"),
        pytest.param(
            refusal(Action.HOOKS_FAILED, hooks=FAILED, loaded=LoadedPlugin("1.2.3", keyed=True, project="/work")),
            id="a project's own install",
        ),
        pytest.param(
            refusal(Action.HOOKS_FAILED, hooks=HookTest("bad /gates/widget/.claude/settings.json", "fix it")),
            id="the gate's checkout named",
        ),
        pytest.param(
            refusal(Action.HOOKS_FAILED, hooks=HookTest("bad /work/widget/.claude/settings.json", "fix it")),
            id="the project named",
        ),
    ],
)
def test_a_refusal_of_the_gates_own_pauses_no_other_gate(refused: LaunchRefusal) -> None:
    assert host_wide_pause(refused, BY, NOW) is None


def test_an_outage_without_a_bucket_pauses_nothing() -> None:
    by = PausedBy("acme/widget", "login", None, ())
    assert host_wide_pause(refusal(Action.GITHUB_AUTH, github=OUTAGE), by, NOW) is None


def test_a_hooks_pause_lifts_on_the_hosts_own_install_alone() -> None:
    def unread() -> LoadedPlugin | None:
        raise ShipmillError("claude plugin list failed")

    assert host_version(lambda: USER)() == "1.2.3"
    assert host_version(lambda: LoadedPlugin("1.2.3", keyed=True, project="/work"))() is None
    assert [host_version(read)() for read in (None, lambda: None, unread)] == [None, None, None]


def test_a_login_and_an_outage_lift_only_on_an_answer() -> None:
    passes, fails = login_passes(lambda: ClaudeAuth(None)), login_passes(lambda: ClaudeAuth("not logged in"))
    assert passes is not None and passes()
    assert fails is not None and not fails()
    refused, down = github_answers(lambda: GitHubAuth("a 404", "install the App")), github_answers(lambda: OUTAGE)
    assert refused is not None and refused()  # a refusal is an answer: the launch's own preflight reads it
    assert down is not None and not down()
    assert login_passes(None) is None and github_answers(None) is None


@pytest.mark.parametrize(
    "found",
    [
        pytest.param(HookTest("no claude on PATH", "install Claude Code", skipped=True), id="skipped"),
        pytest.param(FAILED, id="failed"),
    ],
)
def test_s026_16_a_skipped_or_failed_self_test_stops_a_headless_launch_alone(found: HookTest) -> None:
    """D-40: an unattended session is where a miss goes unseen; an interactive launch goes on"""
    assert hooks_stop(found, headless=True) == LaunchStop(Action.HOOKS_FAILED, found.reason())
    assert hooks_stop(found, headless=False) is None


@pytest.mark.parametrize(
    "found",
    [
        pytest.param(HookTest(None, None, "refused each"), id="passed"),
        pytest.param(HookTest("the settings can't be read", "fix them", unread=True), id="unread"),
    ],
)
def test_s026_16_a_passed_or_unread_self_test_stops_no_launch(found: HookTest) -> None:
    assert hooks_stop(found, headless=True) is None
    assert hooks_stop(found, headless=False) is None
