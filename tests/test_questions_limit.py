"""Spec 120: with [agents] questions set, a gate whose repo has that many items waiting on the
maintainer's answer starts no build work, goes on triaging and landing, and says on its line
what the limit holds and how many answers free it; without the key nothing changes"""

import dataclasses
import datetime as dt
import json
from pathlib import Path
from typing import Any

import pytest

from shipmill.agents import Mode
from shipmill.autonomy import Autonomy
from shipmill.errors import ReleaseError
from shipmill.findings import Finding
from shipmill.gate import Action, prompt, state_dir, tick_record
from shipmill.gitrepo import Git
from shipmill.queue import queue
from shipmill.status import Facts, Issue, Pull, QuestionsRoom, Row, questions_room
from shipmill.walk import CURSOR_OVERLAP, HANDED, QUESTIONS, Hand, Handed, Questions

from .test_gate import FakeClaude, checkout
from .test_gate_precheck import Forge, at
from .test_gate_precheck import tick as prechecked
from .test_gate_walk import DECIDED, LATER, NEEDS_PR, NEW, NOW, PRS, REPO, Source, cfg, tick
from .test_status_item import NONE
from .test_status_picture import AGENTS, GATE, facts, lines

__all__ = ["checkout"]  # the fixture, imported for the tests below

ROOT = Path(__file__).resolve().parents[1]
WAITING = Finding("NEEDS_DECISION", REPO, "#8 #12", False, (), "answer")  # an issue and a pull request
UNBLOCKED = Finding("ISSUES", REPO, "UNBLOCKED #10", True, (), "triage")
URGENT = Finding("ISSUES", REPO, "NEEDS_PR #11", True, (), "triage", True)  # an expedite outcome's issue
HELD = "the questions limit holds build work"
SAID = "2 wait on your answer, the limit is 2 ([agents] questions), 1 answer frees it"
STARTED = "start held: #7 (questions)"  # S-130-14: the build row the limit holds, after its text
CURSORED = (NOW - CURSOR_OVERLAP).isoformat(timespec="minutes")


def stored(git: Git) -> dict[str, Any] | None:
    path = state_dir(git) / QUESTIONS
    if not path.is_file():
        return None
    found: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    return found


def launched(claude: FakeClaude) -> str:
    [(_, text)] = claude.launched
    return text


# -- the walk


def test_s120_2_at_the_limit_the_walk_hands_no_build_row(checkout: Git) -> None:
    source = Source({4: [WAITING], 6: [NEEDS_PR, UNBLOCKED]})
    decision = tick(checkout, source, agents=cfg(questions=2))
    assert decision.action is Action.QUIET
    assert decision.questions == Questions(2, (8, 12), (7, 10))
    assert "tier 6" in source.reads  # the walk went on past the waiting tier


def test_s120_2_an_expedite_build_row_is_held_too(checkout: Git) -> None:
    decision = tick(checkout, Source({4: [WAITING], 6: [URGENT]}), agents=cfg(questions=1))
    assert (decision.action, decision.questions) == (Action.QUIET, Questions(1, (8, 12), (11,)))


def test_s120_2_below_the_limit_a_build_row_is_handed_as_before(checkout: Git) -> None:
    decision = tick(checkout, Source({4: [WAITING], 6: [NEEDS_PR]}), agents=cfg(questions=3))
    assert (decision.action, decision.work, decision.questions) == (Action.LAUNCH, (NEEDS_PR,), None)


def test_s120_2_a_held_build_row_is_not_recorded_as_handed(checkout: Git) -> None:
    source = Source({4: [WAITING], 6: [NEEDS_PR]})
    tick(checkout, source, agents=cfg(questions=2))
    source.tiers[4] = []  # both questions were answered
    source.signature = "moved"
    decision = tick(checkout, source, LATER, agents=cfg(questions=2))
    assert (decision.action, decision.work) == (Action.LAUNCH, (NEEDS_PR,))


