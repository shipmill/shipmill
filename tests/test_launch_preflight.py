"""Which refused launch pauses the host for every gate (#2492, D-167), and what lifts such a pause"""

import datetime as dt

import pytest

from shipmill.domain.gate.bucket import Bucket
from shipmill.domain.gate.credential import ClaudeAuth
from shipmill.domain.gate.gate_records import Action
from shipmill.domain.gate.launch_preflight import (
    LaunchRefusal,
    PausedBy,
    github_answers,
    host_wide_pause,
    login_passes,
)
from shipmill.domain.gate.preflight_pause import Preflight
from shipmill.forge.auth_preflight import GitHubAuth

NOW = dt.datetime(2026, 12, 25, 9, 0, tzinfo=dt.UTC)
BY = PausedBy("acme/widget", "login", Bucket("host"))
OUTAGE = GitHubAuth("GitHub answers 502", "wait", outage=True)


def refusal(
    action: Action,
    *,
    auth: ClaudeAuth | None = None,
    github: GitHubAuth | None = None,
) -> LaunchRefusal:
    return LaunchRefusal(action, auth, github)


@pytest.mark.parametrize(
    ("refused", "cause", "key"),
    [
        (refusal(Action.CLAUDE_AUTH, auth=ClaudeAuth("not logged in")), Preflight.CLAUDE, "login"),
        (refusal(Action.GITHUB_AUTH, github=OUTAGE), Preflight.GITHUB, "host"),
    ],
)
def test_a_cause_of_the_host_pauses_it(refused: LaunchRefusal, cause: Preflight, key: str) -> None:
    pause = host_wide_pause(refused, BY, NOW)
    assert pause is not None
    assert (pause.cause, pause.key, pause.repo, pause.at) == (cause, key, "acme/widget", NOW)


@pytest.mark.parametrize(
    "refused",
    [
        pytest.param(refusal(Action.LAUNCH, github=OUTAGE), id="a launch that goes on"),
        pytest.param(refusal(Action.GITHUB_AUTH, github=GitHubAuth("a 404", "install the App")), id="a refused App"),
    ],
)
def test_a_refusal_of_the_gates_own_pauses_no_other_gate(refused: LaunchRefusal) -> None:
    assert host_wide_pause(refused, BY, NOW) is None


def test_an_outage_without_a_bucket_pauses_nothing() -> None:
    by = PausedBy("acme/widget", "login", None)
    assert host_wide_pause(refusal(Action.GITHUB_AUTH, github=OUTAGE), by, NOW) is None


def test_a_login_and_an_outage_lift_only_on_an_answer() -> None:
    passes, fails = login_passes(lambda: ClaudeAuth(None)), login_passes(lambda: ClaudeAuth("not logged in"))
    assert passes is not None and passes()
    assert fails is not None and not fails()
    refused, down = github_answers(lambda: GitHubAuth("a 404", "install the App")), github_answers(lambda: OUTAGE)
    assert refused is not None and refused()  # a refusal is an answer: the launch's own preflight reads it
    assert down is not None and not down()
    assert login_passes(None) is None and github_answers(None) is None
