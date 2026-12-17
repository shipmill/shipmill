"""#3067, S-160-6, D-62: a goal plan's plan pair (`plan goal=G-n`) counts only in shipmill's own
text, as the item cache reads it for `items show G-n`: each reader of a plan pair (intake's
plan_pair, plan_goal and is_plan, and through them its plan and goal rows; `goal-plan answer`'s
accept; github.py's read_plan_state; chains' goal_plan) reads a pair a person typed as prose"""

from types import ModuleType
from typing import Any

import pytest

from shipmill import answer
from shipmill.agent_marker import marked
from shipmill.errors import ReleaseError
from shipmill.github import read_plan_state
from shipmill.scripts import chains
from shipmill.state import intake

from . import plans, verdicts
from .test_accepted_plan_work import PlanReads
from .test_answer import MAINTAINERS, FakeHub, goal_plan, item
from .test_intake_plans import BOT, Fake, due, issue, plan, plan_states, triaged
from .test_intake_plans import ist as ist  # noqa: F401  (the fixture)
from .test_plans import POSTED as POSTED_PLAN

APP = {"__typename": "Bot", "login": "shipmill-app"}
OWNER = {"__typename": "User", "login": "maintainer"}
OWN = marked(plans.body("G-1"))  # with the agent marker shipmill gh ends a body with
TYPED = OWN.replace("Written by shipmill.\n<!-- shipmill:agent -->", "").rstrip() + "\n"  # without it


def plan_node(author: dict[str, str], association: str, body: str) -> dict[str, Any]:
    """A goal-plan issue as intake reads it from GraphQL"""
    labels = {"pageInfo": {"hasNextPage": False}, "nodes": [{"name": "goal-plan"}]}
    return {"number": 20, "body": body, "author": author, "authorAssociation": association, "labels": labels}


@pytest.mark.parametrize(
    ("author", "association", "body", "bot_login", "goal"),
    [
        pytest.param(APP, "NONE", OWN, BOT, "G-1", id="the-apps-own"),
        pytest.param(OWNER, "OWNER", OWN, BOT, None, id="a-maintainers-where-the-app-is-set"),
        pytest.param(APP, "NONE", TYPED, BOT, None, id="the-apps-without-the-agent-marker"),
        pytest.param(OWNER, "OWNER", OWN, None, "G-1", id="shipmill-as-the-maintainer"),
        pytest.param(OWNER, "OWNER", TYPED, None, None, id="the-maintainer-typing-it"),
        pytest.param(OWNER, "CONTRIBUTOR", OWN, None, None, id="an-outsiders"),
        pytest.param(APP, "NONE", OWN, None, None, id="another-bots"),
    ],
)
def test_s160_6_intake_reads_a_plan_pair_in_shipmills_own_body_alone(
    author: dict[str, str], association: str, body: str, bot_login: str | None, goal: str | None
) -> None:
    node = plan_node(author, association, body)
    found = intake.plan_pair(node, bot_login)
    assert (None if found is None else found.goal) == goal
    assert intake.plan_goal(node, bot_login) == goal


def test_s160_6_a_maintainers_goal_plan_issue_with_the_pair_is_a_request_not_a_plan() -> None:
    typed = plan_node(OWNER, "OWNER", OWN)
    assert not intake.is_plan(typed, BOT)
    assert intake.is_plan(plan_node(APP, "NONE", OWN), BOT)
    assert intake.is_plan(plan_node(APP, "NONE", "No pair at all\n"), BOT)  # the App opened it


def test_s160_6_intakes_plan_and_goal_rows_count_no_pair_a_person_typed(ist: ModuleType) -> None:
    typed = issue(
        25,
        title="Plan for G-1",
        labels=("goal-plan",),
        association="OWNER",
        author="maintainer",
        body=plan(25, "G-1")["body"],
    )
    served = issue(5, triaged(verdicts.verdict("feature", serves=("G-1",))))
    assert due(ist, Fake([typed, served], plans=[typed]))["G-1"] == ("PLAN_DUE", "requested in #25")
    assert plan_states(ist, Fake(plans=[typed])) == {}
    assert set(plan_states(ist, Fake(plans=[plan(20, "G-1")]))) == {20}


def test_s160_6_goal_plan_answer_accepts_no_pair_a_person_typed() -> None:
    typed = item(["goal-plan"], body=POSTED_PLAN, author="amy")
    hub = FakeHub(typed)
    with pytest.raises(ReleaseError, match="no plan pair of shipmill's own"):
        answer.run(goal_plan("accept"), hub, MAINTAINERS, lambda: frozenset(), print)
    assert hub.written == []
    own = FakeHub(item(["goal-plan"], body=POSTED_PLAN))
    answer.run(goal_plan("accept"), own, MAINTAINERS, lambda: frozenset(), print)
    assert len(own.written) == 1


@pytest.mark.parametrize(
    ("author", "association", "state"),
    [
        pytest.param(APP, "NONE", "PLAN_OPEN", id="the-apps"),
        pytest.param(OWNER, "OWNER", "PLAN_OPEN", id="shipmill-as-the-maintainer"),
        pytest.param({"__typename": "User", "login": "drive-by"}, "CONTRIBUTOR", None, id="an-outsiders"),
    ],
)
def test_s160_6_read_plan_state_reads_no_pair_a_person_typed(
    author: dict[str, str], association: str, state: str | None
) -> None:
    assert read_plan_state(PlanReads((), author=author, association=association), "o/demo", 5) == state


def test_s160_6_chains_reads_an_unlabelled_issues_pair_in_shipmills_own_body_alone() -> None:
    unlabelled: dict[str, Any] = {"labels": {"nodes": []}}
    body = OWN
    assert chains.goal_plan(unlabelled, body, True)
    assert not chains.goal_plan(unlabelled, body, False)  # a pair a person typed is prose
    assert chains.goal_plan({"labels": {"nodes": [{"name": "goal-plan"}]}}, "Plan G-1\n", False)