def test_s120_2_a_held_subjects_due_idle_hand_is_no_change_on_every_tick(checkout: Git) -> None:
    """A held build row's idle hand, due after idle_days (spec 092), would be handed, and the
    limit holds it: its hand drops, as a claimed subject's does, so the ticks at the limit
    read no tier for it, and the subject is handed once the questions are answered"""
    at = NOW - dt.timedelta(days=4)
    Handed({"ISSUES NEEDS_PR #7": Hand("s0", at, idle=True)}).save(state_dir(checkout) / HANDED)
    source = Source({4: [WAITING], 6: [NEEDS_PR]}, signature="same", issued={7: at - dt.timedelta(hours=1)})
    agents = cfg(questions=2, sweep_hours=48)
    assert tick(checkout, source, agents=agents).questions == Questions(2, (8, 12), (7,))
    source.reads.clear()
    again = tick(checkout, source, LATER, agents=agents)
    assert source.reads == ["changes"]  # no walk: the due hand is no change while the limit holds it
    assert again.reason == f"no change since {CURSORED}; {HELD} on #7: {SAID}"
    source.tiers[4] = []  # both questions were answered
    source.signature = "moved"
    freed = tick(checkout, source, LATER + dt.timedelta(minutes=15), agents=agents)
    assert (freed.action, freed.work) == (Action.LAUNCH, (NEEDS_PR,))


def test_s120_2_a_held_subjects_idle_hand_not_yet_due_keeps_its_mark(checkout: Git) -> None:
    at = NOW - dt.timedelta(days=2)
    Handed({"ISSUES NEEDS_PR #7": Hand("s0", at, idle=True)}).save(state_dir(checkout) / HANDED)
    source = Source({4: [WAITING], 6: [NEEDS_PR]}, issued={7: at - dt.timedelta(hours=1)})
    tick(checkout, source, agents=cfg(questions=2, sweep_hours=48))
    kept = json.loads((state_dir(checkout) / HANDED).read_text(encoding="utf-8"))
    assert kept == {"ISSUES NEEDS_PR #7": {"session": "s0", "at": at.isoformat(), "idle": True}}


@pytest.mark.parametrize(
    ("tiers", "handed", "land"),
    [
        ({3: [PRS], 4: [WAITING], 6: [NEEDS_PR]}, PRS, Autonomy.ACT),  # landing
        ({4: [WAITING, DECIDED], 6: [NEEDS_PR]}, DECIDED, Autonomy.PROPOSE),  # taking up an answer
        ({4: [WAITING], 6: [NEEDS_PR, NEW]}, NEW, Autonomy.PROPOSE),  # triage
    ],
)
def test_s120_3_at_the_limit_landing_answers_and_triage_go_on(
    checkout: Git, tiers: dict[int, list[Finding]], handed: Finding, land: Autonomy
) -> None:
    decision = tick(checkout, Source(tiers), agents=cfg(land=land, questions=2))
    assert (decision.action, decision.work) == (Action.LAUNCH, (handed,))


# -- the line


def test_s120_4_the_quiet_line_says_what_the_limit_holds_and_how_many_answers_free_it(checkout: Git) -> None:
    decision = tick(checkout, Source({4: [WAITING], 6: [NEEDS_PR]}), agents=cfg(questions=2))
    assert decision.reason == f"nothing needs an agent; read tiers 1-7; {HELD} on #7: {SAID}; {STARTED}"


def test_s120_4_a_launch_at_the_limit_says_it_too(checkout: Git) -> None:
    decision = tick(checkout, Source({4: [WAITING], 6: [NEEDS_PR, NEW]}), agents=cfg(questions=2))
    said = f"read tiers 1-6; {HELD} on #7: {SAID}; {STARTED}"
    assert decision.reason == f"ISSUES NEW {REPO} needs an agent (tier 6); {said}"


def test_s120_4_an_unchanged_tick_at_the_limit_says_it_too(checkout: Git) -> None:
    source = Source({4: [WAITING], 6: [NEEDS_PR, NEW]})
    tick(checkout, source, agents=cfg(questions=2))
    decision = tick(checkout, source, LATER, agents=cfg(questions=2), walk_now=True)
    assert decision.action is Action.UNCHANGED
    assert decision.reason.endswith(f"; read tiers 1-7; {HELD} on #7: {SAID}; {STARTED}")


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


def test_s120_5_without_the_key_the_tick_is_as_it_was(checkout: Git) -> None:
    claude = FakeClaude()
    decision = tick(checkout, Source({4: [WAITING], 6: [NEEDS_PR]}), claude=claude)
    assert (decision.action, decision.work, decision.questions) == (Action.LAUNCH, (NEEDS_PR,), None)
    assert decision.reason == f"ISSUES NEEDS_PR {REPO} needs an agent (tier 6); read tiers 1-6"
    assert "questions" not in tick_record(decision, None, (), (), False)
    assert stored(checkout) is None
    assert "Questions limit" not in launched(claude)


