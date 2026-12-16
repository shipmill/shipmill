"""#2921, spec 158: an issue's holds (its Depends on lines, the hold sentences trusted comments
carry, the forge's relations with each one's state and close time, and the agent's newest word,
which HOLD_UNLINKED reads) are facts, `model.ItemFacts`, that the triage rule reads with no text,
and give the readings the node's text gives, before and after a round trip through the item
cache's row"""

import datetime as dt
import json
from pathlib import Path
from typing import Any

import pytest

from shipmill import item_cache, model
from shipmill.errors import ReleaseError
from shipmill.state import triage

from . import questions, threads, verdicts
from .test_s158_triage_facts import BOT, REPO, T0, issue, round_trip, said
from .test_s160_body_readers import read_as
from .test_triage_state import forward

TRIAGED = verdicts.verdict("implement", ". A bug in the parser")
STATUS = threads.status("Waits on #9 now.")  # progress prose, which holds nothing
QUESTION = questions.question("wait on #9?", ("Yes", "No"), to="amy")
AGENT = "<!-- shipmill:agent -->"


def related(number: int, state: str = "OPEN", closed: str | None = None, repo: str = "o/r") -> dict[str, Any]:
    """A blockedBy or subIssues node as the triage read's query returns it"""
    return {
        "number": number,
        "state": state,
        "stateReason": "COMPLETED" if state == "CLOSED" else None,
        "closedAt": closed,
        "repository": {"nameWithOwner": repo},
    }


def wait(ref: str) -> str:
    """The hold `shipmill wait` posts on an item of o/r: its waits-on pair naming ref (S-160-23)"""
    return threads.waits_on(ref, "it lands first", repo="o/r")


def person(body: str, id: int, minute: int = 1) -> dict[str, Any]:
    """The owner's prose, with the databaseId and time a reading binds to"""
    return {**said(body, minute=minute), "databaseId": id}


def reading(of: int, minute: int, *holds: str) -> dict[str, Any]:
    """The App's readings comment, reading the comment of databaseId of, posted at minute, as
    holding the item on holds"""
    at = (T0 + dt.timedelta(minutes=minute)).strftime("%Y-%m-%dT%H:%M:%SZ")
    return {**said(threads.reading(of, at, holds=holds, repo="o/r"), BOT, "NONE", minute + 1), "databaseId": of + 1}


def held(
    *comments: dict[str, Any],
    body: str = "",
    blocked: tuple[dict[str, Any], ...] = (),
    children: tuple[dict[str, Any], ...] = (),
    triaged: bool = True,
    depends: tuple[str, ...] = (),
) -> dict[str, Any]:
    """An open issue, triaged by its owner first unless ``triaged`` is false, with its comments
    after that, oldest first, its forge relations, and its body read as depends (spec 160: a
    `Depends on` line alone holds nothing)"""
    first = (said(TRIAGED, minute=0),) if triaged else ()
    node = issue(*first, *comments, body=body)
    node.update(blockedBy=forward(list(blocked)), subIssues=forward(list(children)))
    return read_as(node, depends=tuple(model.ItemRef.parse(d, home="o/r") for d in depends)) if depends else node


CLOSED_EARLY = "2026-12-15T08:30:00Z"  # before every comment: before the triage verdict
CLOSED_LATE = "2026-12-15T09:30:00Z"  # after it

