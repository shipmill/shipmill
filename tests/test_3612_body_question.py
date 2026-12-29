"""#3612, S-150-4: `shipmill decision ask --new` files an issue whose body is the needs-decision
question. That body, the App's (or a trusted author's carrying the agent marker, as a question comment
is read), is the item's first question turn, ahead of its comments, for every reader of the open
question: the triage read's gate (`items show`), `decision answer`, and the label guard of
`shipmill gh`. A reading of a reply to it names it `question=body`"""

import datetime as dt
from pathlib import Path
from typing import Any

import pytest

from shipmill.domain.author import Association, Author
from shipmill.domain.errors import ShipmillError
from shipmill.domain.items import item_rules
from shipmill.domain.items.closed_rules import closed_decision
from shipmill.domain.items.kind import Kind
from shipmill.domain.items.label import NEEDS_DECISION, LabelName, Labels
from shipmill.domain.items.text_write import Act, LabelMove, TextWrite
from shipmill.domain.items.thread import Post, Thread
from shipmill.domain.items.upstream_reports import ReportState
from shipmill.domain.items.upstream_reports import decision as upstream_decision
from shipmill.domain.marks import question_family
from shipmill.domain.marks.agent_marker import PAIR, marked
from shipmill.domain.marks.codec import CommentRef
from shipmill.domain.reference import ItemRef
from shipmill.forge import item_facts
from shipmill.ops import label_move

from . import questions, threads
from .test_decision_answer import OPTIONS
from .test_s171_one_answer import BOT, MAINTAINERS, REPO, T0, said
from .write_world import World, comment

QUESTION = questions.question("Which flag?", OPTIONS, to="amy", zone="security")
UNMARKED = QUESTION.removesuffix(f"\n\n{PAIR}")  # a person's text holds no marker (D-62)
OPENED = "2026-12-18T08:00:00Z"


def issue(body: str, *comments: dict[str, Any], by: str = BOT) -> dict[str, Any]:
    """Issue 7, labelled needs-decision, its body by ``by``: the App's, or amy's (an OWNER), or an
    outsider's"""
    bot = by.endswith("[bot]")
    node = {
        "number": 7,
        "title": "Which flag?",
        "body": body,
        "createdAt": OPENED,
        "updatedAt": "2026-12-18T10:00:00Z",
        "author": {"__typename": "Bot" if bot else "User", "login": by.removesuffix("[bot]")},
        "authorAssociation": "OWNER" if by == "amy" else "NONE",
        "labels": {"pageInfo": {"hasNextPage": False}, "nodes": [{"name": NEEDS_DECISION}]},
        "assignees": {"nodes": []},
        "comments": {"nodes": list(comments)},
        "timelineItems": {"pageInfo": {"hasNextPage": False}, "nodes": []},
    }
    return threads.with_readings(node, BOT, repo="o/r")


def reply(number: int, option: int = 1, question: int | None = None) -> dict[str, Any]:
    """amy's typed answer, read as a direct answer to the body's question (`question=body`) or to
    comment ``question``"""
    return said(number, str(option), "amy", question=CommentRef(question), option=option)


def gate(node: dict[str, Any]) -> tuple[str, str] | None:
    return item_rules.gate_rule(item_facts.issue_facts(node, REPO, BOT), BOT, False, None, MAINTAINERS)


# proves: S-150-4
def test_3612_a_reply_to_the_apps_body_question_reads_decided() -> None:
    assert gate(issue(QUESTION, reply(2))) == ("DECIDED", "answered by @amy")


def test_3612_the_apps_body_question_alone_waits_on_a_reply() -> None:
    assert gate(issue(QUESTION)) == ("NEEDS_DECISION", "waits on a reply")


def test_3612_a_reply_no_reading_covers_after_the_body_question_is_read_first() -> None:
    """S-160-21: the maintainer's reply to the body's question is owed a reading before the item waits
    on anyone"""
    node = issue(QUESTION, said(2, "1", "amy"))
    assert item_rules.answer_unread(("NEEDS_DECISION", ""), item_facts.issue_facts(node, REPO, BOT), BOT)


@pytest.mark.parametrize(
    ("body", "by"),
    [(QUESTION, "mallory"), (QUESTION, "amy"), (UNMARKED, "amy")],
    ids=["an-outsiders-body", "a-persons-body-the-app-didnt-write", "a-persons-body-without-the-marker"],
)
def test_3612_a_body_shipmill_didnt_write_is_no_question(body: str, by: str) -> None:
    """D-62: where the App is set, a body by anyone else is a person's, its pairs none"""
    assert gate(issue(body, reply(2), by=by)) == ("NEEDS_DECISION", "labelled, no question")


def test_3612_a_newer_comment_question_is_the_open_one() -> None:
    asked = said(3, questions.question("And the default?", OPTIONS, to="amy", zone="security"))
    assert gate(issue(QUESTION, reply(2), asked)) == ("NEEDS_DECISION", "waits on a reply")
    assert gate(issue(QUESTION, reply(2), asked, reply(4))) == ("NEEDS_DECISION", "waits on a reply")
    assert gate(issue(QUESTION, reply(2), asked, reply(4, question=3))) == ("DECIDED", "answered by @amy")


# -- decision answer ---------------------------------------------------------------------------------


