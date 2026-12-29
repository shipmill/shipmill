"""Spec 160 part 3b-2c: a relayed answer and a decision note are one marker each, written by
their commands and read from that marker alone (S-160-24, S-160-31, S-160-32)"""

import ast
import datetime as dt
from pathlib import Path
from typing import Any

import pytest

from shipmill.domain.items import answers, triage_text
from shipmill.domain.marks import codec, question_family
from shipmill.domain.marks.agent_marker import marked
from shipmill.domain.marks.codec import Marker
from shipmill.domain.measures.decision_tally import Talk, tally
from shipmill.domain.measures.retro_weeks import weeks
from shipmill.domain.measures.thread_answers import relay_refused
from shipmill.ops.decision_answer import Basis

from . import questions, source_tree, threads

ROOT = Path(__file__).resolve().parents[1]
BOT = "shipmill-demo[bot]"
MAINTAINERS = frozenset({"amy"})
REPO = "o/r"


def at(minute: int) -> str:
    return f"2026-11-20T10:{minute:02d}:00Z"


def keys(body: str) -> dict[str, str]:
    """The keys of the one relay marker that opens body, as its line spells them"""
    found = [m for m in codec.opening(marked(body), REPO) if isinstance(m, Marker)]
    relays = [m for m in found if m.kind == question_family.RELAY_KIND]
    assert len(relays) == 1 and found[0].kind == question_family.RELAY_KIND
    assert sum(line.startswith("<!-- shipmill:relay") for line in body.splitlines()) == 1
    return codec.spelled(relays[0])


# proves: S-160-31
def test_s160_31_a_questions_relay_names_the_question_only_when_it_was_read() -> None:
    named = questions.relay(2, basis=Basis.ROUND, question_id="3141592653")
    assert keys(named) == {"by": questions.MAINTAINER, "question": "3141592653", "option": "2", "basis": "round"}
    assert keys(questions.relay(own="only h2")) == {"by": questions.MAINTAINER, "own": "yes"}
    assert "question" not in keys(questions.relay(1))


# proves: S-160-24
@pytest.mark.parametrize(
    ("relay", "answer_", "refusal"),
    [
        ({"option": 1}, "1", None),
        ({"option": 2}, "2", None),
        ({"own": True}, None, None),
        ({"own": True, "veto": True}, None, None),
        ({"option": 1, "refused": "format"}, None, "format"),
        ({"option": 1, "refused": "zone"}, None, "zone"),
    ],
)
def test_s160_24_pr_gates_answer_and_refusal_come_from_the_relay_marker(
    relay: dict[str, Any], answer_: str | None, refusal: str | None
) -> None:
    bots = frozenset({BOT})
    reply = {
        "author": {"login": BOT},
        "body": marked(question_family.relay_pair(REPO, by="amy", **relay) + "\n\n1. Land it"),
    }
    said = threads.answer_to(reply, bots, {"amy"})
    assert (said or None) == answer_
    assert relay_refused(reply, bots) == refusal
    assert answers.takes(said or "") is (answer_ == "1")
    # a legacy relay is prose no reader reads: no answer, no refusal
    legacy = {"author": {"login": BOT}, "body": marked("Decision by `@amy`, relayed by Claude Code\n\n1. Land it")}
    assert (threads.answer_to(legacy, bots, {"amy"}), relay_refused(legacy, bots)) == (
        None,
        None,
    )


def _calls(tree: ast.AST, name: str) -> list[int]:
    found = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            func = node.func
            called = func.attr if isinstance(func, ast.Attribute) else func.id if isinstance(func, ast.Name) else ""
            if called == name:
                found.append(node.lineno)
    return found


# proves: S-160-24
def test_s160_24_parse_relay_and_the_legacy_note_reader_have_no_caller_in_the_package() -> None:
    callers = {}
    for path in source_tree.files():
        tree = source_tree.tree(path)
        for name in ("parse_relay", "relay_refusal", "legacy_decision_note"):
            lines = _calls(tree, name)
            if lines:
                callers[f"{path.relative_to(ROOT)}:{name}"] = lines
    assert callers == {}


# proves: S-160-32
def test_s160_32_decision_note_writes_its_marker_and_triage_reads_its_decided() -> None:
    body = questions.note("keep the flags", until="the 1.0 release")
    found = [m for m in codec.opening(body, question_family.REPO) if isinstance(m, Marker)]
    assert found[0].kind == question_family.NOTE_KIND
    assert codec.spelled(found[0]) == {
        "by": questions.MAINTAINER,
        "choice": "keep%20the%20flags",
        "until": "the%201.0%20release",
    }
    assert body.splitlines()[0] == f"Decision note by `@{questions.MAINTAINER}`: keep the flags, until the 1.0 release."
    node = {
        "comments": {
            "nodes": [
                {
                    "author": {"login": questions.BOT},
                    "authorAssociation": "NONE",
                    "body": body,
                    "createdAt": "2026-11-20T10:30:00Z",
                }
            ]
        }
    }
    decided = triage_text.decided_note(node, questions.BOT)
    assert decided == {
        "by": questions.MAINTAINER,
        "choice": "keep the flags",
        "until": "the 1.0 release",
        "at": "2026-11-20T10:30:00Z",
    }
    # the legacy note is prose no reader reads
    legacy = marked("<!-- shipmill:decision-note -->\nDecided by `@amy`, recorded by shipmill\n\nChoice: keep it")
    assert triage_text.decision_note(legacy) is None


def _bot(body: str, minute: int, cid: int) -> dict[str, Any]:
    return {
        "body": body,
        "createdAt": f"2026-10-01T10:{minute:02d}:00Z",
        "authorAssociation": "NONE",
        "author": {"__typename": "Bot", "login": BOT},
        "url": f"https://github.com/o/r/issues/1#issuecomment-{cid}",
    }


def _relay(**keys: Any) -> str:
    return marked(question_family.relay_pair(REPO, by="amy", **keys) + "\n\nRelayed by Claude Code.")


# proves: S-160-32
def test_s160_32_the_retros_counts_take_a_relays_option() -> None:
    def asked(answer_: str | None = None) -> str:
        extra = {} if answer_ is None else {"answer": answer_}
        question = question_family.pair(question_family.QUESTION_KIND, zone="scope", to="amy", **extra)
        return marked(f"{question}\n@amy Decision needed: x")

    threads = [
        Talk("issue", 1, [_bot(asked(), 0, 1), _bot(_relay(question="1", option=1), 1, 2)]),
        Talk("issue", 2, [_bot(asked(), 0, 3), _bot(_relay(question="3", option=2), 1, 4)]),
        Talk("issue", 3, [_bot(asked(), 0, 5), _bot(_relay(question="5", own=True), 1, 6)]),
        Talk("issue", 4, [_bot(asked("recommended"), 0, 7)]),
        Talk("issue", 5, [_bot(asked(), 0, 8)]),  # unanswered
    ]
    end = dt.datetime(2026, 10, 4, tzinfo=dt.UTC)
    [zones] = tally(threads, weeks(end, 7, 1), ["scope"], frozenset({BOT}), MAINTAINERS).zones
    row = zones["scope"].asked
    # option 1 and the stated answer=recommended take the recommended option; 4 of 5 are answered
    assert (row.asks, row.answered, row.recommended) == (5, 4, 2)


# proves: S-160-32
def test_s160_32_no_writer_or_skill_edits_a_questions_marker_after_posting_it() -> None:
    text = (ROOT / "skills" / "github-issue-triage" / "references" / "needs-decision.md").read_text(encoding="utf-8")
    assert "answer=recommended" not in text and "answer=other" not in text
