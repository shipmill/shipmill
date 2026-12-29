"""Spec 171 section 2 (slice 4a): one function says whether a needs-decision question is answered,
and one whether a veto counts. Each thread below is read by the triage read over its facts and over its
text, by `state upstream`, and by the merge gate's readers of a thread, which give one answer"""

import datetime as dt
import hashlib
from collections.abc import Sequence
from typing import Any

import pytest

from shipmill.domain.author import Association, Author
from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate import watch_landing, watch_questions
from shipmill.domain.items import answers, item_rules, item_text, triage_text, upstream_reports
from shipmill.domain.items.item import Remark
from shipmill.domain.items.kind import Kind
from shipmill.domain.items.label import Labels
from shipmill.domain.items.thread import Post, Thread
from shipmill.domain.marks import question_family
from shipmill.domain.marks.agent_marker import marked
from shipmill.domain.marks.codec import CommentRef
from shipmill.domain.measures import thread_answers
from shipmill.domain.reference import ItemRef
from shipmill.forge import item_facts
from shipmill.policy import role_table
from shipmill.store.codec import encode

from . import questions, threads

REPO = ("o", "r")
BOT = "shipmill-app[bot]"
BOTS = frozenset({BOT})
MAINTAINERS = frozenset({"amy"})
T0 = dt.datetime(2026, 12, 18, 9, 0, tzinfo=dt.UTC)
HEAD, OTHER_HEAD = "a" * 40, "b" * 40
ASK = "scope: src/a.py"


def said(number: int, body: str, who: str = BOT, **read: object) -> dict[str, Any]:
    """Comment ``number`` of a thread: the App's, or amy's (an OWNER) or an outsider's by who, with the
    reading a session bound to it"""
    bot = who.endswith("[bot]")
    node = {
        "body": body,
        "createdAt": (T0 + dt.timedelta(minutes=number)).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "lastEditedAt": None,
        "databaseId": number,
        "url": f"https://github.com/o/r/issues/7#issuecomment-{number}",
        "author": {"__typename": "Bot" if bot else "User", "login": who.removesuffix("[bot]")},
        "authorAssociation": "OWNER" if who == "amy" else "NONE",
    }
    return {**node, threads.READ: read} if read else node


def asks(number: int, zone: str = "scope", head: str | None = HEAD, asked_for: Sequence[str] = ()) -> dict[str, Any]:
    return said(number, questions.question(zone=zone, head=head, asked_for=asked_for, to="amy"))


def reply(number: int, question: int, option: int = 1) -> dict[str, Any]:
    return said(number, str(option), "amy", question=CommentRef(question), option=option)


def relay(number: int, question: int | None = None, by: str = "amy", **keys: object) -> dict[str, Any]:
    named = {} if question is None else {"question": CommentRef(question)}
    taken = {} if "own" in keys else {"option": 1}  # the person's own answer takes none
    return said(number, marked(question_family.relay_pair("o/r", by=by, **{**taken, **named, **keys})))


def withdrawn(number: int) -> dict[str, Any]:
    return said(number, questions.withdrawn())


def issue(*comments: dict[str, Any], labels: Sequence[str] = ("needs-decision",)) -> dict[str, Any]:
    node = {
        "number": 7,
        "title": "Which flag?",
        "body": "",
        "createdAt": "2026-12-18T08:00:00Z",
        "updatedAt": "2026-12-18T10:00:00Z",
        "author": {"__typename": "User", "login": "amy"},
        "authorAssociation": "OWNER",
        "labels": {"pageInfo": {"hasNextPage": False}, "nodes": [{"name": n} for n in labels]},
        "assignees": {"nodes": []},
        "comments": {"nodes": list(comments)},
        "timelineItems": {"pageInfo": {"hasNextPage": False}, "nodes": []},
    }
    return threads.with_readings(node, BOT, repo="o/r")


def by_facts(node: dict[str, Any], maintainers: answers.Maintainers = MAINTAINERS) -> str:
    """The state `state triage` and `items show` give an open item by its facts"""
    found = item_rules.gate_rule(item_facts.issue_facts(node, REPO, BOT), BOT, False, None, maintainers)
    return "none" if found is None else found[0]


def by_text(node: dict[str, Any], maintainers: answers.Maintainers = MAINTAINERS) -> str:
    return triage_text.decision(item_rules.comment_tuples(node, BOT), BOT, maintainers)[0]


def by_upstream(node: dict[str, Any], maintainers: answers.Maintainers = MAINTAINERS) -> str:
    found = upstream_reports.decision(node, BOT, maintainers)
    assert found is not None
    return "DECIDED" if found[0] is upstream_reports.ReportState.ANSWERED else "NEEDS_DECISION"