def test_3612_decision_answer_takes_an_option_of_the_body_question(tmp_path: Path) -> None:
    world = World.at(tmp_path, labels=(NEEDS_DECISION,), body=QUESTION)
    done = world.run("decision", "answer", "7", "1", "--by", "amy")
    assert (done.code, done.err) == (0, "")
    relay = question_family.relay(world.bodies[-1], "romamo/demo")
    assert relay is not None
    assert (relay.by, relay.option, relay.question, relay.refused) == ("amy", 1, None, None)
    assert world.labels == []


def test_3612_decision_answer_names_a_newer_comment_question(tmp_path: Path) -> None:
    asked = comment(101, "shipmill-demo[bot]", questions.question("And the default?", OPTIONS, to="amy"))
    world = World.at(tmp_path, labels=(NEEDS_DECISION,), body=QUESTION, comments=(asked,))
    assert world.run("decision", "answer", "7", "2", "--by", "amy").code == 0
    relay = question_family.relay(world.bodies[-1], "romamo/demo")
    assert relay is not None and (relay.option, relay.question) == (2, 101)


# -- the label guard ---------------------------------------------------------------------------------

APP = Author(BOT, Association.NONE, True)
AMY = Author("amy", Association.OWNER)
RELAY = marked(question_family.relay_pair("o/r", by="amy", option=1))


class Hub:
    def __init__(self, thread: Thread) -> None:
        self.found = thread

    @property
    def app(self) -> bool:
        return True

    def login(self) -> str:
        return BOT

    def thread(self, ref: ItemRef) -> Thread:
        return self.found

    def head(self, ref: ItemRef) -> str:
        raise AssertionError("an issue has no head")


def removed(opened: Post, *posts: Post) -> None:
    """`shipmill gh issue edit 7 --remove-label needs-decision` as the App: refused, or let through"""
    ref = ItemRef("o/r", 7)
    thread = Thread(ref, Kind.ISSUE, True, "Which flag?", Labels.of([NEEDS_DECISION]), opened, posts, BOT)
    moved = LabelMove(removes=(LabelName(NEEDS_DECISION),))
    write = TextWrite(
        what="issue edit", act=Act.EDIT, kind=Kind.ISSUE, repo="o/r", targets=("7",), on=(ref,), labels=moved
    )
    label_move.held(Hub(thread), write)


def at(minute: int) -> dt.datetime:
    return T0 + dt.timedelta(minutes=minute)


def test_3612_the_label_comes_off_once_the_body_question_is_answered() -> None:
    removed(Post(APP, T0, QUESTION), Post(APP, at(2), RELAY, 2))
    typed = Post(AMY, at(2), "1", 12)
    reading = threads.reading(12, at(2).strftime("%Y-%m-%dT%H:%M:%SZ"), repo="o/r", question=CommentRef(None), option=1)
    removed(Post(APP, T0, QUESTION), typed, Post(APP, at(3), reading, 13))


def test_3612_the_label_stays_while_the_body_question_waits() -> None:
    with pytest.raises(ShipmillError, match="nothing answers it"):
        removed(Post(APP, T0, QUESTION))


def test_3612_an_outsiders_body_still_reads_as_hand_parked() -> None:
    outsider = Author("mallory", Association.NONE)
    with pytest.raises(ShipmillError, match="labelled it by hand"):
        removed(Post(outsider, T0, QUESTION), Post(APP, at(2), RELAY, 2))


# -- the other readers of an item's open question -----------------------------------------------------


def test_3612_a_closed_issue_and_an_upstream_report_read_the_body_question() -> None:
    """The closed issues' read and `state upstream` read a body question as gate_rule does"""
    assert closed_decision(issue(QUESTION), BOT, False) == ("NEEDS_DECISION", "waits on a reply")
    assert closed_decision(issue(QUESTION, reply(2)), BOT, False) == ("DECIDED", "answered by @amy")
    assert upstream_decision(issue(QUESTION), BOT, MAINTAINERS) == (ReportState.ASKED, "waits on a reply")
    assert upstream_decision(issue(QUESTION, reply(2)), BOT, MAINTAINERS) == (ReportState.ANSWERED, "answered by @amy")
    outsider = issue(QUESTION, reply(2), by="mallory")
    assert upstream_decision(outsider, BOT, MAINTAINERS) == (ReportState.ASKED, "labelled, no question")


def flowed(tmp_path: Path) -> dict[str, Any]:
    """The issue `decision ask --new` filed, once `decision answer` relayed amy's option 1 and took the
    label off, as the triage read's query gives it"""
    world = World.at(tmp_path, labels=(NEEDS_DECISION,), body=QUESTION)
    assert world.run("decision", "answer", "7", "1", "--by", "amy").code == 0
    assert world.labels == []
    node = world.node()
    extra = {"pageInfo": {"hasNextPage": False}, "nodes": []}
    return {**node, "updatedAt": node["createdAt"], "assignees": {"nodes": []}, "timelineItems": extra}


def test_3612_the_relay_decision_answer_left_on_a_body_question_is_taken_up(tmp_path: Path) -> None:
    """Spec 160 section 2, #1302: with the label off, the relay of the answer to the body's question
    still waits to be taken up, as one under a comment question does, by its facts and by its text"""
    node = flowed(tmp_path)
    bot = "shipmill-demo[bot]"
    facts = item_facts.issue_facts(node, ("romamo", "demo"), bot)
    owed = (0, "amy", None)  # the relay, the item's first comment
    assert item_rules.decisions_facts(facts, bot, frozenset({"amy"})).relay == owed
    assert item_rules.decisions_text(node, bot, frozenset({"amy"})).relay == owed
