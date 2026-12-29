"""#2922, spec 158: a person's item (its roles, assignees, milestone, hand-offs, done reports and
still-waits comments) and an issue's decisions (a goal's plan or proposal, the pool review's
record, a relay counted or refused against its question) are facts, `model.ItemFacts`, that the
triage rule reads with no text, and give the readings the node's text gives, before and after a
round trip through the item cache's row"""

import json
from pathlib import Path
from typing import Any

import pytest

from shipmill.domain import reference
from shipmill.domain.errors import ShipmillError
from shipmill.domain.items import item, item_rules, item_text, kind, readings, triage_text
from shipmill.domain.marks import codec, question_family
from shipmill.domain.marks import verdicts as marks_verdicts
from shipmill.domain.marks.agent_marker import marked
from shipmill.forge import item_facts
from shipmill.ops.relay import relay_body
from shipmill.store.codec import encode

from . import questions, threads, triage_rules, verdicts
from .test_s158_pull_facts import OWN_PART, cross, pr
from .test_s158_triage_facts import BOT, QUESTION, REPO, T0, author, issue, relay_of, round_trip, said
from .test_triage_state import forward

AGENT = "<!-- shipmill:agent -->"
HANDOFF = threads.handoff("> Run the migration")
STILL = threads.still_waits("The migration still waits on the vendor")
TRIAGED = verdicts.verdict("implement", ". A bug in the parser")
PLAN = verdicts.filed("#8, #9")
COUNTED = questions.relay(1, by="amy", asked_body=QUESTION)
REFUSED = marked(relay_body(question_family.REPO, {"by": "amy", "option": 3, "refused": "format"}, [], "me"))
LEGACY = f"Decision by `@amy`\n\nown:\n\n{AGENT}"  # a legacy relay: prose no reader reads (spec 160 section 6)
OTHER_QUESTION = questions.question("which mode?", ("fast", "safe"), to="amy")
ROLES: item_rules.Roles = {"maintainer": (("amy",), ()), "design": (("dee",), ("@o/designers",))}
PARENT_CLOSED = "2026-12-15T09:30:00Z"


def person(
    *comments: dict[str, Any],
    labels: tuple[str, ...] = ("human",),
    assigned: tuple[str, ...] = ("bob",),
    milestone: str | None = None,
    parent: dict[str, Any] | None = None,
    **kw: Any,
) -> dict[str, Any]:
    """An open issue, a person's item by default, assigned, with its milestone and parent"""
    node = issue(*comments, labels=labels, **kw)
    node.update(
        assignees={"nodes": [{"login": a} for a in assigned]},
        milestone=None if milestone is None else {"title": milestone},
        parent=parent,
    )
    return node


def parent(
    state: str = "OPEN", milestone: str | None = None, repo: str = "o/r", closed: str | None = None
) -> dict[str, Any]:
    return {
        "number": 3,
        "state": state,
        "closedAt": closed,
        "repository": {"nameWithOwner": repo},
        "milestone": None if milestone is None else {"title": milestone},
    }


def built(*comments: dict[str, Any], **kw: Any) -> dict[str, Any]:
    """An agents' issue, triaged implement first"""
    return person(said(TRIAGED, minute=0), *comments, **{"labels": (), "assigned": (), **kw})


def asked(body: str = QUESTION, minute: int = 1, who: str = BOT, association: str = "NONE") -> dict[str, Any]:
    return said(body, who, association, minute)


