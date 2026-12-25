"""#2620: an accept given as the numbered option of the question it answers (D-85), as
`shipmill decision answer <n> 1` relays it, names the goal as the bare `accept G-<n>` does"""

import datetime as dt
from types import ModuleType
from typing import Any

from shipmill import question_family
from shipmill.agent_marker import marked
from shipmill.domain.items import intake_rows
from shipmill.model import CommentRef
from shipmill.ops.decision_answer import Basis

from . import items, questions
from .test_intake_plans import BOT, comment, issue, ist, owner

__all__ = ["ist"]  # the module fixture

AFTER = dt.datetime(2026, 11, 28, tzinfo=dt.UTC)  # accepted after spec 106's build
APP = "shipmill-app"
QUESTION = questions.question(
    "G-9 left the direction; which goal does this serve now?",
    (
        "`accept G-15`: G-15 takes in G-9",
        "`accept new goal`: shipmill opens a goal proposal for it",
        "Decline it, `goal removed`: drops this outcome",
    ),
    to="maintainer",
    zone="scope",
)


def relay(hour: int = 12, **keys: Any) -> dict[str, Any]:
    """The App's relay of the maintainer's answer, its marker's keys given, with a Note line under
    it, as on #1882 (spec 160 section 2)"""
    pair = question_family.relay_pair("o/r", by="maintainer", **keys)
    body = marked(f"{pair}\n\nRelayed by Claude Code.\nNote: accept G-1, taken on the recommendation")
    return comment(body, hour, author=APP, bot=True)


def relayed(option: int) -> dict[str, Any]:
    """The App's relay of the option, with a Basis and a Note line, as `decision answer` writes it"""
    note = "accept G-1, taken on the recommendation"
    body = questions.relay(option, by="maintainer", basis=Basis.STANDING, note=note, asked_body=QUESTION)
    return comment(body, 12, author=APP, bot=True)


def opp(number: int, *comments: dict[str, Any]) -> dict[str, Any]:
    """An accepted opportunity whose body serves G-1, a measure no accept names, as #1882's did"""
    body = items.body("Serves: G-1\n\n## Problem\n\nSlow.\n", serves=["G-1"])
    return issue(number, *comments, body=body, labels=("opportunity", "planned"), author=APP, bot=True)  # the App's


QUESTION_ID = 7_000_000  # the question comment's databaseId, plus the opportunity's number


def asked(number: int, *answers: dict[str, Any]) -> dict[str, Any]:
    question = {**comment(QUESTION, 11, author=APP, bot=True), "databaseId": QUESTION_ID + number}
    return opp(number, question, *answers)


def took(number: int, option: int, typed: str = "1.") -> dict[str, Any]:
    """The maintainer's typed reply to opportunity number's question, read by a session as taking
    option (spec 160 section 3: `read question= option=`)"""
    return owner(typed, 12, read={"question": CommentRef(QUESTION_ID + number), "option": option})


def classify(ist: ModuleType, issues: list[dict[str, Any]]) -> dict[int, tuple[str, str]]:
    goals = [
        ist.Goal("G-1", "Held: x. Threshold: t. Source: s", "measure"),
        ist.Goal("G-15", "Held: y. Threshold: t. Source: each run's spend", "measure"),
    ]
    items = [intake_rows.Item(int(i["number"]), "opportunity", "t", 0, state="ACCEPTED") for i in issues]
    intake = ist.Intake("propose", [], [], {}, opportunity_issues=issues)
    reads = {int(i["number"]): ist.Accepted(AFTER, None) for i in issues}
    found = ist.opportunity_goals(items, intake, goals, reads, "Triage:", BOT, frozenset({"maintainer"}))
    return {i.number: (i.state, i.note) for i in found}


NO_ACCEPT = ("NEEDS_GOAL", "G-1 is a measure no accept names: answer `accept G-<n>` or `accept new goal`")


def test_2620_a_relayed_numbered_option_names_its_goal(ist: ModuleType) -> None:
    """#1882's shape: the relay's answer line is the option as listed, ``1. `accept G-15` ``"""
    found = classify(ist, [asked(70, relayed(1))])
    assert found[70] == ("ACCEPTED_INTO", "G-15")


def test_2620_the_option_as_listed_reads_in_each_form(ist: ModuleType) -> None:
    answers = (
        "1) accept G-15",
        "1: **accept G-15**",
        "Option 1: `accept G-15` (recommended)",
        "1. `accept G-15` (recommended)",
        "`accept G-15`",
    )
    issues = [asked(71 + i, took(71 + i, 1, a)) for i, a in enumerate(answers)]  # a person's reply, read
    found = classify(ist, issues)
    assert {found[71 + i] for i in range(len(answers))} == {("ACCEPTED_INTO", "G-15")}


def test_2620_a_bare_number_takes_the_option_its_question_lists(ist: ModuleType) -> None:
    found = classify(ist, [asked(80, relay(option=1)), asked(81, took(81, 1)), asked(82, relay(option=2))])
    assert found[80] == found[81] == ("ACCEPTED_INTO", "G-15")
    assert found[82] == ("GOAL_PROPOSAL_DUE", "open its goal proposal")


def test_2620_a_new_goal_option_reads_as_its_accept(ist: ModuleType) -> None:
    found = classify(ist, [asked(83, relayed(2))])
    assert found[83] == ("GOAL_PROPOSAL_DUE", "open its goal proposal")


def test_2620_a_number_and_text_naming_different_options_take_none(ist: ModuleType) -> None:
    """D-85: a typed option no reading covers (spec 160 section 3), a number the question doesn't
    list, or a bare number with no question, read as no accept"""
    issues = [
        asked(90, owner("1. `accept G-15`", 12, read=False)),
        asked(91, took(91, 3)),
        asked(92, relay(option=3)),
        asked(93, relay(option=4)),
        opp(94, relay(option=1)),
    ]
    found = classify(ist, issues)
    assert {found[n] for n in (90, 91, 92, 93, 94)} == {NO_ACCEPT}


def test_2620_a_plain_accept_reads_as_before(ist: ModuleType) -> None:
    """The bare `accept G-<n>` and `accept new goal` replies, direct and relayed, with or
    without a question before them"""
    issues = [
        opp(100, owner("accept G-15", 12)),
        opp(101, owner("Accept g-15.", 12)),
        opp(102, relay(answer="accept", goal="G-15")),
        asked(103, owner("accept G-15", 12)),
        opp(104, owner("accept new goal", 12)),
        asked(105, relay(answer="accept", new_goal=True)),
    ]
    found = classify(ist, issues)
    assert {found[n] for n in (100, 101, 102, 103)} == {("ACCEPTED_INTO", "G-15")}
    assert found[104] == found[105] == ("GOAL_PROPOSAL_DUE", "open its goal proposal")


def test_2620_the_newest_question_before_the_answer_resolves_its_number(ist: ModuleType) -> None:
    """A bare number reads against the newest question before it, not one asked after it"""
    later = QUESTION.replace("1. `accept G-15` (recommended)", "1. `accept new goal` (recommended)").replace(
        "2. `accept new goal`", "2. `accept G-15`"
    )
    found = classify(ist, [opp(110, relay(10, option=1), comment(later, 13, author=APP, bot=True))])
    assert found[110] == NO_ACCEPT
    found = classify(ist, [asked(111, comment(later, 12, author=APP, bot=True), relay(13, option=1))])
    assert found[111] == ("GOAL_PROPOSAL_DUE", "open its goal proposal")
