"""#4015, spec 009 (S-009-52 to S-009-55): what `shipmill status` didn't read, it says it didn't read: a goal's count
with what it misses, an item no condition moves, a measure with nothing to read, and a question with no date"""

import datetime as dt
import json
from dataclasses import replace
from pathlib import Path

import pytest

from shipmill.domain.gate.session_waits import Wait
from shipmill.domain.gate.status_report import Gap, GapPart, GoalState, On, OpenWork, OthersWait, Report, Section
from shipmill.ops.status_report import GoalSeen, Issue, Row, report
from shipmill.store.gate_snapshot import SNAPSHOT, save_snapshot
from shipmill.store.kept_report import REPORT, save_report, save_walk
from shipmill.store.session_waits import DECISIONS, save_decisions
from tests.status_said import lines, text_of
from tests.test_3843_status_from_kept import GATED, HOUR, REPORT_READ, gate_here, issue, line, no_live
from tests.test_3943_status_text import LATER, gate_records, gated
from tests.test_3967_status_answer import pull, ref
from tests.test_4005_section_matches_whole import directed
from tests.test_postponed_needs_reason import classify, labelled
from tests.test_s158_triage_facts import T0
from tests.test_s169_status import OPEN, checkout, shipmill
from tests.test_status_picture import NOW, REPO, facts

GOALS = (GoalSeen("G-1", "one"), GoalSeen("G-2", "two"))
NO_RELEASES = Row("BOT_NONE", REPO, "no release policy", False)
ASKED = (Issue(5, "NEEDS_DECISION"), Issue(6, "NEEDS_DECISION"))


# -- a goal's open work (S-009-52) -------------------------------------------------------------


def test_s009_52_with_no_items_goals_known_a_goals_count_is_null_and_the_text_says_it_was_not_read() -> None:
    issues = [Issue(5, "NEW"), Issue(6, "NEW")]
    for serves in (None, {}, {7: ("G-1",)}):  # the cache read, and holding neither item, is no zero
        given = facts(issues=issues, goals=GOALS, serves=serves)
        found = report(given)
        assert [g.open_work for g in found.goals] == [None, None]
        assert found.skipped == (Gap.of(GapPart.ITEM_GOALS, 2),)
        text = lines(given)
        assert "    G-1 unread, its open items not read: one" in text and not any("0 open" in line for line in text)


def test_s009_52_a_count_that_misses_items_says_how_many_beside_it() -> None:
    given = facts(issues=[Issue(5, "NEW"), Issue(6, "NEW")], unplaced={9: None}, goals=GOALS, serves={5: ("G-1",)})
    found = report(given)
    assert [g.open_work for g in found.goals] == [OpenWork(1, (ref(5),), 2), OpenWork(0, (), 2)]
    assert found.skipped == (Gap.of(GapPart.ITEM_GOALS, 2),)  # the one no read has placed is open too
    assert "    G-2 unread, 0 open and 2 not read: two" in lines(given)


def test_s009_52_a_pull_request_half_read_may_serve_more_than_its_plan_names() -> None:
    found = report(
        facts(OPEN, issues=[Issue(5, "IN_PROGRESS", "#8:open")], pulls=[pull(8)], serves={8: ("G-1",)}, goals=GOALS)
    )
    assert [g.open_work for g in found.goals] == [OpenWork(1, (ref(8),), 1), OpenWork(0, (), 1)]


def test_s009_52_a_count_of_everything_is_whole_and_zero_where_nothing_is_open() -> None:
    whole = report(facts(issues=[Issue(5, "NEW")], goals=GOALS, serves={5: ()}))
    assert ([g.open_work for g in whole.goals], whole.skipped) == ([OpenWork(0, ())] * 2, ())
    closed = [Issue(7, "SUSPECT_CLOSE"), Issue(8, "NEEDS_DECISION", closed=True)]
    empty = report(facts(issues=closed, goals=GOALS, asked=None))
    assert ([g.open_work for g in empty.goals], empty.skipped) == ([OpenWork(0, ())] * 2, ())


def test_s009_52_with_the_open_items_unread_there_is_no_count() -> None:
    given = facts(issues=[Issue(5, "NEW")], goals=GOALS, serves={5: ("G-1",)}, items_read=False)
    assert [g.open_work for g in report(given).goals] == [None, None]
    assert [g.open_work for g in report(replace(given, issues=[])).goals] == [None, None]