# Every path of a person's item and of the decisions, each as the node's text reads it
NODES: dict[str, dict[str, Any]] = {
    "human, no assignee": person(assigned=()),
    "role, no assignee": person(labels=("role:design", "role:ops"), assigned=()),
    "assigned, not handed off": person(),
    "handed off by the owner": person(said(HANDOFF, minute=1)),
    "handed off by the bot": person(said(HANDOFF, BOT, "NONE", 1)),
    "handed off by an outsider": person(said(HANDOFF, "eve", "NONE", 1)),
    "done by the assignee": person(said(HANDOFF, minute=1), said("Done, it ran", "bob", "NONE", 2)),
    "done by an outsider": person(said(HANDOFF, minute=1), said("DONE", "eve", "NONE", 2)),
    "done by a member": person(said(HANDOFF, minute=1), said("done.", "carl", "MEMBER", 2)),
    "done before the hand-off": person(said("Done", "bob", "NONE", 1), said(HANDOFF, minute=2)),
    "done, then handed off again": person(
        said(HANDOFF, minute=1), said("Done", "bob", "NONE", 2), said(HANDOFF, minute=3)
    ),
    "two assignees, the second reports": person(
        said(HANDOFF, minute=1), said("done", "Dee", "NONE", 2), assigned=("bob", "dee")
    ),
    "parent closed": person(parent=parent("CLOSED", closed=PARENT_CLOSED)),
    "parent closed, still waits by the owner after": person(
        said(STILL, minute=45), parent=parent("CLOSED", closed=PARENT_CLOSED)
    ),
    "parent closed, still waits before its close": person(
        said(STILL, minute=10), parent=parent("CLOSED", closed=PARENT_CLOSED)
    ),
    "parent closed, still waits by an agent's marker": person(
        said(f"{STILL}\n\n{AGENT}", minute=45), parent=parent("CLOSED", closed=PARENT_CLOSED)
    ),
    "parent closed, still waits by the bot": person(
        said(f"{STILL}\n\n{AGENT}", BOT, "NONE", 45), parent=parent("CLOSED", closed=PARENT_CLOSED)
    ),
    "parent closed, still waits by an outsider": person(
        said(STILL, "eve", "NONE", 45), parent=parent("CLOSED", closed=PARENT_CLOSED)
    ),
    "parent closed with no close time": person(parent=parent("CLOSED")),
    "parent of another repo closed": person(parent=parent("CLOSED", repo="X/Lib", closed=PARENT_CLOSED)),
    "an agents' issue under a closed parent": built(parent=parent("CLOSED", closed=PARENT_CLOSED)),
    "off its parent's milestone": built(parent=parent(milestone="1.5.0")),
    "in another milestone": built(milestone="1.6.0", parent=parent(milestone="1.5.0")),
    "in its parent's milestone": built(milestone="1.5.0", parent=parent(milestone="1.5.0")),
    "its parent has no milestone": built(milestone="1.5.0", parent=parent()),
    "its parent's repo spelled in capitals": built(parent=parent(milestone="1.5.0", repo="O/R")),
    "its parent in another repo's milestone": built(parent=parent(milestone="1.5.0", repo="x/lib")),
    "a person's item off milestone": person(parent=parent(milestone="1.5.0")),
    "handed off, its part merged after": person(said(HANDOFF, minute=1))
    | {"timelineItems": forward([cross(pr(20, "MERGED", OWN_PART, by=BOT, association="NONE", merged=5))])},
    "handed off, its part merged after, still waits after": person(said(HANDOFF, minute=1), said(STILL, minute=9))
    | {"timelineItems": forward([cross(pr(20, "MERGED", OWN_PART, by=BOT, association="NONE", merged=5))])},
    "a goal's plan": built(said(PLAN, minute=1), labels=("goal-plan",)),
    "a goal's plan, an outsider's verdict last": built(
        said(PLAN, minute=1), said(verdicts.verdict("implement"), "eve", "NONE", 2), labels=("goal-plan",)
    ),
    "a plan verdict by an outsider": built(said(PLAN, "eve", "NONE", 1), labels=("goal-plan",)),
    "a plan verdict without the label": built(said(PLAN, minute=1)),
    "a postponed verdict, no plan": built(
        said(verdicts.verdict("postponed", " for 1.5"), minute=1), labels=("goal-plan",)
    ),
    "a goal plan holding on its items": built(
        said(PLAN, minute=1), said("Waits on #8.", minute=2), labels=("goal-plan",)
    )
    | {"body": "Depends on #9"},
    "a goal proposal by the owner": person(labels=("goal-proposal",), assigned=()),
    "a goal proposal by the bot": person(
        labels=("goal-proposal",), assigned=(), by=author(BOT, bot=True), association="NONE"
    ),
    "a goal proposal by an outsider": person(
        labels=("goal-proposal",), assigned=(), by=author("eve"), association="NONE"
    ),
    "a goal proposal by a deleted account": person(labels=("goal-proposal",), assigned=(), association="NONE")
    | {"author": None},
    "the pool review's record": person(labels=("shipmill-pool-review",), assigned=()),
    "an outsider's pool review": person(
        labels=("shipmill-pool-review",), assigned=(), by=author("eve"), association="NONE"
    ),
    "a relay counted": built(asked(), said(COUNTED, BOT, "NONE", 2)),
    "a relay refused": built(asked(), said(REFUSED, BOT, "NONE", 2)),
    "a legacy relay": built(asked(), said(LEGACY, BOT, "NONE", 2)),
    "a relay, then a triage verdict": built(asked(), said(COUNTED, BOT, "NONE", 2), said(TRIAGED, minute=3)),
    "a relay by an outsider": built(asked(), said(COUNTED, "eve", "NONE", 2)),
    "a relay before any question": built(said(COUNTED, BOT, "NONE", 1)),
    "a relay to the newer of two questions": built(
        asked(), asked(OTHER_QUESTION, 2), said(questions.relay(1, by="amy", asked_body=OTHER_QUESTION), BOT, "NONE", 3)
    ),
    "a relay to the older of two questions": built(
        asked(OTHER_QUESTION, 1),
        asked(minute=2),
        said(questions.relay(1, by="amy", asked_body=OTHER_QUESTION), BOT, "NONE", 3),
    ),
    "a person asked after the bot, then a relay": built(
        asked(), asked(minute=2, who="amy", association="OWNER"), said(REFUSED, BOT, "NONE", 3)
    ),
    "an outsider's question, then a relay": built(asked(who="eve", association="NONE"), said(REFUSED, BOT, "NONE", 2)),
    "two relays, the newer counts": built(asked(), said(REFUSED, BOT, "NONE", 2), said(COUNTED, BOT, "NONE", 3)),
}
BOTS = (None, BOT)
ROLE_FLAGS = (None, ROLES)
STATES = {("o", "r", 8): "OPEN", ("o", "r", 9): "OPEN"}


