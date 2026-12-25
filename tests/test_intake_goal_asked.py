"""#3170: an accepted opportunity whose goal question is open waits on the maintainer: the watch lists it
as no action until the question is answered and the answer names no goal still open"""

import datetime as dt
import re
from pathlib import Path
from typing import Any

import pytest

from shipmill.domain.items import intake_rows
from shipmill.domain.items.plan_rows import Goal
from shipmill.model import CommentRef
from shipmill.state import intake as intake_module

from . import items, questions, watch_out
from .test_intake_plans import BOT, comment, issue, owner
from .test_intake_state_accept_option import relay
from .test_status_plan_waits import intake_lines
from .test_watch_goal_states import REPO, opportunity

APP = "shipmill-app"
ACCEPTED = dt.datetime(2026, 11, 28, tzinfo=dt.UTC)
QUESTION_ID = 7_000_000
ASKED = "asked which goal it serves"
UNASKED = ("NEEDS_GOAL", "names no goal: answer `accept G-<n>` or `accept new goal`")
QUESTION = questions.question(
    "Which goal does this opportunity serve?",
    ("`accept G-1`: it makes the first goal's outcome", "`accept new goal`: shipmill proposes one", "Leave it"),
    to="maintainer",
    zone="scope",
)


def on(day: int, said: dict[str, Any]) -> dict[str, Any]:
    """A comment of that day of November 2026; the accept is the 28th's"""
    return {**said, "createdAt": f"2026-11-{day}T12:00:00Z"}


def asked(day: int = 29, author: str = APP, bot: bool = True) -> dict[str, Any]:
    return {**on(day, comment(QUESTION, author=author, bot=bot)), "databaseId": QUESTION_ID}


def read_reply(text: str = "3", **keys: object) -> dict[str, Any]:
    """The maintainer's typed reply, read by a session with those keys"""
    return on(30, owner(text, 12, read=keys))


def reading(*comments: dict[str, Any], label: bool = False) -> tuple[str, str]:
    """How an opportunity accepted with no goal reads, with those comments and the label or not"""
    names = ("opportunity", "planned", *(("needs-decision",) if label else ()))
    node = issue(70, *comments, body=items.body("## Problem\n\nSlow.\n"), labels=names, author=APP, bot=True)
    (found,) = intake_rows.opportunity_goals(
        [intake_rows.Item(70, "opportunity", "t", 0, state="ACCEPTED")],
        intake_rows.Intake("propose", [], [], {}, opportunity_issues=[node]),
        [Goal("G-1", "An outcome", "goal")],
        {70: intake_rows.Accepted(ACCEPTED, None)},
        BOT,
        frozenset({"maintainer"}),
    )
    return found.state, found.note


WAITS = {
    "a question": ([asked()], False),
    "a question and the label": ([asked()], True),
    "the label alone": ([], True),
    "a reply no session has read": ([asked(), on(30, owner("Leave it", 12, read=False))], False),
    "an outsider's reply": ([asked(), on(30, comment("accept G-1"))], False),
    "a question asked again": ([asked(), read_reply(question=CommentRef(QUESTION_ID), option=3), asked(30)], False),
}


@pytest.mark.parametrize(("comments", "label"), WAITS.values(), ids=WAITS)
def test_3170_an_open_goal_question_waits_on_the_maintainer(comments: list[dict[str, Any]], label: bool) -> None:
    state, note = reading(*comments, label=label)
    assert state == "NEEDS_GOAL"
    assert note.startswith(ASKED)


ASKS = {
    "nobody asked": [],
    "a reply that names no goal": [asked(), read_reply(question=CommentRef(QUESTION_ID), option=3)],
    "an accept of a goal not listed": [asked(), read_reply("accept G-9", answer="accept", goal="G-9")],
    "a relay that names no goal": [asked(), on(30, relay(option=3))],
    "a question withdrawn": [asked(), on(30, comment(questions.withdrawn(), author=APP, bot=True))],
    "a question older than the accept": [asked(27)],
    "an outsider's question": [asked(author="someone", bot=False)],
}


@pytest.mark.parametrize("comments", ASKS.values(), ids=ASKS)
def test_3170_with_no_open_question_its_session_asks(comments: list[dict[str, Any]]) -> None:
    state, note = reading(*comments)
    assert state == "NEEDS_GOAL"
    assert not note.startswith(ASKED)


def test_3170_nobody_asked_reads_as_before() -> None:
    assert reading() == UNASKED


def test_3170_an_answer_beside_the_label_left_on_is_an_answer() -> None:
    assert not reading(asked(), on(30, relay(option=3)), label=True)[1].startswith(ASKED)


def test_3170_an_answer_naming_the_goal_still_places_it() -> None:
    assert reading(asked(), on(30, relay(option=1))) == ("ACCEPTED_INTO", "G-1")


def test_3170_the_skill_asks_with_every_flag_decision_ask_needs() -> None:
    """`shipmill decision ask` refuses an empty --question (BAD_ARGUMENTS), so the skill's line names it"""
    skill = (Path(__file__).resolve().parents[1] / "skills" / "product-intake" / "SKILL.md").read_text("utf-8")
    (row,) = [line for line in skill.splitlines() if line.startswith("| NEEDS_GOAL |")]
    (command,) = re.findall(r"`(shipmill decision ask [^`]*)`", row)
    assert all(flag in command.split() for flag in ("--to", "--zone", "--question"))


def test_3170_the_watch_lists_an_asked_opportunity_as_no_action() -> None:
    waiting = opportunity(intake_module, 40, *reading(asked()))
    due = opportunity(intake_module, 41, *reading())
    assert watch_out.plans_rows(intake_lines(waiting), REPO, BOT).rows == []
    (row,) = watch_out.plans_rows(intake_lines(waiting, due), REPO, BOT).rows
    assert row.detail == "NEEDS_GOAL #41"