# Every path of the holds, each as the node's text reads it
NODES: dict[str, dict[str, Any]] = {
    "no holds": held(),
    "untriaged with a Depends on line": held(body="Depends on #5", triaged=False, depends=("#5",)),
    "a Depends on line": held(body="Fixes a thing\n\nDepends on #5, x/lib#6 (the parser)", depends=("#5", "x/lib#6")),
    "a Depends on line, unread": held(body="Fixes a thing\n\nDepends on #5, x/lib#6 (the parser)"),
    "a Depends on line on closed items": held(body="Depends on #4", depends=("#4",)),
    "a Depends on URL": held(body="Depends on https://github.com/x/lib/issues/6", depends=("x/lib#6",)),
    "a malformed Depends on line": held(body="Depends on #5 soon\n\nDepends on #4"),
    "an unfilled placeholder": held(body="Depends on #{B1} and #4"),
    "a Depends on line in a fence": held(body="```\nDepends on #5\n```"),
    "a Depends on line naming the issue itself": held(body="Depends on #7"),
    "a waits-on pair by the owner": held(said(wait("o/r#5"), minute=1)),
    "a waits-on pair by a member, closed later": held(said(wait("o/r#4"), "bob", "MEMBER", 1)),
    "a waits-on pair by an outsider": held(said(wait("o/r#5"), "eve", "NONE", 1)),
    "a hold sentence by the owner, unread": held(person("On hold until #5 lands.", 31)),
    "a hold sentence by the owner, read as a hold": held(person("On hold until #5 lands.", 31), reading(31, 1, "#5")),
    "the agent's hold sentence, prose": held(said(f"On hold until #9.\n\n{AGENT}", BOT, "NONE", 1)),
    "the bot's hold, unlinked": held(said(wait("o/r#9"), BOT, "NONE", 1)),
    "the agent's hold, linked by a Depends on line": held(
        said(wait("o/r#9"), minute=1), body="Depends on #9", depends=("#9",)
    ),
    "the agent's hold, a Depends on line unread": held(said(wait("o/r#9"), minute=1), body="Depends on #9"),
    "the agent's hold, linked by the forge": held(said(wait("o/r#9"), minute=1), blocked=(related(9),)),
    "the agent's hold on a pull request": held(said(wait("o/r#8"), minute=1)),
    "the agent's turn on a pull request": held(said(threads.waits_on("o/r#8", turn=True, repo="o/r"), minute=1)),
    "the agent's older hold, a later word naming none": held(
        said(wait("o/r#9"), minute=1), said(f"Back to work.\n\n{AGENT}", minute=2)
    ),
    "an outsider's agent marker": held(said(wait("o/r#9"), "eve", "NONE", 1)),
    "the bot's status comment": held(said(STATUS, BOT, "NONE", 1)),
    "the bot's question": held(said(QUESTION, BOT, "NONE", 1)),
    "a relay holding by its answer": held(
        said(f"Decision by `@amy`\n\nown: on hold until #9\nBasis: item\n\n{AGENT}", BOT, "NONE", 1)
    ),
    "a relay whose header names a hold": held(
        said(f"Decision by `@amy`, waits on #9\n\nown: go\nBasis: item\n\n{AGENT}", BOT, "NONE", 1)
    ),
    "a hold naming the issue itself": held(said(wait("o/r#7"), minute=1)),
    "blocked by an open issue": held(blocked=(related(5),)),
    "blocked by an issue closed before the verdict": held(blocked=(related(4, "CLOSED", CLOSED_EARLY),)),
    "blocked by an issue closed after it": held(blocked=(related(4, "CLOSED", CLOSED_LATE),)),
    "blocked by an issue closed as not planned": held(
        blocked=({**related(4, "CLOSED", CLOSED_LATE), "stateReason": "NOT_PLANNED"},)
    ),
    "a sub-issue open, one closed": held(children=(related(5), related(4, "CLOSED", CLOSED_EARLY))),
    "a sub-issue also blocking": held(blocked=(related(5),), children=(related(5),)),
    "another repo's relation": held(blocked=(related(3, repo="X/Lib"),)),
    "named three ways": held(
        said(wait("o/r#5"), minute=1), body="Depends on #5", blocked=(related(5, repo="O/R"),), depends=("#5",)
    ),
}
# The holds' states and close times, as the read gives those no relation of the issue carries
STATES = {
    ("o", "r", 4): "CLOSED",
    ("o", "r", 5): "OPEN",
    ("x", "lib", 6): "OPEN",
    ("o", "r", 7): "OPEN",
    ("o", "r", 8): "OPEN",
    ("o", "r", 9): "OPEN",
}
CLOSES = {("o", "r", 4): CLOSED_LATE}
ISSUES = frozenset({("o", "r", 4), ("o", "r", 5), ("o", "r", 9)})  # #8 is a pull request
BOTS = (None, BOT)


def facts_holds(facts: model.ItemFacts, node: dict[str, Any], bot: str | None) -> triage.Holds:
    return triage.holds_facts(facts, bot, triage.relation_states(node))


def classify(node: dict[str, Any], bot: str | None, held_by: triage.Holds | None = None) -> tuple[str, str]:
    native = triage.native_holds(node)
    states = {**STATES, **{r: s for r, (_, s, _) in native.items()}}
    closes = {**CLOSES, **{r: c for r, (_, _, c) in native.items() if c is not None}}
    issues = ISSUES | frozenset(native)
    return triage.classify_open(
        node, "Triage:", "postponed", states, None, REPO, bot, closes, issues=issues, held_by=held_by
    )


@pytest.mark.parametrize("name", sorted(NODES))
def test_the_holds_read_from_the_facts_as_from_the_text(tmp_path: Path, name: str) -> None:
    node = NODES[name]
    for n, bot in enumerate(BOTS):  # D-62: the facts are read for the --bot-login, as the read is
        facts = triage.issue_facts(node, REPO, bot_login=bot)
        kept = round_trip(tmp_path / f"shipmill{n}", facts)
        assert kept == facts
        text = triage.holds_text(node, REPO, bot)
        assert facts_holds(facts, node, bot) == text, bot
        assert facts_holds(kept, node, bot) == text, bot


