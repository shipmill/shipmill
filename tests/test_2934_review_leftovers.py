"""#2934: the leftovers of spec 158's build reviews. Every login check reads a login as GitHub
serves it (a legacy login's trailing hyphen or `--`, a managed user's `_shortcode`, #2926); the
facts take an unfilled placeholder only in the `{Bk}` form specs.py split writes, and a revert
marker only naming pull requests from #1"""

from pathlib import Path

import pytest

from shipmill.commands.gate import host_login
from shipmill.domain import grammar
from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.person_token import UserLogin
from shipmill.domain.items import command_marks
from shipmill.domain.marks.agent_marker import marked
from shipmill.domain.marks.mention import bare_mention
from shipmill.forge import item_facts
from shipmill.forge.change_check import assignee_logins
from shipmill.ops.composed import nobody
from shipmill.policy import agents as policy_agents

from . import threads
from . import watch_out as ws
from .test_app_gh import host
from .test_s158_triage_facts import REPO as FACTS_REPO
from .test_s158_triage_facts import issue, said

__all__ = ["host"]  # the fixture, shared with test_app_gh

# Logins GitHub serves that today's sign-up grammar refuses (#2926)
SERVED = ("amy-", "amy--b", "amy_ab12")


# -- 1. every login check reads a login as GitHub serves it ------------------------------------


@pytest.mark.parametrize("login", SERVED)
def test_a_role_holder_may_be_any_login_github_serves(login: str) -> None:
    assert str(policy_agents.Login(login)) == login


@pytest.mark.parametrize("login", ("amy[bot]", "@org/team", "amy b", ""))
def test_a_role_holder_is_still_no_bot_team_or_text(login: str) -> None:
    with pytest.raises(ShipmillError):
        policy_agents.Login(login)


@pytest.mark.parametrize("login", SERVED)
def test_ask_to_takes_any_login_github_serves(login: str) -> None:
    assert nobody(f"@{login}") is None
    assert nobody("amy b") is not None


@pytest.mark.parametrize("login", SERVED)
def test_a_bare_mention_of_any_login_github_serves_is_caught(login: str) -> None:
    assert bare_mention(f"Thanks @{login} for the report") == login
    assert bare_mention(f"Thanks `@{login}` for the report") is None


@pytest.mark.parametrize("login", SERVED)
def test_the_gates_host_may_be_any_login_github_serves(login: str, tmp_path: Path) -> None:
    assert host_login(tmp_path, lambda cmd, cwd: f"{login}\n") == login


@pytest.mark.parametrize("login", SERVED)
def test_the_walk_reads_an_assignee_of_any_login_github_serves(login: str) -> None:
    assert assignee_logins({"number": 3, "assignees": {"nodes": [{"login": login}]}}) == [login]


# -- 3. a revert marker names pull requests from #1 --------------------------------------------


def test_a_revert_marker_naming_pull_request_0_is_no_revert() -> None:
    marker = marked("#0 was reverted by #5.\n<!-- shipmill:reverted pull=#0 by=#5 -->")
    assert command_marks.reverted(marker) is None
    facts = item_facts.issue_facts(issue(said(marker)), FACTS_REPO)
    # the marker's comment and the body's reading
    assert [command_marks.reverted_of(c.opening, "/".join(FACTS_REPO)) for c in facts.comments] == [None, None]
    assert command_marks.reverted(marked("#4 was reverted by #05.\n<!-- shipmill:reverted pull=#4 by=#05 -->")) is None
    assert command_marks.reverted(threads.reverted(4, 5)) == command_marks.RevertMark(4, 5)


# -- 1, F-1 of the review: the relays' DECISION_BY, the mentions and the remaining login checks --


@pytest.mark.parametrize("login", SERVED)
@pytest.mark.parametrize("form", ("`@{}`, relayed by shipmill", "@{}, relayed by shipmill", "@{}"))
def test_a_relay_by_any_login_github_serves_names_it(login: str, form: str) -> None:
    line = "Decision by " + form.format(login)
    credited = grammar.DECISION_BY_NAMED.match(line)
    assert credited is not None and login in (credited["bare"], credited["span"])


@pytest.mark.parametrize("login", SERVED)
def test_a_mention_of_any_login_github_serves_is_read(login: str) -> None:
    # a check-waiting's login is its pair's `who` now, no mention read from prose (spec 160 part 3d)
    assert grammar.PERSON.fullmatch(login) is not None


@pytest.mark.parametrize("login", SERVED)
def test_the_remaining_login_checks_take_any_login_github_serves(login: str) -> None:
    assert str(UserLogin(login)) == login
    assert ws.LOGIN.fullmatch(login) is not None and grammar.LOGIN.fullmatch(login) is not None


def test_a_user_login_is_still_no_bot() -> None:
    with pytest.raises(ShipmillError):
        UserLogin("amy[bot]")
