"""#2625: a relay names the question it answers, on a hidden `<!-- shipmill:answers <id> -->`
line that `decision answer` writes, so the merge gate (pr_gate.py) and the retro's count skip a
relay naming another comment than the open question; a relay without the line reads as before
(D-89, D-93)"""

import json
from pathlib import Path
from typing import Any

import pytest

from shipmill import answer, item_status
from shipmill.agent_marker import marked
from shipmill.agents import Login
from shipmill.answer import Comment, Item, Kind, Request
from shipmill.cli import main
from shipmill.model import Kind as ItemKind
from shipmill.model import Labels

from . import questions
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
from .test_retro import relay as retro_relay
from .test_status_item import Fake, spec_thread, wrote
from .test_status_picture import host, repo_with_release

QUESTION_ID = "7619865470"
OTHER_ID = "7619863372"
NOT_TAKEN = "  needs-decision: the answer doesn't take the recommended option"


SIGNED = "Written by shipmill.\n<!-- shipmill:agent -->"


def url(number: str, kind: str = "pull") -> str:
    return f"https://github.com/o/r/{kind}/7#issuecomment-{number}"


def names(number: str) -> str:
    return f"<!-- shipmill:answers {number} -->"


def named_relay(answer_line: str, when: str, question: str | None) -> dict[str, Any]:
    """The App's relay of the answer line, naming the question comment question (None: no line),
    as `decision answer` writes it, the agent marker last"""
    hidden = "" if question is None else f"\n\n{names(question)}"
    body = f"Decision by `@romamo`, relayed by Claude Code\n\n{answer_line}{hidden}\n\n{SIGNED}\n"
    return pr_comment(body, when, login="shipmill-demo", association="NONE", bot=True)


def with_url(found: dict[str, Any], number: str) -> dict[str, Any]:
    return {**found, "url": url(number)}


# the hold-lift relay of the issue: an answer line in prose, which takes no option
HOLD_LIFTED = "Answered in the session: the queue reads 0 messages, so the hold is lifted"


@pytest.fixture
def work(tmp_path: Path) -> Path:
    return checkout(tmp_path, {"docs/product.md": DIRECTION, "REVIEW.md": REVIEW})