def test_s009_52_the_gates_readings_alone_give_a_goal_no_count(tmp_path: Path) -> None:
    """No full read is kept here and the list fails, so no read covers the open pull requests"""
    root = directed(tmp_path)
    state = gate_here(root)
    (state / REPORT).unlink()
    save_walk(state, NOW, (1, 2, 3, 4), ())
    save_snapshot(state / SNAPSHOT, NOW, [], (), (1, 2, 3, 4), (), ())
    kept = json.loads((state / SNAPSHOT).read_text(encoding="utf-8"))
    triage = {"5": {"links": [], "due": None, "updated": None, **line(issue(5, "NEW"))}}
    (state / SNAPSHOT).write_text(json.dumps(kept | {"triage": triage, "read": NOW.isoformat()}), encoding="utf-8")
    given, _ = no_live(tmp_path)
    for argv in ((), ("--section", "goals")):
        answer = shipmill(given, "--repo", str(root), "status", "--json", *argv).answer
        assert "open_items" in [gap["part"] for gap in answer["unread"]] and not answer["complete"]
        assert {goal["id"]: goal["open_work"] for goal in answer["goals"]} == {"G-1": None, "G-2": None}


# -- an item no condition moves (S-009-53) -----------------------------------------------------


def others(found: Report) -> list[tuple[int, str, str | None, int]]:
    return [(w.ref.number, w.on, w.waits_for, w.frees) for w in found.waits_on_others.items]


def test_s009_53_an_item_only_a_person_moves_says_so_and_comes_first_when_it_holds_others() -> None:
    issues = [
        Issue(3, "POSTPONED"),
        Issue(4, "BLOCKED", blocked_by=(ref(3),)),
        Issue(5, "BLOCKED", blocked_by=(ref(4),)),
        Issue(6, "WITH_PERSON", assignees=("bo",)),
        *(Issue(n, "BLOCKED", blocked_by=(ref(6),)) for n in (10, 11, 12)),
        Issue(20, "TRIAGED"),
    ]
    given = facts(NO_RELEASES, issues=issues)
    found = report(given)
    assert others(found)[:3] == [
        (3, "person_takes_up", None, 2),  # what stops its chain, before one that holds more and waits on somebody
        (6, On.PERSON, "@bo", 3),
        (4, On.ITEM, f"{REPO}#3", 1),
    ]
    assert (20, "person_takes_up", None, 0) in others(found)
    text = lines(given)
    assert "  waits on others: 8 (5 item, 1 person, 2 for a person to take up)" in text
    assert f"    https://github.com/{REPO}/issues/3 waits for a person to take it up (holds 2)" in text
    assert f"    https://github.com/{REPO}/issues/20 waits for a person to take it up" in text
    assert not any("waits on nothing" in line for line in text)


@pytest.mark.parametrize(
    ("rows", "changes", "on", "what"),
    [
        ((), {}, On.TIME, "the next stable release"),  # it sends the issue back to triage (spec 061)
        ((NO_RELEASES,), {}, "person_takes_up", None),
        ((), {"stable_releases": False}, "person_takes_up", None),  # no stable lane, or a dry run
        ((Row("NOT_PUBLISHED", "1.0.0", "x", False), NO_RELEASES), {}, "person_takes_up", None),
        ((), {"released": False}, On.TIME, "the next stable release"),  # the config says so, whatever was read
    ],
)
def test_s009_53_a_postponed_issue_waits_for_a_release_only_where_one_comes(
    rows: tuple[Row, ...], changes: dict[str, object], on: str, what: str | None
) -> None:
    assert others(report(facts(*rows, issues=[Issue(5, "POSTPONED")], **changes))) == [(5, on, what, 0)]


def test_s009_53_no_release_moves_a_persons_item_that_triage_never_postponed() -> None:
    given = labelled()
    given["labels"]["nodes"].append({"name": "human"})
    given["assignees"] = {"nodes": [{"login": "amy"}]}
    state, note = classify(given, (NOW, "v9.0.0"))  # a stable tag later than anything on it
    assert (state, note) == ("POSTPONED", "postponed label without a triage comment")
    assert others(report(facts(issues=[Issue(5, state, note)]))) == [(5, "person_takes_up", None, 0)]


@pytest.mark.parametrize(
    "note", ["#6 vetoed by @amy", "veto window of #6 holds @bo's unread comment, until it is read"]
)
def test_s009_53_a_blocked_issue_says_what_its_note_names(note: str) -> None:
    (wait,) = report(facts(issues=[Issue(5, "BLOCKED", note)])).waits_on_others.items
    assert wait == OthersWait(ref(5), None, On.CHANGE, note)


def test_s009_53_a_filed_plan_waits_on_its_open_items_alone() -> None:
    row = Row("PLAN_FILED", REPO, "#40(another parent: #211, #212); #41(another parent: #211)", False)
    plans = [Issue(n, "TRIAGED", verdict="plan", proposal=True) for n in (40, 41)]
    found = report(facts(row, issues=[*plans, Issue(211, "VETOED", closed=True), Issue(212, "NEEDS_PR")]))
    assert others(found) == [(41, "person_takes_up", None, 0), (40, On.ITEM, f"{REPO}#212", 0)]
    suspect = [*plans, Issue(211, "SUSPECT_CLOSE"), Issue(212, "NEEDS_PR")]  # closed, though its list still holds it
    assert others(report(facts(row, issues=suspect, titles={211: "t"}))) == others(found)


