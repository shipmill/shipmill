"""#2300: an accepted plan's kept item still under its closed goal proposal (spec 106) is moved
under the plan, not named as another parent (D-114, refined); any other parent stays D-114's"""

import re
from collections.abc import Mapping
from types import ModuleType
from typing import Any

from .test_intake_plans import BOT, Fake, existing_plan, open_plan, owner, plan_states
from .test_intake_plans import ist as ist  # the fixture


def parent(
    number: int,
    *,
    state: str = "CLOSED",
    labels: tuple[str, ...] = ("goal-proposal",),
    association: str = "NONE",
    author: str = "shipmill-app",
    bot: bool = True,
    repo: str = "o/r",
) -> dict[str, Any]:
    """A parent issue as the existing items' parent query reads it; by default the App's closed proposal"""
    return {
        "number": number,
        "state": state,
        "repository": {"nameWithOwner": repo},
        "author": {"__typename": "Bot" if bot else "User", "login": author.removesuffix("[bot]")},
        "authorAssociation": association,
        "labels": {"pageInfo": {"hasNextPage": False}, "nodes": [{"name": n} for n in labels]},
    }


class Parents(Fake):
    """Fake, its parent query answering each item's whole parent node; the plan's own when not given"""

    def __init__(self, nodes: Mapping[int, dict[str, Any] | None], **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self.nodes = nodes

    def __call__(self, query: str, variables: dict[str, Any]) -> dict[str, Any]:
        asked = [int(n) for n in re.findall(r"\bp(\d+): issue\(", query)]
        if not asked:
            return super().__call__(query, variables)
        self.asked.append(query)
        mine = {"number": self.plan, "repository": {"nameWithOwner": "o/r"}}
        return {"data": {"repository": {f"p{n}": {"parent": self.nodes.get(n, mine)} for n in asked}}}


def read(ist: ModuleType, nodes: Mapping[int, dict[str, Any] | None]) -> tuple[tuple[str, str], Parents]:
    fake = Parents(nodes, plans=[open_plan(20, owner("accept", 10), body=existing_plan())])
    return plan_states(ist, fake, filing=ist.gh_filing("o/r", BOT, fake))[20], fake


def test_2300_an_item_under_a_closed_trusted_goal_proposal_reads_owed_and_names_the_move(ist: ModuleType) -> None:
    row, fake = read(ist, {212: parent(90), 213: parent(90)})
    assert row == ("PLAN_ACCEPTED", "move from #90: #212, #213")
    # still one batched read of the parents, now with what the move is decided on
    (asked,) = [q for q in fake.asked if re.search(r"\bp\d+: issue\(", q)]
    for field in ("state", "authorAssociation", "author", "labels"):
        assert field in asked
    # a person's proposal (OWNER, MEMBER, COLLABORATOR) moves too, and each proposal is named
    person = parent(91, association="MEMBER", author="maintainer", bot=False)
    assert read(ist, {212: parent(90), 213: person})[0] == ("PLAN_ACCEPTED", "move from #90: #212; move from #91: #213")
    # beside an item still to link, both are named; once moved and linked, nothing is left
    assert read(ist, {212: parent(90), 213: None})[0] == ("PLAN_ACCEPTED", "not linked: #213; move from #90: #212")
    assert read(ist, {})[0] == ("PLAN_FILED", "nothing to file")


def test_2300_any_other_parent_still_reads_another_parent(ist: ModuleType) -> None:
    others = {
        "an open proposal": parent(90, state="OPEN"),
        "an untrusted author's proposal": parent(90, association="NONE", author="stranger", bot=False),
        "another bot's proposal": parent(90, author="other-app[bot]"),
        "a closed issue that is no proposal": parent(90, labels=("goal-plan",)),
        "another repository's closed proposal": parent(90, repo="other/x"),
    }
    for why, node in others.items():
        assert read(ist, {212: node, 213: None})[0] == ("PLAN_ACCEPTED", "not linked: #213; another parent: #212"), why
    mixed = read(ist, {212: parent(90), 213: parent(91, state="OPEN")})[0]
    assert mixed == ("PLAN_ACCEPTED", "move from #90: #212; another parent: #213")
