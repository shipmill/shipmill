"""Spec 160 part 3b-2c: a relayed answer and a decision note are one marker each, written by
their commands and read from that marker alone (S-160-24, S-160-31, S-160-32)"""

import ast
import datetime as dt
from pathlib import Path
from typing import Any

import pytest

from shipmill import answer, marker_text
from shipmill import question_family as qf
from shipmill.agent_marker import marked
from shipmill.answer import Comment, Item, Kind, Request
from shipmill.decision_label import _triage
from shipmill.domain.items import item_text
from shipmill.domain.measures import thread_answers
from shipmill.domain.measures.decision_tally import Talk, tally
from shipmill.domain.measures.retro_weeks import weeks
from shipmill.model import Kind as ItemKind
from shipmill.model import Labels, Marker
from shipmill.ops.decision_answer import Basis

from . import questions, source_tree
from .test_plans import POSTED as PLAN
from .test_pr_gate import load as load_pr_gate

ROOT = Path(__file__).resolve().parents[1]
BOT = "shipmill-demo[bot]"
MAINTAINERS = frozenset({"amy"})
REPO = "o/r"


def at(minute: int) -> str:
    return f"2026-11-20T10:{minute:02d}:00Z"


def item(labels: tuple[str, ...], body: str = "", comments: tuple[Comment, ...] = ()) -> Item:
    # #3067: the App opened it, so a plan's pair counts (D-62)
    return Item(7, ItemKind.ISSUE, True, Labels.of(labels), body, at(0), comments, "", REPO, BOT, "NONE")


def compose(found: Item, req: Request) -> str:
    return answer.compose(found, req, BOT, MAINTAINERS, lambda: frozenset({"G-1"})).body


def posted(found: Item, body: str) -> Item:
    return Item(
        found.number,
        found.kind,
        found.open,
        found.labels,
        found.body,
        found.created_at,
        (*found.comments, Comment(BOT, "NONE", marked(body), at(30))),
        found.title,
        found.repo,
        found.author,
        found.association,
    )


def keys(body: str) -> dict[str, str]:
    """The keys of the one relay marker that opens body, as its line spells them"""
    found = [m for m in marker_text.opening(marked(body), REPO) if isinstance(m, Marker)]
    relays = [m for m in found if m.kind == qf.RELAY_KIND]
    assert len(relays) == 1 and found[0].kind == qf.RELAY_KIND
    assert sum(line.startswith("<!-- shipmill:relay") for line in body.splitlines()) == 1
    return marker_text.spelled(relays[0])


def plan_request(verb: str, **flags: str) -> Request:
    return Request(Kind.PLAN, 7, verb, "amy", **flags)  # type: ignore[arg-type]


# proves: S-160-31
@pytest.mark.parametrize(
    ("req", "expected", "legacy", "read"),
    [
        (plan_request("accept"), {"answer": "accept"}, "accept", ("accept", None)),
        (
            plan_request("accept", only="W-1,W-3"),
            {"answer": "accept", "works": "W-1,W-3"},
            "accept W-1, W-3",
            ("accept", ("W-1", "W-3")),
        ),
        (
            plan_request("accept", excepted="W-2"),
            {"answer": "accept", "except": "W-2"},
            "accept except W-2",
            ("accept", ("W-1", "W-3", "W-4")),
        ),
        (
            plan_request("decline", reason="not this quarter"),
            {"answer": "decline", "reason": "not%20this%20quarter"},
            "decline: not this quarter",
            ("decline", "not this quarter"),
        ),
        (
            plan_request("hold", until="2026-12-15"),
            {"answer": "hold", "until": "2026-12-15"},
            "hold until 2026-12-15",
            ("hold", "2026-12-15"),
        ),
        (plan_request("hold", until="#12"), {"answer": "hold", "item": "#12"}, "hold until #12", ("hold", "#12")),
        (
            plan_request("hold", until="other/repo#5"),
            {"answer": "hold", "item": "other/repo#5"},
            "hold until other/repo#5",
            ("hold", "other/repo#5"),
        ),
        (
            plan_request("hold", until="release"),
            {"answer": "hold", "release": "yes"},
            "hold until release",
            ("hold", "release"),
        ),
        (
            plan_request("send-back", reason="split W-1 in two"),
            {"answer": "edit", "reason": "split%20W-1%20in%20two"},
            "split W-1 in two",
            ("edit", "split W-1 in two"),
        ),
    ],
)
def test_s160_31_a_plans_answer_is_one_relay_marker_intake_reads_as_before(
    req: Request, expected: dict[str, str], legacy: str, read: tuple[object, ...]
) -> None:
    found = item(("goal-plan",), PLAN)
    body = compose(found, req)
    assert keys(body) == {"by": "amy", **expected}  # a plan's relay names no question
    assert legacy not in body.splitlines() and "Decision by `@amy`, relayed by" not in body  # no answer line
    intake = answer._intake()
    node = posted(found, body).node()
    got = intake.plan_answer(node, BOT, answer.MARKER, MAINTAINERS)
    first = item_text.first_line(got.body)
    assert first == legacy  # the line the legacy relay carried, so the state, until and reason are the same
    if got.kind == "accept":
        kept = intake.accept_of(got, ("W-1", "W-2", "W-3", "W-4")).kept
        assert (got.kind, None if req.only is None and req.excepted is None else kept) == read
    elif got.kind == "hold":
        assert (got.kind, intake.read_hold(got).until) == read
    elif got.kind == "decline":
        assert (got.kind, got.reason) == read
    else:
        assert (got.kind, first) == read


