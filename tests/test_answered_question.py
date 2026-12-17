"""#2737, D-182: every reader of an item's open question reads it alike. A withdrawn question is
skipped, and a question that asks again what an answered one asked (the same zone, no ask the
answered one didn't name) is read by that answer while it covers the head, so a gate session's
repeat on #2734 no longer puts a pull request back to NEEDS_DECISION"""

import json
from pathlib import Path
from typing import Any

import pytest

from shipmill import answer, item_status, question_family
from shipmill.agent_marker import marked
from shipmill.agents import Login
from shipmill.answer import Comment, Item, Kind, Request
from shipmill.asking import Row, repeat_of
from shipmill.errors import ReleaseError
from shipmill.model import Kind as ItemKind
from shipmill.model import Labels

from . import questions
from .test_answer import read_reply
from .test_app_gh import host
from .test_pr_gate import (
    DIRECTION,
    HEAD_SHA,
    MAIN_READY,
    PROTECTED_ASK,
    REVIEW,
    at,
    checkout,
    gate,
    headed,
    protected,
    thread,
)
from .test_pr_gate import comment as pr_comment
from .test_status_item import spec_thread, wrote

__all__ = ["host"]  # the fixture, shared with test_app_gh

BOT_LOGIN = "shipmill-demo"
ASK = "scope: docs/specs/144-decision-note.md's status line becomes approved"
NOT_TAKEN = "  needs-decision: the answer doesn't take the recommended option"


def zoned(zone: str = "scope", asks: tuple[str, ...] = (), head: str = HEAD_SHA) -> str:
    """test_pr_gate's question at head, with its zone line and an `Asked for:` line per ask"""
    return questions.question(zone=zone, asked_for=asks, head=head)


def url(number: int) -> str:
    return f"https://github.com/o/r/pull/7#issuecomment-{number}"


def by_bot(body: str, when: str, number: int) -> dict[str, Any]:
    return {**pr_comment(body, when, login=BOT_LOGIN, association="NONE", bot=True), "url": url(number)}


def asking(number: int, when: str, zone: str = "scope", asks: tuple[str, ...] = ()) -> dict[str, Any]:
    return by_bot(zoned(zone, asks), when, number)


def relayed(option: int, answers: int, when: str, number: int) -> dict[str, Any]:
    """The App's relay of the option, naming the question comment answers, as `decision answer`
    writes it"""
    return by_bot(questions.relay(option, question_id=str(answers)), when, number)


WITHDRAWN = questions.withdrawn()


def withdrawn(when: str, number: int) -> dict[str, Any]:
    return by_bot(WITHDRAWN, when, number)


@pytest.fixture
def work(tmp_path: Path) -> Path:
    return checkout(tmp_path, {"docs/product.md": DIRECTION, "REVIEW.md": REVIEW})


# The #2734 sequence: the scope question with its `Asked for:` line, the relay of 1 naming it, then a
# gate session's question on the same zone at the same head, naming no ask
ANSWERED = (asking(1, at(11), asks=(ASK,)), relayed(1, 1, at(11, 30), 2))

CASES: list[tuple[str, tuple[dict[str, Any], ...], list[str] | None, str | None]] = [
    # (case, the comments after ANSWERED or alone, the gate's needs-decision lines (None: it lands), the
    # answer status --item names)
    ("2734: the repeat names no ask", (*ANSWERED, asking(3, at(12))), None, url(2)),
    ("the repeat names the same ask", (*ANSWERED, asking(3, at(12), asks=(ASK,))), None, url(2)),
    ("the repeat is withdrawn", (*ANSWERED, asking(3, at(12)), withdrawn(at(12, 30), 4)), None, url(2)),
    ("another zone is no repeat", (*ANSWERED, asking(3, at(12), zone="security")), [], None),
    ("another ask is no repeat", (*ANSWERED, asking(3, at(12), asks=(ASK, "security: x"))), [], None),
    (
        "another question in between",
        (*ANSWERED, asking(3, at(12), zone="security"), asking(4, at(13))),
        [],
        None,
    ),
    (
        "the earlier answer took another option",
        (asking(1, at(11), asks=(ASK,)), relayed(2, 1, at(11, 30), 2), asking(3, at(12))),
        [],
        None,
    ),
    ("the repeat's own answer wins", (*ANSWERED, asking(3, at(12)), relayed(2, 3, at(13), 4)), [NOT_TAKEN], url(4)),
    (
        "a withdrawn question in between is skipped",
        (*ANSWERED, asking(3, at(12), zone="security"), withdrawn(at(12, 30), 4)),
        None,
        url(2),
    ),
    (
        "a newer answer to the ask decides",
        (*ANSWERED, asking(3, at(12)), relayed(2, 3, at(12, 30), 4), asking(5, at(13))),
        [],
        None,
    ),
    ("the only question is withdrawn", (asking(1, at(11)), withdrawn(at(11, 30), 2)), [], None),
    (
        "what the withdrawn question collected goes with it",
        (asking(1, at(11)), pr_comment("1", at(11, 20)), withdrawn(at(11, 30), 3)),
        [],
        None,
    ),
]


