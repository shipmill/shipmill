"""`goal-plan answer`'s own rules; `test_relay_commands` holds what it shares with every relay"""

import datetime as dt
import re
from pathlib import Path
from typing import Any

import pytest

from shipmill import marker_text, question_family
from shipmill.domain.items import item_text, plan_answers
from shipmill.model import Marker
from shipmill.state import intake

from . import questions
from .test_plans import POSTED as PLAN
from .write_world import BOT, REPO, World, comment

ANSWER = ("goal-plan", "answer", "7")
BY = ("--by", "amy")
MAINTAINERS = frozenset({"amy"})
MARKER = "Triage:"
WORK = ("W-1", "W-2", "W-3", "W-4")


def plan(tmp_path: Path, **kw: Any) -> World:
    return World.at(tmp_path, **{"labels": ("goal-plan",), "body": PLAN, **kw})


def keys(body: str) -> dict[str, str]:
    """The keys of the relay marker that opens body, as its line spells them"""
    [relay] = [m for m in marker_text.opening(body, REPO) if isinstance(m, Marker)]
    assert relay.kind == question_family.RELAY_KIND
    return marker_text.spelled(relay)


# proves: S-171-26, S-107-4, S-160-31
@pytest.mark.parametrize(
    ("given", "expected", "line", "read"),
    [
        (("accept",), {"answer": "accept"}, "accept", WORK),
        (
            ("accept", "--only", "W-1,W-3"),
            {"answer": "accept", "works": "W-1,W-3"},
            "accept W-1, W-3",
            ("W-1", "W-3"),
        ),
        (
            ("accept", "--except", "w-2"),
            {"answer": "accept", "except": "W-2"},
            "accept except W-2",
            ("W-1", "W-3", "W-4"),
        ),
        (
            ("decline", "--reason", "not this quarter"),
            {"answer": "decline", "reason": "not%20this%20quarter"},
            "decline: not this quarter",
            "not this quarter",
        ),
        (
            ("hold", "--until", "2026-12-15"),
            {"answer": "hold", "until": "2026-12-15"},
            "hold until 2026-12-15",
            "2026-12-15",
        ),
        (("hold", "--until", "#12"), {"answer": "hold", "item": "#12"}, "hold until #12", "#12"),
        (
            ("hold", "--until", "other/repo#5"),
            {"answer": "hold", "item": "other/repo#5"},
            "hold until other/repo#5",
            "other/repo#5",
        ),
        (("hold", "--until", "Release"), {"answer": "hold", "release": "yes"}, "hold until release", "release"),
        (
            ("send-back", "--reason", "split W-1 in two"),
            {"answer": "edit", "reason": "split%20W-1%20in%20two"},
            "split W-1 in two",
            None,
        ),
        # F-2 (#2960): a send-back is answer=edit, whatever word its reason starts with
        (("send-back", "--reason", "Hold until May"), {"answer": "edit", "reason": "Hold%20until%20May"}, None, None),
        (("send-back", "--reason", "ACCEPT."), {"answer": "edit", "reason": "ACCEPT."}, None, None),
    ],
)
def test_s107_4_an_answer_is_one_marker_that_intake_reads(
    tmp_path: Path, given: tuple[str, ...], expected: dict[str, str], line: str | None, read: object
) -> None:
    world = plan(tmp_path)
    done = world.run(*ANSWER, *given, *BY)
    assert (done.code, done.json["command"], done.json["label_removed"]) == (0, "goal-plan answer", False)
    assert keys(world.bodies[-1]) == {"by": "amy", **expected}
    found = intake.plan_answer(world.node(), BOT, MARKER, MAINTAINERS)
    assert found is not None and found.kind == expected["answer"]
    assert line is None or item_text.first_line(found.body) == line
    match found.kind:
        case "accept":
            accepted = plan_answers.accept_of(found, WORK)
            assert not isinstance(accepted, str) and accepted.kept == read
        case "hold":
            hold = plan_answers.read_hold(found)
            assert hold is not None and hold.until == read
        case "decline":
            assert found.reason == read


def test_s107_4_a_held_plan_reads_held_with_its_wake_condition(tmp_path: Path) -> None:
    world = plan(tmp_path)
    assert world.run(*ANSWER, "hold", "--until", "2027-01-15", *BY).code == 0
    node = world.node()
    found = intake.plan_answer(node, BOT, MARKER, MAINTAINERS)
    assert found is not None
    hold = plan_answers.read_hold(found)
    assert hold is not None and hold.date == dt.date(2027, 1, 15)
    state, note, held = plan_answers.held_row(node, found, BOT, lambda _: plan_answers.HoldMet(None))
    assert (state, note, held) == ("PLAN_HELD", "until 2027-01-15", ("2027-01-15", None))