@pytest.mark.parametrize("name", sorted(NODES))
def test_the_triage_rule_reads_the_facts_holds_as_the_texts(tmp_path: Path, name: str) -> None:
    node = NODES[name]
    for n, bot in enumerate(BOTS):
        kept = round_trip(tmp_path / f"shipmill{n}", triage.issue_facts(node, REPO, bot_login=bot))
        assert classify(node, bot, facts_holds(kept, node, bot)) == classify(node, bot), bot


def test_the_fixtures_reach_every_state_the_holds_decide() -> None:
    found = {classify(node, bot)[0] for node in NODES.values() for bot in BOTS}
    assert found >= {"BLOCKED", "UNBLOCKED", "HOLD_UNLINKED", "NEEDS_PR", "NEW"}
    assert not found & {"MALFORMED_DEPENDS", "UNFILLED"}  # spec 160 (#2960): a line is prose, no state reads it


def test_the_facts_carry_the_holds_as_references_and_markers() -> None:
    facts = triage.issue_facts(NODES["a Depends on line"], REPO, bot_login=BOT)
    assert facts.depends == model.DependsLines((model.ItemRef("o/r", 5), model.ItemRef("x/lib", 6)))
    for prose in ("a malformed Depends on line", "an unfilled placeholder", "a Depends on line, unread"):
        assert triage.issue_facts(NODES[prose], REPO, bot_login=BOT).depends == model.DependsLines(), prose
    both = triage.issue_facts(NODES["a sub-issue also blocking"], REPO)
    assert both.blocked_by == both.children == (model.ItemRef("o/r", 5),)
    unlinked = triage.issue_facts(NODES["the bot's hold, unlinked"], REPO)
    assert unlinked.comments[1].holds == (model.ItemRef("o/r", 9),)


def test_the_facts_hold_no_text_of_a_depends_on_line() -> None:
    node = held(said(wait("o/r#5"), minute=1), body="Depends on #5 once the parser ships")
    row = item_cache.encode(triage.issue_facts(node, REPO), T0).row
    stored = json.dumps(row)
    for text in ("parser", "lands", "Depends on", "On hold"):
        assert text not in stored


def test_s160_23_a_malformed_or_unfilled_line_reads_as_prose() -> None:
    for name in ("a malformed Depends on line", "an unfilled placeholder"):
        node = NODES[name]
        seen = facts_holds(triage.issue_facts(node, REPO, bot_login=BOT), node, BOT)
        assert classify(node, BOT, seen) == classify(node, BOT) == ("NEEDS_PR", ""), name


def test_a_relation_without_its_state_is_refused() -> None:
    node = NODES["blocked by an open issue"]
    with pytest.raises(ReleaseError, match="no state was read"):
        triage.holds_facts(triage.issue_facts(node, REPO), BOT, {})


def test_model_depends_lines_refuses_what_is_no_marker() -> None:
    for bad in (
        {"malformed": (0,)},
        {"malformed": (3, 1)},
        {"malformed": (True,)},
        {"unfilled": ("B 1",)},
        {"unfilled": ("B1", "B1")},
        {"refs": (model.ItemRef("o/r", 5), model.ItemRef("O/R", 5))},
    ):
        with pytest.raises(ReleaseError):
            model.DependsLines(**bad)
    with pytest.raises(ReleaseError, match="not in waits_on"):
        model.ItemFacts(model.ItemRef("o/r", 1), model.Kind.ISSUE, blocked_by=(model.ItemRef("o/r", 2),))
    with pytest.raises(ReleaseError, match="not in waits_on"):
        model.ItemFacts(
            model.ItemRef("o/r", 1), model.Kind.ISSUE, depends=model.DependsLines((model.ItemRef("o/r", 2),))
        )
    own = model.DependsLines((model.ItemRef("o/r", 1),))
    assert model.ItemFacts(model.ItemRef("o/r", 1), model.Kind.ISSUE, depends=own).depends == own


def test_an_outsiders_hold_is_in_the_facts_but_holds_nothing() -> None:
    node = NODES["a waits-on pair by an outsider"]
    facts = triage.issue_facts(node, REPO)
    assert facts.comments[1].holds == (model.ItemRef("o/r", 5),)
    assert facts_holds(facts, node, BOT).named == {}


def test_one_hold_spelled_two_ways_is_one_hold() -> None:
    """GitHub's owner and repo names ignore case: o/r#4 and O/R#4 are one issue (#2921), so a
    reading names it once, the registry refusing it twice, and a pair spelling it in another case
    holds on it"""
    with pytest.raises(ReleaseError, match="names a value twice"):
        threads.reading(31, "2026-12-15T09:01:00Z", holds=("o/r#4", "O/R#4"), repo="o/r")
    node = held(said(wait("O/R#4"), minute=1))
    facts = triage.issue_facts(node, REPO)
    assert facts.comments[1].holds == (model.ItemRef("o/r", 4),)
    assert classify(node, BOT, facts_holds(facts, node, BOT))[0] == "UNBLOCKED"