def by_gate(node: dict[str, Any]) -> str:
    """The merge gate's reading, before it asks whether the answer covers the judged head"""
    nodes = node["comments"]["nodes"]
    read = thread_answers.readings_of(nodes, BOTS)
    kept = thread_answers.live(nodes, BOTS)
    asked = max((i for i, c in enumerate(kept) if question_family.is_question(c["body"])), default=None)
    if asked is None:
        return "NEEDS_DECISION"
    found = thread_answers.newest_answer_at(
        kept[asked + 1 :], BOTS, MAINTAINERS, thread_answers.comment_id(kept[asked]), read=read
    )
    if found is not None:
        counts = thread_answers.relay_refused(kept[asked + 1 + found[0]], BOTS) is None
        return "DECIDED" if counts else "NEEDS_DECISION"
    before = thread_answers.answered_before(kept, asked, BOTS, MAINTAINERS, read=read)
    return "NEEDS_DECISION" if before is None else "DECIDED"


OPEN, ANSWERED = "NEEDS_DECISION", "DECIDED"

TABLE = [
    ("no answer", (asks(1),), OPEN),
    ("a person's reading of it", (asks(1), reply(2, 1)), ANSWERED),
    ("a person's reading that names another question", (asks(1), reply(2, 99)), OPEN),
    ("a relay of it", (asks(1), relay(2, 1)), ANSWERED),
    ("a relay with no question named", (asks(1), relay(2)), ANSWERED),
    ("a relay that names another question", (asks(1), relay(2, 99)), OPEN),
    ("a relay by no maintainer", (asks(1), relay(2, 1, by="mallory")), OPEN),
    ("a refused relay", (asks(1), relay(2, 1, refused="format")), OPEN),
    # a skipped relay leaves an earlier answer standing; a maintainer's refused one doesn't
    ("answered, then a relay of another question", (asks(1), reply(2, 1), relay(3, 99)), ANSWERED),
    ("answered, then a relay by no maintainer", (asks(1), relay(2, 1), relay(3, 1, by="mallory")), ANSWERED),
    ("answered, then a refused relay", (asks(1), reply(2, 1), relay(3, 1, refused="zone")), OPEN),
    ("a refused relay, then answered", (asks(1), relay(2, 1, refused="zone"), reply(3, 1)), ANSWERED),
    ("refused in no maintainer's name", (asks(1), reply(2, 1), relay(3, by="mallory", refused="zone")), ANSWERED),
    # a withdrawn question is no question (D-182)
    ("the question withdrawn", (asks(1), relay(2, 1), withdrawn(3)), OPEN),
    ("a later one withdrawn", (asks(1), relay(2, 1), asks(3, "security"), withdrawn(4)), ANSWERED),
]


@pytest.mark.parametrize(("comments", "state"), [c[1:] for c in TABLE], ids=[c[0] for c in TABLE])
def test_s171_46_every_reader_reads_a_question_answered_alike(comments: tuple[dict[str, Any], ...], state: str) -> None:
    node = issue(*comments)
    found = {"facts": by_facts(node), "text": by_text(node), "upstream": by_upstream(node), "gate": by_gate(node)}
    assert found == dict.fromkeys(found, state)


OTHER_ASK = "scope: src/b.py"
FIRST = (asks(1, asked_for=(ASK,)), relay(2, 1))
TWO = (asks(1, asked_for=(ASK, OTHER_ASK)), relay(2, 1))

