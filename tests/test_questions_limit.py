"""Spec 120: with [agents] questions set, a gate whose repo has that many items waiting on the
maintainer's answer starts no build work, goes on triaging and landing, and says on its line
what the limit holds and how many answers free it; without the key nothing changes"""

import dataclasses
from pathlib import Path
from typing import Any

import pytest

from shipmill.domain.gate.walk_records import Questions
from shipmill.domain.items.item import MergeState
from shipmill.ops.status_report import Facts, Issue, Pull, QuestionsRoom, Row, questions_room, report

from .prompt_text import prompt
from .status_said import notices
from .test_gate_walk import NEW, NOW, REPO
from .test_status_picture import AGENTS, GATE, facts

ROOT = Path(__file__).resolve().parents[1]
HELD = "the questions limit holds build work"


# -- the line


@pytest.mark.parametrize(
    ("limit", "waiting", "held", "said"),
    [
        (1, (8,), (), f"{HELD}: 1 waits on your answer, the limit is 1 ([agents] questions), 1 answer frees it"),
        (2, (3, 8, 9, 12), (7, 10), f"{HELD} on #7 #10: 4 wait on your answer, the limit is 2 ([agents] questions),"),
    ],
)
def test_s120_4_the_line_counts_what_waits_and_names_the_held_issues(
    limit: int, waiting: tuple[int, ...], held: tuple[int, ...], said: str
) -> None:
    line = Questions(limit, waiting, held).line()
    assert line.startswith(said)
    assert line.endswith(f"{len(waiting) - limit + 1} answer{'s free' if len(waiting) > limit else ' frees'} it")


def test_s120_4_a_limit_that_is_not_reached_is_no_questions_limit() -> None:
    with pytest.raises(ValueError, match="a questions limit of 3 is not reached by 2 waiting"):
        Questions(3, (8, 12))


# -- without the key


def test_s120_5_without_the_key_status_is_as_it_was() -> None:
    found = facts(Row("NEEDS_DECISION", REPO, "#8 #12", False, named=(8, 12)), issues=[Issue(8, "NEEDS_DECISION")])
    assert questions_room(found) is None
    assert notices(report(found)) == []


# -- the session's prompt


def test_s120_8_the_prompt_line_follows_the_autonomy_line_and_counts_one_item() -> None:
    told = prompt("/t", REPO, [NEW], NOW, questions=Questions(1, (8,)))
    last = told.splitlines()[-1]
    assert last.startswith("Questions limit: 1 item waits on the maintainer's answer, at the limit of 1 ")
    assert told.splitlines()[-3].startswith("Autonomy: ")
    assert "Questions limit" not in prompt("/t", REPO, [NEW], NOW)


# -- status and queue


def limited(questions: int, *rows: Row, **changes: Any) -> Facts:
    gate = dataclasses.replace(GATE, agents=dataclasses.replace(AGENTS, questions=questions))
    return facts(*rows, gate=gate, **changes)


def test_s120_9_status_shows_the_limit_against_what_waits() -> None:
    row = Row("NEEDS_DECISION", REPO, "#8 #12", False, named=(8, 12))
    waiting = {"issues": [Issue(8, "NEEDS_DECISION")], "pulls": [Pull(12, False, MergeState.CLEAN, "main")]}
    reached = limited(2, row, **waiting)
    assert notices(report(reached)) == [
        "2 wait on your answer, the limit is 2: the gate starts no build work until 1 is answered"
    ]
    below = limited(3, row, **waiting)  # below it nothing is held, so nothing is said beside the questions
    assert (questions_room(below), notices(report(below))) == (QuestionsRoom(3, 2), [])
    assert [report(f).waits_on_you.by_action for f in (reached, below)] == [{"answer": 2}, {"answer": 2}]
    none = limited(1)
    assert (questions_room(none), notices(report(none))) == (QuestionsRoom(1, 0), [])


def test_s120_9_the_room_counts_answers_to_get_under_the_limit() -> None:
    assert (QuestionsRoom(2, 5).free, QuestionsRoom(2, 2).free, QuestionsRoom(2, 1).free) == (4, 1, 0)
    assert QuestionsRoom(2, 5).text() == (
        "5 wait on your answer, the limit is 2: the gate starts no build work until 4 are answered"
    )
    assert QuestionsRoom(1, 1).text() == (
        "1 waits on your answer, the limit is 1: the gate starts no build work until 1 is answered"
    )


# -- the docs and the skills


@pytest.mark.parametrize(
    "path",
    [
        "docs/release-lanes.md",
        "docs/flow.md",
        "skills/shipmill-setup/SKILL.md",
        "skills/github-issue-triage/SKILL.md",
        "skills/github-ship-watch/SKILL.md",
    ],
)
def test_s120_11_the_docs_and_the_skills_name_the_key(path: str) -> None:
    text = " ".join((ROOT / path).read_text(encoding="utf-8").split())
    assert "`[agents] questions" in text or "questions = 10" in text
    assert "spec 120" in text


def test_s120_11_the_triage_skill_tells_a_session_to_follow_the_prompts_line() -> None:
    text = " ".join((ROOT / "skills/github-issue-triage/SKILL.md").read_text(encoding="utf-8").split())
    assert "`Questions limit:`" in text and "dispatch no implementer" in text