@pytest.mark.parametrize(("comments", "why"), [(c[1], c[2]) for c in CASES], ids=[c[0] for c in CASES])
def test_2737_the_gate_reads_an_answered_ask_once(
    tmp_path: Path, work: Path, comments: tuple[dict[str, Any], ...], why: list[str] | None
) -> None:
    proc = protected(tmp_path, work, headed(files=("src/land.py",)), thread(*comments))
    if why is None:
        assert (proc.returncode, proc.stdout) == (0, MAIN_READY), proc.stdout + proc.stderr
    else:
        assert proc.returncode == 5, proc.stdout + proc.stderr
        assert proc.stdout.splitlines()[1:] == [PROTECTED_ASK, *why]


def as_status(comment: dict[str, Any]) -> dict[str, object]:
    """A test comment as status --item's GraphQL read spells it"""
    author = comment["author"]
    found = wrote(comment["body"], login=author["login"], typename=author["__typename"])
    return {**found, "authorAssociation": comment["authorAssociation"], "url": comment["url"]}


@pytest.mark.parametrize(("comments", "named"), [(c[1], c[3]) for c in CASES], ids=[c[0] for c in CASES])
def test_2737_status_item_names_the_answer_the_gate_reads(
    comments: tuple[dict[str, Any], ...], named: str | None
) -> None:
    """status --item names the answer the gate counts in every case above: the same reading of the
    open question (#2737's success); a case the gate holds names no answer, or the repeat's own"""
    with_urls = [c if "url" in c else {**c, "url": url(99)} for c in comments]
    text = json.dumps({"data": {"repository": {"pullRequest": spec_thread(*map(as_status, with_urls), files=[])}}})
    found = item_status.counted_answer(text, 7, BOT_LOGIN, (Login("romamo"),))
    assert found == named


def test_2737_live_leaves_out_each_withdrawn_question() -> None:
    rt = gate.retro()
    bots = frozenset({BOT_LOGIN})
    q1, q2 = asking(1, at(11)), asking(2, at(12), zone="security")
    reply, back = pr_comment("1", at(12, 10)), withdrawn(at(12, 30), 4)
    assert rt.live([q1, q2, reply, back], bots) == [q1]
    assert rt.live([q1, back, q2, back], bots) == []
    assert rt.live([back, q1], bots) == [back, q1]  # nothing before it to take back
    # an outsider's marker takes nothing back
    outsider = {**pr_comment(WITHDRAWN, at(12, 30), login="someone", association="NONE"), "url": url(5)}
    assert rt.live([q1, outsider], bots) == [q1, outsider]


ISSUE_ASK = (
    "<!-- shipmill:needs-decision -->\n<!-- shipmill:zone contract-change -->\n@romamo Decision needed: rename X?\n\n"
    "1. Rename it (recommended): clearer\n2. Keep it\n"
)


@pytest.mark.parametrize(
    ("newer", "older", "same"),
    [
        (zoned(), zoned(asks=(ASK,)), True),
        (zoned(asks=(ASK,)), zoned(asks=(ASK,)), True),
        (zoned(asks=(ASK,)), zoned(), False),
        (zoned("security"), zoned(), False),
        (
            questions.question(head=HEAD_SHA),
            questions.question(head=HEAD_SHA),
            False,
        ),  # no zone line: a free question is never a repeat
        (zoned(), zoned(head="b" * 40), False),  # no ask named: a repeat only at the same head
        (zoned(asks=(ASK,), head="b" * 40), zoned(asks=(ASK,)), True),  # asks named: the gate judges the head
        (ISSUE_ASK, ISSUE_ASK, False),  # an issue's question names no head: naming no ask, never a repeat
    ],
    ids=["no ask", "same ask", "a new ask", "another zone", "no zone", "another head", "asks at another head", "issue"],
)
def test_2737_repeats_compares_zone_and_asks(newer: str, older: str, same: bool) -> None:
    assert gate.retro().repeats(newer, older) is same


# decision answer reads the open question from the comments, with or without the label (#2737)

APP = "shipmill-demo[bot]"
OPTIONS = ("Take every recommendation: it lands", "Keep it open: nothing lands")


def item_of(*comments: Comment, labels: frozenset[str] = frozenset()) -> Item:
    return Item(7, ItemKind.PULL, True, Labels.of(sorted(labels)), "", "2026-11-20T10:00:00Z", comments)


def app_question(when: str, number: str, zone: str = "scope") -> Comment:
    body = questions.question("which way?", OPTIONS, to="amy", zone=zone)
    return Comment(APP, "NONE", body, when, number)


def app_withdrawn(when: str) -> Comment:
    return Comment(APP, "NONE", WITHDRAWN, when, "")


def relay_of(item: Item) -> answer.Composed:
    request = Request(Kind.QUESTION, 7, "1", "amy")
    return answer.compose(item, request, APP, frozenset({"amy"}), frozenset)