def classify(
    node: dict[str, Any],
    bot: str | None,
    roles: item_rules.Roles | None,
    person: item_text.Person | None = None,
    decisions: item_rules.Decisions | None = None,
) -> tuple[str, str]:
    return triage_rules.classify_open(
        node,
        "Triage:",
        "postponed",
        STATES,
        None,
        REPO,
        bot,
        {},
        roles=roles,
        issues=frozenset(STATES),
        person=person,
        decisions=decisions,
    )


@pytest.mark.parametrize("name", sorted(NODES))
def test_a_persons_item_and_its_decisions_read_from_the_facts_as_from_the_text(tmp_path: Path, name: str) -> None:
    node = NODES[name]
    facts = item_facts.issue_facts(node, REPO)
    kept = round_trip(tmp_path / "shipmill", facts)
    assert kept == facts
    for bot in BOTS:
        person, decisions = item_rules.person_text(node, REPO, bot), item_rules.decisions_text(node, bot)
        for read in (facts, kept):
            assert item_text.person_facts(read, bot, item_rules.parent_read(node)) == person, bot
            assert item_rules.decisions_facts(read, bot) == decisions, bot
        assert triage_text.remark_notes(kept.comments, bot) == triage_text.decision_notes(node, bot)


@pytest.mark.parametrize("name", sorted(NODES))
def test_the_triage_rule_reads_the_facts_person_and_decisions_as_the_texts(tmp_path: Path, name: str) -> None:
    node = NODES[name]
    kept = round_trip(tmp_path / "shipmill", item_facts.issue_facts(node, REPO))
    for bot in BOTS:
        person = item_text.person_facts(kept, bot, item_rules.parent_read(node))
        decisions = item_rules.decisions_facts(kept, bot)
        for roles in ROLE_FLAGS:
            assert classify(node, bot, roles, person, decisions) == classify(node, bot, roles), (bot, roles)