# -- a measure with nothing to read (S-009-54) -------------------------------------------------


def test_s009_54_a_standing_measure_with_no_measure_to_read_is_unmeasured_never_held() -> None:
    given = facts(Row("GOALS", REPO, "G-1 no measure", False), goals=(GoalSeen("G-1", "it stays", measure=True),))
    (goal,) = report(given).goals
    assert goal.state == "unmeasured"
    assert any(line.startswith("    G-1 unmeasured") for line in lines(given)) and "held" not in set(GoalState)


# -- a question with no date (S-009-55) --------------------------------------------------------


def test_s009_55_a_question_with_no_date_is_counted_as_one() -> None:
    dated = {5: NOW, 6: NOW}
    assert report(facts(issues=ASKED, asked=dated)).skipped == ()
    assert report(facts(issues=ASKED, asked={5: NOW})).skipped == (Gap.of(GapPart.QUESTION_DATES, 1),)
    none = report(facts(issues=ASKED))
    assert none.skipped == (Gap.of(GapPart.QUESTION_DATES, 2),) and none.complete
    assert "  not read: since when 2 questions wait" in text_of(none)
    assert report(facts(issues=ASKED, asked=None)).skipped == ()  # a part that prints no question


def test_s009_55_the_gates_record_dates_a_question_the_cache_has_no_time_of(tmp_path: Path) -> None:
    root = checkout(tmp_path / "repo", GATED)
    state = gate_here(root)
    save_report(state, replace(REPORT_READ, rows=(), issues=(issue(5, "NEEDS_DECISION"), issue(6, "NEEDS_DECISION"))))
    seen = NOW - dt.timedelta(days=12)
    save_decisions(state / DECISIONS, {5: Wait(seen, None)})
    given, _ = no_live(tmp_path)

    def asked(*argv: str) -> dict[str, object]:
        found: dict[str, object] = shipmill(given, "--repo", str(root), "status", "--json", *argv).answer
        return found

    def counted(answer: dict[str, object]) -> list[tuple[str, int | None]]:
        return [(gap["part"], gap["count"]) for gap in answer["skipped"]]  # type: ignore[attr-defined]

    for argv in ((), ("--section", Section.WAITS_ON_YOU.value)):
        answer = asked(*argv)
        steps = answer["waits_on_you"]["items"]  # type: ignore[index]
        assert {s["ref"]: s["since"] for s in steps if s["ref"]} == {f"{REPO}#5": seen.isoformat(), f"{REPO}#6": None}
        assert ("question_dates", 1) in counted(answer)
    assert asked("--section", Section.NEXT.value)["skipped"] == []

    (state / DECISIONS).write_text(json.dumps({"x": 1}), encoding="utf-8")
    broken = asked()
    assert ("question_dates", 2) in counted(broken)
    notices = [notice["what"] for notice in broken["machinery"]["notices"]]  # type: ignore[index]
    assert any("the gate's record of the questions wasn't read" in what for what in notices)


def test_s009_55_a_record_of_the_questions_the_os_refuses_is_a_note(tmp_path: Path) -> None:
    """D-55: a record that can't be read is said, never the answer's end, whatever stops the read"""
    root = checkout(tmp_path / "repo", GATED)
    state = gate_here(root)
    save_report(state, replace(REPORT_READ, rows=(), issues=(issue(5, "NEEDS_DECISION"),)))
    save_decisions(state / DECISIONS, {5: Wait(NOW, None)})
    (state / DECISIONS).chmod(0)  # a read of it fails with an OSError, not as a malformed record
    try:
        given, _ = no_live(tmp_path)
        answer = shipmill(given, "--repo", str(root), "status", "--json").answer
    finally:
        (state / DECISIONS).chmod(0o600)
    assert "question_dates" in [gap["part"] for gap in answer["skipped"]]
    notices = [notice["what"] for notice in answer["machinery"]["notices"]]
    assert any("the gate's record of the questions wasn't read" in what for what in notices)


def test_s009_55_the_time_the_cache_has_comes_before_the_gates(tmp_path: Path) -> None:
    root = checkout(tmp_path / "repo", GATED)
    state = gated(root)
    gate_records(state)  # the cache's facts of #5, asked at T0
    save_decisions(state / DECISIONS, {5: Wait(T0 + HOUR, None)})
    given, _ = no_live(tmp_path, now=lambda: LATER)
    answer = shipmill(given, "--repo", str(root), "status", "--json", "--limit", "all").answer
    assert {s["ref"]: s["since"] for s in answer["waits_on_you"]["items"]}[f"{REPO}#5"] == T0.isoformat()