def test_s120_5_without_the_key_status_and_queue_are_as_they_were() -> None:
    found = facts(Row("NEEDS_DECISION", REPO, "#8 #12", False), issues=[Issue(8, "NEEDS_DECISION")])
    assert questions_room(found) is None
    assert not [line for line in lines(found) if line.startswith("  questions")]
    listed = queue(found, lambda _: NONE, None)
    assert "questions" not in listed.record() and "questions:" not in listed.text()


# -- --json and questions.json


def test_s120_6_json_carries_the_limit_only_when_it_is_reached(checkout: Git) -> None:
    decision = tick(checkout, Source({4: [WAITING], 6: [NEEDS_PR]}), agents=cfg(questions=2))
    record = json.loads(json.dumps(tick_record(decision, None, (), (), False)))
    assert record["questions"] == {"limit": 2, "waiting": [8, 12], "held": [7], "free": 1}
    below = tick(checkout, Source({4: [WAITING]}), LATER, agents=cfg(questions=3), walk_now=True)
    assert "questions" not in tick_record(below, None, (), (), False)


def test_s120_7_a_tick_with_no_change_repeats_the_limit_the_last_walk_found(checkout: Git) -> None:
    source = Source({4: [WAITING], 6: [NEEDS_PR]}, signature="same")
    tick(checkout, source, agents=cfg(questions=2))
    assert stored(checkout) == {"limit": 2, "waiting": [8, 12], "held": [7], "free": 1}
    source.reads.clear()
    decision = tick(checkout, source, LATER, agents=cfg(questions=2))
    assert source.reads == ["changes"]  # no tier read: the line is the stored one
    assert (decision.action, decision.reason) == (Action.QUIET, f"no change since {CURSORED}; {HELD} on #7: {SAID}")
    assert decision.questions == Questions(2, (8, 12), (7,))


def test_s120_7_an_unchanged_pre_check_repeats_it_too(checkout: Git) -> None:
    source, forge = Source({4: [WAITING], 6: [NEEDS_PR]}), Forge()
    prechecked(checkout, source, forge, NOW, agents=cfg(questions=2))
    source.reads.clear()
    decision = prechecked(checkout, source, forge, at(5), agents=cfg(questions=2))
    assert source.reads == []
    assert decision.reason == f"no change since {CURSORED}; pre-check unchanged; {HELD} on #7: {SAID}"


def test_s120_7_a_walk_that_finds_the_limit_not_reached_removes_the_file(checkout: Git) -> None:
    source = Source({4: [WAITING], 6: [NEEDS_PR]})
    tick(checkout, source, agents=cfg(questions=2))
    source.tiers[4] = [dataclasses.replace(WAITING, detail="#8")]  # one was answered
    source.signature = "moved"
    decision = tick(checkout, source, LATER, agents=cfg(questions=2))
    assert (decision.action, decision.questions, stored(checkout)) == (Action.LAUNCH, None, None)


def test_s120_7_a_walk_that_stops_before_the_waiting_tier_removes_the_file(checkout: Git) -> None:
    """An answer on a pull request makes it tier 3's, so the walk that follows it stops before
    the waiting tier and counts nothing: the next tick with no change repeats no stale count"""
    agents = cfg(land=Autonomy.ACT, questions=2)
    source = Source({4: [WAITING], 6: [NEEDS_PR]}, signature="same")
    tick(checkout, source, agents=agents)
    assert stored(checkout) is not None
    answered = Finding("PRS_OPEN", REPO, "#12", False, ((12, "a" * 40),), None)
    source.tiers = {3: [answered], 4: [dataclasses.replace(WAITING, detail="#8")], 6: [NEEDS_PR]}
    source.signature = "answered"
    landing = tick(checkout, source, LATER, agents=agents)
    assert (landing.action, landing.work, landing.questions) == (Action.LAUNCH, (answered,), None)
    assert stored(checkout) is None
    after = tick(checkout, source, LATER + dt.timedelta(minutes=15), agents=agents)
    assert after.reason.startswith("no change since ") and HELD not in after.reason
    assert after.questions is None


