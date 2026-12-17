"""#2625: a relay names the question it answers, its relay marker's question= (spec 160 section 2,
which replaced the hidden `<!-- shipmill:answers <id> -->` line), so the merge gate (pr_gate.py)
and the retro's count skip a relay naming another comment than the open question; a relay without
it reads as before (D-89, D-93)"""

import json
from pathlib import Path
from typing import Any

import pytest

from shipmill import answer, item_status, question_family
from shipmill.agent_marker import marked
from shipmill.agents import Login
from shipmill.answer import Comment, Item, Kind, Request
from shipmill.cli import main
from shipmill.model import CommentRef, Labels
from shipmill.model import Kind as ItemKind

from . import questions
from . import threads as thread_texts
from .test_pr_gate import (
    DIRECTION,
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
from .test_pr_gate import asked as pr_asked
from .test_pr_gate import comment as pr_comment
from .test_retro import ASKED, END, after
from .test_retro import BOT as RETRO_BOT
from .test_retro import bot as retro_bot
from .test_retro import comment as retro_comment
from .test_retro import question as retro_question
from .test_retro import read as retro_read
from .test_retro import relayed as retro_relayed
from .test_status_item import Fake, spec_thread, wrote
from .test_status_picture import host, repo_with_release

QUESTION_ID = "7619865470"
OTHER_ID = "7619863372"
NOT_TAKEN = "  needs-decision: the answer doesn't take the recommended option"


SIGNED = "Written by shipmill.\n<!-- shipmill:agent -->"


def url(number: str, kind: str = "pull") -> str:
    return f"https://github.com/o/r/{kind}/7#issuecomment-{number}"


def names(number: str) -> str:
    """The hidden line a legacy relay named its question on, before spec 160"""
    return f"<!-- shipmill:answers {number} -->"


def relay_body(question: str | None, by: str, prose: str, keys: dict[str, Any]) -> str:
    """A relay's body as `decision answer` writes it: its relay marker naming the question comment
    question (None: no question=) under its visible line, its prose, the agent marker last"""
    named = {} if question is None else {"question": question}
    return (
        f"{question_family.relay_pair('o/r', by=by, **named, **keys)}\n\nRelayed by Claude Code.\n{prose}\n\n{SIGNED}\n"
    )


def named_relay(when: str, question: str | None, prose: str = "", **keys: Any) -> dict[str, Any]:
    """The App's relay of keys, naming the question comment question (None: none)"""
    body = relay_body(question, "romamo", prose, keys)
    return pr_comment(body, when, login="shipmill-demo", association="NONE", bot=True)


def replied(option: int, when: str) -> dict[str, Any]:
    """The maintainer's typed reply taking option, as a session reads it: its reading names the
    open question and the option (spec 160 section 3), what the gate counts"""
    keys = {"question": CommentRef(int(QUESTION_ID)), "option": option}
    return {**pr_comment(str(option), when), thread_texts.READ: keys}


def with_url(found: dict[str, Any], number: str) -> dict[str, Any]:
    return {**found, "url": url(number)}


# the hold-lift relay of the issue: the person's own answer, which takes no option
HOLD_LIFTED: dict[str, Any] = {
    "own": True,
    "prose": "Their own answer: the queue reads 0 messages, so the hold is lifted",
}


@pytest.fixture
def work(tmp_path: Path) -> Path:
    return checkout(tmp_path, {"docs/product.md": DIRECTION, "REVIEW.md": REVIEW})


@pytest.mark.parametrize(
    ("later", "why"),
    [
        # the issue's case: the maintainer's `1`, then a relay naming another comment is skipped
        ((named_relay(at(12), QUESTION_ID, option=1), named_relay(at(13), OTHER_ID, **HOLD_LIFTED)), None),
        ((replied(1, at(12)), named_relay(at(13), OTHER_ID, **HOLD_LIFTED)), None),
        ((named_relay(at(12), QUESTION_ID, option=1), named_relay(at(13), OTHER_ID, option=2)), None),
        # a relay naming the open question counts as the newest answer, as before
        ((named_relay(at(12), QUESTION_ID, option=1), named_relay(at(13), QUESTION_ID, **HOLD_LIFTED)), [NOT_TAKEN]),
        ((replied(1, at(12)), named_relay(at(13), QUESTION_ID, option=2)), [NOT_TAKEN]),
        # a relay naming no question reads as before (option 1: it still shadows)
        ((named_relay(at(12), QUESTION_ID, option=1), named_relay(at(13), None, **HOLD_LIFTED)), [NOT_TAKEN]),
        # a person's direct reply reads as D-89 says
        ((named_relay(at(12), QUESTION_ID, option=1), replied(2, at(13))), [NOT_TAKEN]),
        # a relay naming another comment answers nothing on its own
        ((named_relay(at(12), OTHER_ID, option=1),), []),
    ],
)
def test_2625_the_gate_skips_a_relay_naming_another_comment(
    tmp_path: Path, work: Path, later: tuple[dict[str, Any], ...], why: list[str] | None
) -> None:
    asked = with_url(pr_asked(), QUESTION_ID)
    proc = protected(tmp_path, work, headed(files=("src/land.py",)), thread(asked, *later))
    if why is None:
        assert (proc.returncode, proc.stdout) == (0, MAIN_READY), proc.stdout + proc.stderr
    else:
        assert proc.returncode == 5, proc.stdout + proc.stderr
        assert proc.stdout.splitlines()[1:] == [PROTECTED_ASK, *why]


def test_2625_a_relay_naming_the_question_is_in_its_grammar(tmp_path: Path, work: Path) -> None:
    """question= puts no relay out of its grammar (D-93), with a basis and a note or without"""
    asked = with_url(pr_asked(), QUESTION_ID)
    for keys, prose in (({}, ""), ({"basis": "item"}, "Note: checked")):
        relayed = named_relay(at(12), QUESTION_ID, prose, option=1, **keys)
        proc = protected(tmp_path, work, headed(files=("src/land.py",)), thread(asked, relayed))
        assert (proc.returncode, proc.stdout) == (0, MAIN_READY), proc.stdout + proc.stderr


def test_2625_a_question_whose_id_is_unread_reads_every_relay_as_before(tmp_path: Path, work: Path) -> None:
    """a thread read without the comments' url names no question: a relay counts as before"""
    later = (named_relay(at(12), QUESTION_ID, option=1), named_relay(at(13), OTHER_ID, **HOLD_LIFTED))
    proc = protected(tmp_path, work, headed(files=("src/land.py",)), thread(pr_asked(), *later))
    assert proc.returncode == 5 and proc.stdout.splitlines()[1:] == [PROTECTED_ASK, NOT_TAKEN], proc.stdout


@pytest.mark.parametrize(
    ("body", "read"),
    [
        (f"1\n\n{names('42')}", ("1", None, "42")),
        (f"{names('42')}\n\n1\n\nBasis: round", ("1", None, "42")),
        (f"1\n\nNote: x\n\n{names('42')}", ("1", None, "42")),
        (f"1\n\n{names('42')}\n\n{names('42')}", ("1", None, "42")),
        (f"1\n\n{names('42')}\n\n{names('43')}", ("1", "format", None)),  # two questions: out of the grammar
        ("1", ("1", None, None)),
        ("1\n\n<!-- shipmill:answers x -->", ("1", "format", None)),  # no comment id: any other HTML comment
    ],
)
def test_2625_parse_relay_reads_the_question_a_relay_names(body: str, read: tuple[Any, ...]) -> None:
    """the legacy relay's grammar, which part 4's migration reads (spec 160 section 6)"""
    rt_ = gate.retro()
    found = rt_.parse_relay(
        f"Decision by `@romamo`, relayed by Claude Code\n\n{body}\n\nWritten by shipmill.\n<!-- shipmill:agent -->"
    )
    assert (found.answer, found.refused, found.answers) == read


def test_2625_comment_id_reads_a_comments_url() -> None:
    rt_ = gate.retro()
    assert rt_.comment_id({"url": url(QUESTION_ID)}) == QUESTION_ID
    assert rt_.comment_id({"url": url(QUESTION_ID, "issues")}) == QUESTION_ID
    assert rt_.comment_id({"url": "https://github.com/o/r/pull/7"}) is None
    assert rt_.comment_id({}) is None


def test_2625_newest_answer_at_skips_a_relay_naming_another_question() -> None:
    rt_ = gate.retro()
    bots = frozenset({"shipmill-demo[bot]"})
    later = [named_relay(at(12), QUESTION_ID, option=1), named_relay(at(13), OTHER_ID, **HOLD_LIFTED)]
    assert rt_.newest_answer_at(later, bots, {"romamo"}, QUESTION_ID, read={}) == (0, "1")
    assert rt_.newest_answer_at(later, bots, {"romamo"}, OTHER_ID, read={}) == (1, "")  # own=yes: no option
    assert rt_.newest_answer_at(later, bots, {"romamo"}, read={}) == (1, "")  # as before
    assert rt_.answer_at(later[1:], bots, {"romamo"}, QUESTION_ID, read={}) is None


def test_2625_the_retro_counts_the_answer_the_gate_counts() -> None:
    """S-030-18: the first answer to a question, a relay naming another comment skipped as the gate skips it"""
    rt = gate.retro()
    question = {**retro_bot(retro_question(), ASKED), "url": url("5", "issues")}
    for named, recommended in (("6", 1), ("5", 0)):
        relayed = retro_bot(retro_relayed(option=2, question=named), after(1))
        reply = {**retro_comment("1", after(2)), thread_texts.READ: {"question": CommentRef(5), "option": 1}}
        threads = [retro_read({"kind": "issue", "number": 7, "comments": [question, relayed, reply]})]
        bots, maintainers = frozenset({f"{RETRO_BOT}[bot]"}), frozenset({"amy"})
        counts = rt.decision_counts(threads, rt.weeks(END, 7, 1), ["contract-change"], bots, maintainers).counts
        assert counts[0]["contract-change"]["answered"] == 1
        assert counts[0]["contract-change"]["recommended"] == recommended


# decision answer writes the line naming the open question

APP = "shipmill-demo[bot]"
QUESTION = questions.question(
    "which way?", ("Take every recommendation: it lands", "Keep it open: nothing lands"), to="amy"
)


def opened(question_id: str) -> Item:
    asked = Comment(APP, "NONE", marked(QUESTION), "2026-11-20T10:01:00Z", question_id)
    return Item(7, ItemKind.PULL, True, Labels.of(["needs-decision"]), "", "2026-11-20T10:00:00Z", (asked,))


def test_2625_decision_answer_names_the_question_it_answers() -> None:
    request = Request(Kind.QUESTION, 7, "1", "amy", note="checked")
    body = answer.compose(opened(QUESTION_ID), request, APP, frozenset({"amy"}), frozenset).body
    assert body.splitlines() == [
        f"Decision by `@amy` on comment {QUESTION_ID}: option 1.",
        f"<!-- shipmill:relay by=amy question={QUESTION_ID} option=1 -->",
        "",
        "Relayed by Claude Code.",
        "Option 1. Take every recommendation",
        "Note: checked",
    ]
    assert names(QUESTION_ID) not in body  # question= replaces the hidden line
    relay = question_family.relay(marked(body), "o/r")
    assert relay is not None and (relay.question, relay.option, relay.refused) == (int(QUESTION_ID), 1, None)
    # shipmill gh's relay hold (D-120) still reads it as a relay
    assert question_family.is_relay(marked(body))


def test_2625_decision_answer_without_the_questions_id_writes_no_line() -> None:
    request = Request(Kind.QUESTION, 7, "1", "amy")
    body = answer.compose(opened(""), request, APP, frozenset({"amy"}), frozenset).body
    assert body.splitlines() == [
        "Decision by `@amy`: option 1.",
        "<!-- shipmill:relay by=amy option=1 -->",
        "",
        "Relayed by Claude Code.",
        "Option 1. Take every recommendation",
    ]


# status --item names the answer the merge gate counts

STATUS_BOT = "shipmill-app[bot]"


def status_relay(question: str | None, number: str, **keys: Any) -> dict[str, object]:
    body = relay_body(question, "octocat", "", keys)
    return {**wrote(body, login="shipmill-app", typename="Bot", association="NONE"), "url": url(number)}


# the owner's question on a spec pull request, as `shipmill decision ask` writes it
SPEC_QUESTION = questions.question(
    "approve spec 140?",
    ("Approve it as written: every point takes its recommendation", "Change it: name the points to change"),
    to="octocat",
    zone="accepted-spec",
)


def counted(*comments: dict[str, object]) -> str | None:
    text = json.dumps({"data": {"repository": {"pullRequest": spec_thread(*comments, files=[])}}})
    return item_status.counted_answer(text, 9, STATUS_BOT, (Login("octocat"),))


def test_2625_counted_answer_is_the_one_the_gate_counts() -> None:
    asked = {**wrote(SPEC_QUESTION, login="o"), "url": url("1")}
    assert counted(asked) is None  # no answer yet
    assert counted(asked, status_relay("1", "2", option=1)) == url("2")
    assert counted(asked, status_relay("1", "2", option=1), status_relay("8", "3", own=True)) == url("2")
    assert counted(asked, status_relay("1", "2", option=1), status_relay(None, "3", own=True)) == url("3")
    assert counted(asked, status_relay("1", "2", option=1, refused="format")) is None  # not counted: format
    assert counted() is None  # no question


def test_2625_status_item_names_the_answer_the_gate_counts(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    root = repo_with_release(tmp_path / "repo")
    asked = {**wrote(SPEC_QUESTION, login="o"), "url": url("1")}
    reply = {**wrote("1"), "url": url("2")}
    fake = Fake(answer=spec_thread(asked, reply, files=[]))
    assert main(["--repo", str(root), "status", "--item", "9"], state=fake, login=host) == 0
    assert f"  answer:  the merge gate counts {url('2')}\n" in capsys.readouterr().out