def relayed_question(composed: answer.Composed) -> str:
    """The comment id the relay's marker names as the question it answers (#2625, spec 160)"""
    found = question_family.relay(marked(composed.body), question_family.REPO)
    assert found is not None and found.question is not None, composed.body
    return str(found.question)


def test_2737_decision_answer_answers_a_question_without_the_label() -> None:
    asked = app_question("2026-11-20T10:01:00Z", "11")
    bare = relay_of(item_of(asked))
    assert relayed_question(bare) == "11"
    assert not bare.unlabel  # nothing to take off
    assert relay_of(item_of(asked, labels=frozenset({"needs-decision"}))).unlabel


def test_2737_decision_answer_skips_a_withdrawn_question() -> None:
    first = app_question("2026-11-20T10:01:00Z", "11")
    second = app_question("2026-11-20T10:02:00Z", "12", zone="security")
    composed = relay_of(item_of(first, second, app_withdrawn("2026-11-20T10:03:00Z")))
    assert relayed_question(composed) == "11"


def test_2737_decision_answer_refuses_only_when_no_question_is_open() -> None:
    only = item_of(app_question("2026-11-20T10:01:00Z", "11"), app_withdrawn("2026-11-20T10:02:00Z"))
    with pytest.raises(ReleaseError, match="carries no open needs-decision question"):
        relay_of(only)
    reply = Comment("amy", "OWNER", "1", "2026-11-20T10:02:00Z", "12")
    answered = item_of(app_question("2026-11-20T10:01:00Z", "11"), *read_reply(reply, 1))
    with pytest.raises(ReleaseError, match="carries no open needs-decision question"):
        relay_of(answered)
    # a typed reply no reading covers answers nothing (spec 160 section 3): the question stays open
    assert relayed_question(relay_of(item_of(app_question("2026-11-20T10:01:00Z", "11"), reply))) == "11"


# `decision ask` posts no question that asks again what the maintainer answered at the same head
# (#2737); spec 150 moved the rule from shipmill gh into the operation, `asking.repeat_of`

GH_BOT = "demo-agent[bot]"
GH_QUESTION = zoned(asks=(ASK,))
GH_RELAY = questions.relay(question_id="1")
URL = "https://github.com/romamo/demo/pull/41#issuecomment-"


def thread_of(*rows: tuple[str, str, str]) -> list[Row]:
    return [Row(login, association, body, f"{URL}{n + 1}") for n, (login, association, body) in enumerate(rows)]


def answered_thread(*more: tuple[str, str, str]) -> list[Row]:
    return thread_of((GH_BOT, "NONE", GH_QUESTION), (GH_BOT, "NONE", GH_RELAY), *more)


@pytest.mark.parametrize("repeat", [zoned(), zoned(asks=(ASK,))], ids=["2734: no ask named", "the same ask"])
def test_2737_decision_ask_refuses_a_repeat_of_an_answered_question(repeat: str) -> None:
    assert repeat_of(repeat, answered_thread(), GH_BOT) == f"{URL}1"


@pytest.mark.parametrize(
    ("repeat", "thread"),
    [
        (zoned(head="b" * 40), answered_thread()),  # another head: the gate judges whether the answer covers it
        (zoned("security"), answered_thread()),  # another zone
        (zoned(asks=(ASK, "security: x")), answered_thread()),  # a new ask
        (zoned(), thread_of((GH_BOT, "NONE", GH_QUESTION))),  # the earlier question has no answer
        (zoned(), thread_of((GH_BOT, "NONE", GH_QUESTION), ("romamo", "OWNER", "2"))),  # another option
        (zoned(), answered_thread((GH_BOT, "NONE", WITHDRAWN))),  # nothing stands: the answered one withdrawn
    ],
    ids=["another head", "another zone", "a new ask", "unanswered", "another option", "withdrawn"],
)
def test_2737_decision_ask_posts_a_question_the_gate_may_still_need(repeat: str, thread: list[Row]) -> None:
    assert repeat_of(repeat, thread, GH_BOT) is None


def test_3038_f9_without_the_app_an_outsiders_pasted_question_stands_for_no_earlier_ask() -> None:
    """S-160-21, D-62: with no --bot-login, an outsider's copy of shipmill's question is not the
    earlier ask a repeat takes its answer from; a trusted author's is (#3038 review F-9)"""
    from shipmill.scripts import retro

    body = zoned(asks=(ASK,))
    outsider = pr_comment(body, at(11), login="mallory", association="NONE")
    owner = pr_comment(body, at(11), login="amy", association="OWNER")
    app = pr_comment(body, at(11), login=BOT_LOGIN, association="NONE", bot=True)
    assert not retro.own_question(outsider, frozenset())
    assert retro.own_question(owner, frozenset())
    assert retro.own_question(app, frozenset({BOT_LOGIN}))
    assert not retro.own_question(owner, frozenset({BOT_LOGIN}))