def test_the_fixtures_reach_every_state_a_person_or_a_decision_decides() -> None:
    found = {classify(n, bot, roles)[0] for n in NODES.values() for bot in BOTS for roles in ROLE_FLAGS}
    assert found >= {
        "NO_ASSIGNEE",
        "ASSIGN_DUE",
        "OFF_MILESTONE",
        "STALE_HANDOFF",
        "HANDOFF_DUE",
        "WITH_PERSON",
        "VERIFY_DUE",
        "RELAY_REFUSED",
        "DECIDED",
        "TRIAGED",
    }
    assert classify(NODES["parent closed"], BOT, None) == ("STALE_HANDOFF", "parent o/r#3 closed")
    assert classify(NODES["handed off, its part merged after"], BOT, None) == (
        "STALE_HANDOFF",
        "#20 merged after the hand-off",
    )
    assert classify(NODES["handed off by the owner"], BOT, None) == (
        "WITH_PERSON",
        "with @bob since 2026-12-15T09:01:00Z",
    )
    assert classify(NODES["a relay refused"], BOT, None) == ("RELAY_REFUSED", "relay not counted: format")
    # spec 160: the marker names no option's words, so the newer question counts it as the older does
    assert classify(NODES["a relay to the older of two questions"], BOT, None)[0] == "DECIDED"
    assert classify(NODES["a legacy relay"], BOT, None)[0] != "DECIDED"
    assert classify(NODES["a relay to the newer of two questions"], BOT, None) == (
        "DECIDED",
        "answered by @amy, relayed",
    )
    assert classify(NODES["role, no assignee"], BOT, ROLES) == (
        "ASSIGN_DUE",
        "assign @dee @amy (role:design role:ops); role:ops undefined",
    )


def test_a_relay_is_bound_to_every_question_before_it_and_keeps_no_words(tmp_path: Path) -> None:
    """S-158-2, as #2925 amended it: a relay's facts hold each earlier question's refusal reason,
    never an option's or the answer's words; the reader picks the question by its trust rule.
    Spec 160 section 2: the reason is the marker's refused=, the same against every question"""
    node = NODES["a relay to the older of two questions"]
    relay = relay_of(item_facts.issue_facts(node, REPO).comments[-2])  # the last is the body's reading
    assert relay is not None and (relay.by, relay.refused) == ("amy", None)
    refused = built(asked(OTHER_QUESTION, 1), asked(minute=2), said(REFUSED, BOT, "NONE", 3))
    reason = relay_of(item_facts.issue_facts(refused, REPO).comments[-2])
    assert reason is not None and (reason.by, reason.refused) == ("amy", "format")
    stored = json.dumps(encode(item_facts.issue_facts(node, REPO), T0).row)
    for words in ("fast", "safe", "--x", "--y", "Decision needed", "migration"):
        assert words not in stored
    before = relay_of(item_facts.issue_facts(NODES["a relay before any question"], REPO).comments[-2])
    assert before is not None and (before.by, before.refused) == ("amy", None)


def test_the_facts_carry_a_persons_item_with_no_text() -> None:
    facts = item_facts.issue_facts(NODES["two assignees, the second reports"], REPO)
    assert facts.assignees == ("bob", "dee") and facts.milestone is None
    # dee's done report counts by its reading, done=yes, not its text (spec 160 section 3)
    read = readings.remark_readings(facts.comments, BOT)
    assert [readings.says(read.get(r.id or 0), "done") for r in facts.comments[:-1]] == [False, True]
    assert item_facts.issue_facts(NODES["in another milestone"], REPO).milestone == "1.6.0"
    plan = marks_verdicts.of(item_facts.issue_facts(NODES["a goal's plan"], REPO).comments[1].opening)
    assert plan is not None and plan.plan and plan.word == "plan"
    planned = marks_verdicts.of(item_facts.issue_facts(NODES["a postponed verdict, no plan"], REPO).comments[1].opening)
    assert planned is not None and not planned.plan


def test_the_facts_parent_must_match_its_read() -> None:
    facts = item_facts.issue_facts(NODES["parent closed"], REPO)
    with pytest.raises(ShipmillError, match="parent"):
        item_text.person_facts(facts, BOT, None)
    alone = item_facts.issue_facts(NODES["assigned, not handed off"], REPO)
    with pytest.raises(ShipmillError, match="parent"):
        item_text.person_facts(alone, BOT, item_text.Parent("OPEN", None, None))


def test_model_refuses_what_is_no_person_or_decision_fact() -> None:
    ref = reference.ItemRef("o/r", 7)
    with pytest.raises(ShipmillError, match="assignees"):
        item.ItemFacts(ref, kind.Kind.ISSUE, assignees=("not a login",))
    with pytest.raises(ShipmillError, match="milestone"):
        item.ItemFacts(ref, kind.Kind.ISSUE, milestone="")
    with pytest.raises(ShipmillError):
        codec.Marker.of("relay", "o/r", by="amy", option=1, refused="the answer's words")