# proves: S-107-3, S-107-5, S-107-8, S-171-2
@pytest.mark.parametrize(
    ("kw", "given", "codes", "said"),
    [
        ({}, ("accept", "--only", "W-9"), ["UNCLEAR_ANSWER"], "W-9 is not in the plan"),
        ({}, ("accept", "--only", "W-1,W-1"), ["UNCLEAR_ANSWER"], "named twice"),
        ({}, ("accept", "--only", ","), ["UNCLEAR_ANSWER"], "names no item"),
        ({}, ("accept", "--except", "W-1,W-2,W-3,W-4"), ["UNCLEAR_ANSWER"], "drops every item"),
        ({}, ("accept", "--only", "W-1", "--except", "W-2"), ["BAD_ARGUMENTS"], "--only or --except, not both"),
        ({}, ("accept", "--until", "release"), ["BAD_ARGUMENTS"], "takes no --until"),
        ({}, ("hold",), ["BAD_ARGUMENTS"], "needs --until"),
        ({}, ("hold", "--until", "next week"), ["UNCLEAR_ANSWER"], "not one wake condition"),
        ({}, ("hold", "--until", "2026-02-30"), ["UNCLEAR_ANSWER"], "not one wake condition"),
        ({}, ("decline",), ["BAD_ARGUMENTS"], "needs --reason"),
        ({}, ("decline", "--reason", "a\nb"), ["BAD_ARGUMENTS"], "several lines"),
        ({}, ("send-back",), ["BAD_ARGUMENTS"], "needs --reason"),
        ({"state": "closed"}, ("accept",), ["ITEM_CLOSED"], "is closed"),
        ({"body": "no plan"}, ("accept",), ["UNCLEAR_ANSWER"], "no plan of shipmill's own"),
        ({"labels": ("project",), "body": ""}, ("decline",), ["NOT_THIS_KIND", "BAD_ARGUMENTS"], "`goal-plan`"),
    ],
)
def test_s107_5_an_answer_the_plans_reader_wouldnt_count_is_refused(
    tmp_path: Path, kw: dict[str, Any], given: tuple[str, ...], codes: list[str], said: str
) -> None:
    world = plan(tmp_path, **kw)
    done = world.run(*ANSWER, *given, *BY)
    assert (done.code, done.codes, world.steps) == (2, codes, [])
    assert said in " ".join(refusal["message"] for refusal in done.json["refusals"])


# proves: S-160-6
def test_3067_a_plan_pair_a_person_typed_is_no_plan_to_accept(tmp_path: Path) -> None:
    world = plan(tmp_path)
    world.item["issue"] |= {"user": {"login": "amy", "type": "User"}, "author_association": "OWNER"}
    done = world.run(*ANSWER, "accept", *BY)
    assert (done.codes, world.steps) == (["UNCLEAR_ANSWER"], [])


def test_2960_a_decided_or_withdrawn_comment_by_the_host_is_no_plan_answer(tmp_path: Path) -> None:
    until = dt.datetime(2026, 11, 21, tzinfo=dt.UTC)
    for body in (questions.decided("scope", until, to="amy"), questions.withdrawn()):
        world = plan(tmp_path / str(len(body)), comments=(comment(12, "amy", body, association="OWNER"),))
        assert intake.plan_answer(world.node(), None, MARKER, MAINTAINERS) is None


# -- #3226: what an answer repeats ------------------------------------------------------------


def note(id_: int, choice: str, at: str) -> dict[str, Any]:
    return comment(id_, BOT, questions.note(choice, by="amy"), at)


# proves: S-171-26
def test_3226_a_plan_answer_is_written_even_when_a_note_says_the_same(tmp_path: Path) -> None:
    world = plan(tmp_path, comments=(note(11, "hold until 2027-01-15", "2026-12-20T10:03:00Z"),))
    done = world.run(*ANSWER, "hold", "--until", "2027-01-15", *BY)
    assert (done.code, done.json["already"], len(world.steps)) == (0, False, 1)  # a note moves no plan
    later = world.run("decision", "note", "7", "--text", "hold until 2027-01-15", *BY)
    assert (later.json["already"], later.json["comment"]) == (True, done.json["comment"])
    assert len(world.steps) == 1  # and a later note of the same choice is the one skipped


def test_3226_the_same_answer_after_a_new_word_on_the_plan_is_written_anew(tmp_path: Path) -> None:
    world = plan(tmp_path)
    hold = (*ANSWER, "hold", "--until", "2027-01-15", *BY)
    assert world.run(*hold).code == 0
    assert world.run(*ANSWER, "accept", *BY).code == 0
    assert not world.run(*hold).json["already"]
    world.item["comments"].append(comment(13, "amy", "Wait, let me think", "2026-12-24T12:01:00Z", "OWNER"))
    assert not world.run(*hold).json["already"]
    assert len(world.steps) == 4


def test_3226_an_accept_covers_the_body_it_was_given_on(tmp_path: Path) -> None:
    world = plan(tmp_path)
    accept = (*ANSWER, "accept", *BY)
    assert world.run(*accept).code == 0
    assert world.run(*accept).json["already"]
    world.item["edited"] = "2026-12-24T12:30:00Z"
    assert not world.run(*accept).json["already"]


# proves: S-107-11
@pytest.mark.parametrize(
    "doc",
    [
        "skills/github-issue-triage/references/needs-decision.md",
        "skills/product-intake/references/plan.md",
        "skills/product-intake/SKILL.md",
        "docs/flow.md",
    ],
)
def test_s107_11_the_protocols_name_the_command(doc: str) -> None:
    root = Path(__file__).resolve().parents[1]
    assert re.search(r"shipmill(?:==[0-9.]+)? (?:decision|goal-plan) answer", (root / doc).read_text(encoding="utf-8"))