@pytest.mark.parametrize("questions", [None, 3])
def test_s120_7_a_limit_the_config_no_longer_sets_is_not_repeated(checkout: Git, questions: int | None) -> None:
    source = Source({4: [WAITING], 6: [NEEDS_PR]}, signature="same")
    tick(checkout, source, agents=cfg(questions=2))
    decision = tick(checkout, source, LATER, agents=cfg(questions=questions))
    assert (decision.reason, decision.questions) == (f"no change since {CURSORED}", None)
    assert stored(checkout) is None


def test_s120_7_a_dry_run_writes_no_questions_json(checkout: Git) -> None:
    decision = tick(checkout, Source({4: [WAITING], 6: [NEEDS_PR]}), agents=cfg(questions=2), dry_run=True)
    assert decision.questions is not None and stored(checkout) is None


def test_s120_7_a_malformed_questions_json_fails_the_tick_naming_the_file(checkout: Git) -> None:
    source = Source({4: [WAITING], 6: [NEEDS_PR]}, signature="same")
    tick(checkout, source, agents=cfg(questions=2))
    path = state_dir(checkout) / QUESTIONS
    path.write_text('{"limit": 2}', encoding="utf-8")
    with pytest.raises(ReleaseError, match="questions.json"):
        tick(checkout, source, LATER, agents=cfg(questions=2))
    assert Questions.load(path.with_name("absent.json")) is None


# -- the session's prompt


PROMPT_LINE = (
    "Questions limit: 2 items wait on the maintainer's answer, at the limit of 2 ([agents] questions)."
    " Start no new build work in this session: dispatch no implementer and open no pull request for an"
    " issue that reads NEEDS_PR or UNBLOCKED, or that this session's triage gives an implement verdict;"
    " triage, take up answers, review, and land as usual."
)


@pytest.mark.parametrize("mode", [Mode.INTERACTIVE, Mode.HEADLESS])
def test_s120_8_a_session_started_at_the_limit_is_told_to_start_no_build_work(checkout: Git, mode: Mode) -> None:
    claude = FakeClaude()
    decision = tick(checkout, Source({4: [WAITING], 6: [NEEDS_PR, NEW]}), agents=cfg(mode, questions=2), claude=claude)
    assert decision.action is Action.LAUNCH
    texts = [text for _, text in claude.launched] + [text for _, text, _, _ in claude.started]
    assert len(texts) == 1 and f"\n\n{PROMPT_LINE}" in texts[0]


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
    row = Row("NEEDS_DECISION", REPO, "#8 #12", False)
    waiting = {"issues": [Issue(8, "NEEDS_DECISION")], "pulls": [Pull(12, False, "CLEAN", "main")]}
    at_limit = [line for line in lines(limited(2, row, **waiting)) if line.startswith("  questions")]
    assert at_limit == [
        "  questions      2 wait on your answer, the limit is 2: the gate starts no build work until 1 is answered"
    ]
    below = [line for line in lines(limited(3, row, **waiting)) if line.startswith("  questions")]
    assert below == ["  questions      2 wait on your answer, the limit is 3"]
    none = [line for line in lines(limited(1)) if line.startswith("  questions")]
    assert none == ["  questions      0 wait on your answer, the limit is 1"]


def test_s120_9_the_room_counts_answers_to_get_under_the_limit() -> None:
    assert (QuestionsRoom(2, 5).free, QuestionsRoom(2, 2).free, QuestionsRoom(2, 1).free) == (4, 1, 0)
    assert QuestionsRoom(2, 5).text() == (
        "5 wait on your answer, the limit is 2: the gate starts no build work until 4 are answered"
    )
    assert QuestionsRoom(1, 1).text() == (
        "1 waits on your answer, the limit is 1: the gate starts no build work until 1 is answered"
    )


def test_s120_10_queue_shows_the_limit_in_its_text_and_its_json() -> None:
    row = Row("NEEDS_DECISION", REPO, "#8 #12", False)
    found = limited(2, row, issues=[Issue(8, "NEEDS_DECISION")], pulls=[Pull(12, False, "CLEAN", "main")])
    listed = queue(found, lambda _: NONE, None)
    assert listed.text().splitlines()[1] == (
        "  questions: 2 wait on your answer, the limit is 2: the gate starts no build work until 1 is answered"
    )
    assert json.loads(json.dumps(listed.record()))["questions"] == {"limit": 2, "waiting": 2, "free": 1}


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