@pytest.mark.parametrize(
    ("later", "why"),
    [
        # the issue's case: the maintainer's `1`, then a relay naming another comment is skipped
        ((named_relay("1", at(12), QUESTION_ID), named_relay(HOLD_LIFTED, at(13), OTHER_ID)), None),
        ((pr_comment("1", at(12)), named_relay(HOLD_LIFTED, at(13), OTHER_ID)), None),
        ((named_relay("1", at(12), QUESTION_ID), named_relay("2", at(13), OTHER_ID)), None),
        # a relay naming the open question counts as the newest answer, as before
        ((named_relay("1", at(12), QUESTION_ID), named_relay(HOLD_LIFTED, at(13), QUESTION_ID)), [NOT_TAKEN]),
        ((pr_comment("1", at(12)), named_relay("2", at(13), QUESTION_ID)), [NOT_TAKEN]),
        # a relay without the line reads as before (option 1: it still shadows)
        ((named_relay("1", at(12), QUESTION_ID), named_relay(HOLD_LIFTED, at(13), None)), [NOT_TAKEN]),
        # a person's direct reply reads as D-89 says
        ((named_relay("1", at(12), QUESTION_ID), pr_comment("2", at(13))), [NOT_TAKEN]),
        # a relay naming another comment answers nothing on its own
        ((named_relay("1", at(12), OTHER_ID),), []),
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
    """the hidden line, before or after `Note:`, puts no relay out of its grammar (D-93)"""
    asked = with_url(pr_asked(), QUESTION_ID)
    for line in ("1", "1\n\nBasis: item\n\nNote: checked", f"1\n\n{names(QUESTION_ID)}\n\nNote: checked"):
        relayed = named_relay(line, at(12), None if names(QUESTION_ID) in line else QUESTION_ID)
        proc = protected(tmp_path, work, headed(files=("src/land.py",)), thread(asked, relayed))
        assert (proc.returncode, proc.stdout) == (0, MAIN_READY), proc.stdout + proc.stderr


def test_2625_a_question_whose_id_is_unread_reads_every_relay_as_before(tmp_path: Path, work: Path) -> None:
    """a thread read without the comments' url names no question: a relay counts as before"""
    later = (named_relay("1", at(12), QUESTION_ID), named_relay(HOLD_LIFTED, at(13), OTHER_ID))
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
    later = [named_relay("1", at(12), QUESTION_ID), named_relay(HOLD_LIFTED, at(13), OTHER_ID)]
    assert rt_.newest_answer_at(later, bots, {"romamo"}, QUESTION_ID) == (0, "1")
    assert rt_.newest_answer_at(later, bots, {"romamo"}, OTHER_ID) == (1, HOLD_LIFTED.split(": ", 1)[1])
    assert rt_.newest_answer_at(later, bots, {"romamo"}) == (1, HOLD_LIFTED.split(": ", 1)[1])  # as before
    assert rt_.answer_at(later[1:], bots, {"romamo"}, QUESTION_ID) is None


def test_2625_the_retro_counts_the_answer_the_gate_counts() -> None:
    """S-030-18: the first answer to a question, a relay naming another comment skipped as the gate skips it"""
    rt = gate.retro()
    question = {**retro_bot(retro_question(), ASKED), "url": url("5", "issues")}
    for named, recommended in (("6", 1), ("5", 0)):
        relayed = retro_bot(retro_relay(f"2\n\n{names(named)}"), after(1))
        threads = [{"kind": "issue", "number": 7, "comments": [question, relayed, retro_comment("1", after(2))]}]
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
        "Decision by `@amy`, relayed by Claude Code",
        "",
        "1. Take every recommendation",
        "",
        "Note: checked",
        "",
        names(QUESTION_ID),
    ]
    relay = gate.retro().parse_relay(marked(body))
    assert (relay.answer, relay.refused, relay.answers) == ("1. Take every recommendation", None, QUESTION_ID)
    # shipmill gh's relay hold (D-120) still reads it as a relay under its question
    comments = [(APP, "NONE", marked(QUESTION))]
    assert answer.answers(marked(body)) and not answer.unasked(marked(body), comments, lambda: APP)


def test_2625_decision_answer_without_the_questions_id_writes_no_line() -> None:
    request = Request(Kind.QUESTION, 7, "1", "amy")
    body = answer.compose(opened(""), request, APP, frozenset({"amy"}), frozenset).body
    assert body.splitlines() == ["Decision by `@amy`, relayed by Claude Code", "", "1. Take every recommendation"]


# status --item names the answer the merge gate counts

STATUS_BOT = "shipmill-app[bot]"


def status_relay(answer_line: str, question: str | None, number: str) -> dict[str, object]:
    hidden = "" if question is None else f"\n\n{names(question)}"
    body = f"Decision by `@octocat`\n\nAnswered in the session: {answer_line}{hidden}\n<!-- shipmill:agent -->\n"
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
    assert counted(asked, status_relay("1", "1", "2")) == url("2")
    assert counted(asked, status_relay("1", "1", "2"), status_relay("hold lifted", "8", "3")) == url("2")
    assert counted(asked, status_relay("1", "1", "2"), status_relay("hold lifted", None, "3")) == url("3")
    assert counted(asked, status_relay("1\n\nmore words", "1", "2")) is None  # not counted: format
    assert counted() is None  # no question


def test_2625_status_item_names_the_answer_the_gate_counts(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    root = repo_with_release(tmp_path / "repo")
    asked = {**wrote(SPEC_QUESTION, login="o"), "url": url("1")}
    reply = {**wrote("1"), "url": url("2")}
    fake = Fake(answer=spec_thread(asked, reply, files=[]))
    assert main(["--repo", str(root), "status", "--item", "9"], state=fake, login=host) == 0
    assert f"  answer:  the merge gate counts {url('2')}\n" in capsys.readouterr().out