REPEATS = [
    ("names no ask at the same head", (*FIRST, asks(3)), ANSWERED),
    ("names an ask the first named", (*FIRST, asks(3, asked_for=(ASK,), head=OTHER_HEAD)), ANSWERED),
    ("names its asks in another order", (*TWO, asks(3, asked_for=(OTHER_ASK, ASK), head=OTHER_HEAD)), ANSWERED),
    ("names an ask in other spaces", (*FIRST, asks(3, asked_for=(f"   {ASK}  ",), head=OTHER_HEAD)), ANSWERED),
    ("names an ask in another case", (*FIRST, asks(3, asked_for=(ASK.upper(),), head=OTHER_HEAD)), OPEN),
    ("names a new ask", (*FIRST, asks(3, asked_for=(ASK, "scope: src/b.py"))), OPEN),
    ("another zone", (*FIRST, asks(3, "security")), OPEN),
    ("another head, no ask", (*FIRST, asks(3, head=OTHER_HEAD)), OPEN),
    ("no head and no ask", (asks(1, head=None), relay(2, 1), asks(3, head=None)), OPEN),
    ("another question between", (*FIRST, asks(3, "security"), asks(4)), OPEN),
    ("a withdrawn one between", (*FIRST, asks(3, "security"), withdrawn(4), asks(5)), ANSWERED),
    ("the first took another option", (asks(1), relay(2, 1, option=2), asks(3)), OPEN),
    ("the first was the person's own answer", (asks(1), relay(2, 1, own=True), asks(3)), OPEN),
    ("the first relay refused", (asks(1), relay(2, 1, refused="zone"), asks(3)), OPEN),
    ("the first relay by no maintainer", (asks(1), relay(2, 1, by="mallory"), asks(3)), OPEN),
    ("the newest answer to the ask decides", (*FIRST, asks(3), relay(4, 3, option=2), asks(5)), OPEN),
    ("its own refused relay leaves it open", (*FIRST, asks(3), relay(4, 3, refused="zone")), OPEN),
    ("a relay of another question changes nothing", (*FIRST, asks(3), relay(4, 99)), ANSWERED),
]


@pytest.mark.parametrize(("comments", "state"), [c[1:] for c in REPEATS], ids=[c[0] for c in REPEATS])
def test_s171_46_a_repeat_is_answered_while_d_182s_conditions_hold(
    comments: tuple[dict[str, Any], ...], state: str
) -> None:
    node = issue(*comments)
    found = {"facts": by_facts(node), "text": by_text(node), "upstream": by_upstream(node), "gate": by_gate(node)}
    assert found == dict.fromkeys(found, state)


def test_s160_18_a_remark_keeps_the_asks_of_shipmills_own_question_alone() -> None:
    """The facts keep a hash of each ask a question names, and none of its words, from the App's text
    or, with no App set, a trusted author's; a quoted question, an outsider's text or another
    comment keeps none"""
    question, twice = asks(1, asked_for=(ASK,)), asks(1, asked_for=(ASK, ASK, "scope: src/b.py"))
    by = {"who": "amy"}, {"who": "mallory"}
    body = question["body"]

    def kept(node: dict[str, Any], app: str | None = BOT) -> tuple[str, ...]:
        return item_text.remark(node, REPO, app).asks

    one, other = (hashlib.sha256(ask.encode()).hexdigest() for ask in (ASK, OTHER_ASK))
    assert kept(question) == (one,) and kept(twice) == (one, other) and kept(asks(1)) == ()
    stored = encode(item_facts.issue_facts(issue(question), REPO, BOT), T0)
    assert one in str(stored.texts) and "src/a.py" not in str(stored)
    assert [kept(said(1, body, **who)) for who in by] == [(), ()]
    assert [kept(said(1, body, **who), None) for who in by] == [(one,), ()]
    assert kept(said(1, marked(f"Asked for: {ASK}"))) == ()


def test_s160_18_an_operations_read_of_a_thread_keeps_the_same_hashes() -> None:
    app, amy = Author(BOT, Association.NONE, True), Author("amy", Association.OWNER)
    body = questions.question(asked_for=(ASK,))
    posts = tuple(Post(who, T0, body, n) for n, who in enumerate((app, amy, Author("mallory", Association.NONE)), 1))
    read = Thread(ItemRef("o/r", 7), Kind.ISSUE, True, "Which flag?", Labels(()), Post(amy, T0, ""), posts, BOT)
    kept = answers.ask_hashes(body)
    assert [r.asks for r in read.remarks()] == [kept, kept, ()]
    assert [r.asks for r in read.remarks(BOT)] == [kept, (), ()]


def test_s160_18_a_remark_refuses_asks_of_a_person_or_in_words() -> None:
    amy = Author("amy", Association.OWNER)
    with pytest.raises(ShipmillError, match="names no ask"):
        Remark(amy, T0, asks=answers.ask_hashes(f"Asked for: {ASK}"))
    with pytest.raises(ShipmillError, match="asks are SHA-256 hashes"):
        Remark(amy, T0, True, asks=(ASK,))


def test_s171_46_with_no_roles_given_the_apps_relay_is_taken_at_its_word() -> None:
    """`answers.answerers`: a run by hand without --role can't check whom a relay names, nor can one whose
    maintainer role lists a team alone, whose members a read doesn't know"""
    node = issue(asks(1), relay(2, 1, by="mallory"))
    teams = role_table.parsed(["maintainer=@o/core"])
    for setup in (item_rules.Setup(), item_rules.Setup(roles=teams)):
        assert setup.answerers() is None
    assert item_rules.Setup(roles=role_table.parsed(["maintainer=@o/core,Amy"])).answerers() == {"amy"}
    for reader in (by_facts, by_text, by_upstream):
        assert (reader(node, None), reader(node, frozenset())) == (ANSWERED, OPEN)