# proves: S-160-31
@pytest.mark.parametrize(
    ("verb", "reason", "expected"),
    [
        ("continue", None, {"answer": "continue"}),
        ("hold", None, {"answer": "hold"}),
        ("stop", "the cost outgrew it", {"answer": "stop", "reason": "the%20cost%20outgrew%20it"}),
    ],
)
def test_s160_31_a_project_answer_is_one_relay_marker(verb: str, reason: str | None, expected: dict[str, str]) -> None:
    found = item(("project",))
    req = Request(Kind.PROJECT, 7, verb, "amy", reason=reason)
    body = compose(found, req)
    assert keys(body) == {"by": "amy", **expected}
    intake = answer._intake()
    assert intake.stop_reason(posted(found, body).node(), BOT, answer.MARKER, MAINTAINERS) == reason


# proves: S-160-31
@pytest.mark.parametrize(
    ("goal", "expected", "named"),
    [("G-1", {"answer": "accept", "goal": "G-1"}, "G-1"), ("new", {"answer": "accept", "new_goal": "yes"}, "new")],
)
def test_s160_31_an_opportunity_accept_is_one_relay_marker(goal: str, expected: dict[str, str], named: str) -> None:
    found = item(("opportunity", "planned"))
    body = compose(found, Request(Kind.OPPORTUNITY, 7, "accept", "amy", goal=goal))
    assert keys(body) == {"by": "amy", **expected}
    intake = answer._intake()
    goal_read = intake.accept_goal(posted(found, body).node(), answer.MARKER, BOT, MAINTAINERS)
    assert goal_read == (intake.NEW_GOAL if named == "new" else named)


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
    pg = load_pr_gate()
    bots = frozenset({BOT})
    reply = {"author": {"login": BOT}, "body": marked(qf.relay_pair(REPO, by="amy", **relay) + "\n\n1. Land it")}
    said = thread_answers.relayed_answer(reply, bots, {"amy"})
    assert (said or None) == answer_
    assert pg.retro().relay_refused(reply, bots) == refusal
    assert pg.takes_recommended_reply(said or "") is (answer_ == "1")
    # a legacy relay is prose no reader reads: no answer, no refusal
    legacy = {"author": {"login": BOT}, "body": marked("Decision by `@amy`, relayed by Claude Code\n\n1. Land it")}
    assert (thread_answers.relayed_answer(legacy, bots, {"amy"}), pg.retro().relay_refused(legacy, bots)) == (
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
    found = [m for m in marker_text.opening(body, qf.REPO) if isinstance(m, Marker)]
    assert found[0].kind == qf.NOTE_KIND
    assert marker_text.spelled(found[0]) == {
        "by": questions.MAINTAINER,
        "choice": "keep%20the%20flags",
        "until": "the%201.0%20release",
    }
    assert body.splitlines()[0] == f"Decision note by `@{questions.MAINTAINER}`: keep the flags, until the 1.0 release."
    ts = _triage()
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
    decided = ts.decided_note(node, questions.BOT)
    assert decided == {
        "by": questions.MAINTAINER,
        "choice": "keep the flags",
        "until": "the 1.0 release",
        "at": "2026-11-20T10:30:00Z",
    }
    # the legacy note is prose no reader reads
    legacy = marked("<!-- shipmill:decision-note -->\nDecided by `@amy`, recorded by shipmill\n\nChoice: keep it")
    assert ts.decision_note(legacy) is None


def _bot(body: str, minute: int, cid: int) -> dict[str, Any]:
    return {
        "body": body,
        "createdAt": f"2026-10-01T10:{minute:02d}:00Z",
        "authorAssociation": "NONE",
        "author": {"__typename": "Bot", "login": BOT},
        "url": f"https://github.com/o/r/issues/1#issuecomment-{cid}",
    }


def _relay(**keys: Any) -> str:
    return marked(qf.relay_pair(REPO, by="amy", **keys) + "\n\nRelayed by Claude Code.")


# proves: S-160-32
def test_s160_32_the_retros_counts_take_a_relays_option() -> None:
    def asked(answer_: str | None = None) -> str:
        extra = {} if answer_ is None else {"answer": answer_}
        return marked(f"{qf.pair(qf.QUESTION_KIND, zone='scope', to='amy', **extra)}\n@amy Decision needed: x")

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