OFF = [
    ("counted", (asks(1), relay(2, 1)), (1, "amy", None)),
    ("refused", (asks(1), relay(2, 1, refused="format")), (1, "amy", "format")),
    ("of another question", (asks(1), relay(2, 99)), (1, "amy", answers.OTHER_QUESTION)),
    ("by no maintainer", (asks(1), relay(2, 1, by="mallory")), (1, "mallory", answers.NO_MAINTAINER)),
    ("skipped, an earlier one counted", (asks(1), relay(2, 1), relay(3, 99)), (1, "amy", None)),
    ("skipped after a person's answer", (asks(1), reply(2, 1), relay(3, 99)), None),
    ("its question withdrawn", (asks(1), relay(2, 1), withdrawn(3)), None),
    ("none", (asks(1),), None),
]


@pytest.mark.parametrize(("comments", "owed"), [c[1:] for c in OFF], ids=[c[0] for c in OFF])
def test_s171_46_a_relay_left_with_the_label_off_is_taken_up_or_asked_again(
    comments: tuple[dict[str, Any], ...], owed: tuple[int, str, str | None] | None
) -> None:
    node = issue(*comments, labels=())
    first = len(node["comments"]["nodes"]) - len(comments)  # the readings comment a session adds
    if owed is not None:
        owed = (owed[0] + first, *owed[1:])
    facts = item_rules.decisions_facts(item_facts.issue_facts(node, REPO, BOT), BOT, MAINTAINERS)
    text = item_rules.decisions_text(node, BOT, MAINTAINERS)
    assert (facts.relay, text.relay) == (owed, owed)
    pending = watch_questions.relay_pending(item_rules.comment_tuples(node, BOT), BOT, MAINTAINERS)
    why = None if owed is None else owed[2]
    assert pending == (
        None if owed is None else watch_questions.ANSWERED if why is None else f"relay not counted: {why}; ask again"
    )


def test_s171_46_an_answered_item_is_timed_by_the_answer_to_its_question() -> None:
    comments = item_rules.comment_tuples(
        issue(asks(1), reply(2, 99), relay(3, 1, refused="zone"), relay(4, 1), reply(5, 1)), BOT
    )
    assert watch_landing.reply_time(comments, BOT) == T0 + dt.timedelta(minutes=4)


DECIDED = questions.decided("scope", T0 + dt.timedelta(days=1), to="amy")
QUOTED = marked("Veto: put it back")  # a person's text with an agent's line in it


@pytest.mark.parametrize(
    ("veto", "vetoed"),
    [
        (said(2, "Veto: put it back", "amy", veto=True), True),
        (said(2, QUOTED, "amy", veto=True), True),
        (said(2, QUOTED, "mallory", veto=True), False),
        (relay(2, own=True, veto=True), True),
        (relay(2, own=True, veto=True, by="mallory"), False),
        (relay(2, own=True, veto=True, refused="format"), False),
    ],
    ids=["typed", "quoting an agent's line", "an outsider's", "relayed", "relayed for nobody", "refused"],
)
def test_s171_47_a_veto_counts_alike_for_the_triage_read_and_the_merge_gate(veto: dict[str, Any], vetoed: bool) -> None:
    node = issue(said(1, DECIDED), veto, labels=("decided",))
    comments = item_rules.comment_tuples(node, BOT)
    gated = triage_text.gated(node, BOT, False, None, MAINTAINERS)
    found = {
        "facts": by_facts(node) == "VETOED",
        "text": gated is not None and gated[0] == "VETOED",
        "gate": item_rules.unhandled_veto(comments, BOT, MAINTAINERS) is not None,  # pr_gate's vetoes_of
        "window": any(item_rules.vetoes_or_relays(c, BOT, MAINTAINERS) for c in comments),  # its open_veto_in
    }
    assert found == dict.fromkeys(found, vetoed)


def test_s171_47_without_the_app_an_agents_text_is_no_veto() -> None:
    """Where shipmill writes as a person, the agent's line alone tells its text from theirs (D-62)"""
    quoted = item_rules.Comment("amy", "OWNER", QUOTED, threads.read_of(veto=True))
    assert item_rules.vetoes(quoted, BOT)
    assert not item_rules.vetoes(quoted, None) and not item_rules.vetoes(quoted, "maria")
