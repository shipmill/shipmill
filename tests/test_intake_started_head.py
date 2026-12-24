"""A started project head that was an accepted opportunity reads ACCEPTED until triage takes it
(spec 106, S-106-32, #2161): the watch makes its SPEC_DUE row, while a held or unstarted one
reads ACCEPTED_INTO and one triage took reads HANDED_OFF"""

import datetime as dt
import importlib.util
import json
import sys
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from shipmill.domain.items import intake_rows, project_rows

from .test_intake_plans import BOT, Fake, ist, open_plan
from .test_intake_plans_opportunity import AFTER, goal_rows, opened, opp
from .test_intake_projects import check, head, sub

__all__ = ["ist"]  # the module fixture

WATCH = Path(__file__).resolve().parents[1] / "skills" / "github-ship-watch" / "scripts" / "watch_state.py"
NOW = dt.datetime(2026, 12, 4, tzinfo=dt.UTC)
STARTED = "project started: hand it to triage's spec gate"


@pytest.fixture(scope="module")
def ws() -> ModuleType:
    spec = importlib.util.spec_from_file_location("watch_state_started_head", WATCH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module  # dataclasses look their module up by name
    spec.loader.exec_module(module)
    return module


def read(
    ist: ModuleType, issues: list[dict[str, Any]], heads: list[dict[str, Any]], base: str = "ACCEPTED"
) -> dict[int, Any]:
    """Each opportunity's row, the heads read as fetch_projects reads them"""
    goals = [ist.Goal("G-1", "a. Check: c. By: 2026-12-31", "goal")]
    items = [intake_rows.Item(int(i["number"]), "opportunity", "t", 0, state=base) for i in issues]
    intake = ist.Intake("propose", [], [], {}, opportunity_issues=issues)
    reads = {int(i["number"]): ist.Accepted(AFTER, 20) for i in issues}
    rows = [r for r in (ist.project_row(h, BOT) for h in heads) if r is not None]
    found = ist.opportunity_goals(
        items, intake, goals, reads, "Triage:", BOT, frozenset(), lambda: project_rows.started_heads(rows)
    )
    return {i.number: i for i in found}


# -- S-106-32 -------------------------------------------------------------------------------


def test_s106_32_a_started_head_reads_accepted_for_triages_spec_gate(ist: ModuleType) -> None:
    started = head(40, subs=(check(), sub(8)))
    found = read(ist, [opp(40, "accept G-1")], [started])
    assert (found[40].state, found[40].note) == ("ACCEPTED", STARTED)
    focus = head(40, subs=(check(),), labels=("project", "focus"))
    assert read(ist, [opp(40, "accept G-1")], [focus])[40].state == "ACCEPTED"


def test_s106_32_a_held_or_unstarted_head_reads_accepted_into(ist: ModuleType) -> None:
    held = head(40, subs=(check(),), labels=("project", "held"))
    no_check = head(41, subs=(sub(8),))
    other = head(43, subs=(check(),))  # a started head that is no opportunity of these
    issues = [opp(40, "accept G-1"), opp(41, "accept G-1"), opp(42, "accept G-1")]
    found = read(ist, issues, [held, no_check, other])
    assert {n: (r.state, r.note) for n, r in found.items()} == {
        40: ("ACCEPTED_INTO", "G-1"),
        41: ("ACCEPTED_INTO", "G-1"),
        42: ("ACCEPTED_INTO", "G-1"),  # not a head yet
    }


def test_s106_32_a_head_triage_took_reads_handed_off(ist: ModuleType) -> None:
    started = head(40, subs=(check(),))
    found = read(ist, [opp(40, "accept G-1")], [started], base="HANDED_OFF")
    assert found[40].state == "HANDED_OFF"


def test_s106_32_the_heads_are_read_only_for_an_opportunity_into_a_goal(ist: ModuleType) -> None:
    """the heads cost a read: one with no opportunity into an open goal never reads them"""
    asked: list[int] = []

    def heads() -> frozenset[int]:
        asked.append(1)
        return frozenset({40})

    goals = [ist.Goal("G-1", "a. Check: c. By: 2026-12-31", "goal")]
    issues = [opp(40, "accept new goal"), opp(41)]
    items = [intake_rows.Item(int(i["number"]), "opportunity", "t", 0, state="ACCEPTED") for i in issues]
    intake = ist.Intake("propose", [], [], {}, opportunity_issues=issues)
    reads = {int(i["number"]): ist.Accepted(AFTER, None) for i in issues}
    ist.opportunity_goals(items, intake, goals, reads, "Triage:", BOT, frozenset(), heads)
    assert asked == []
    issues = [opp(42, "accept G-1"), opp(43, "accept G-1")]
    items = [intake_rows.Item(int(i["number"]), "opportunity", "t", 0, state="ACCEPTED") for i in issues]
    intake = ist.Intake("propose", [], [], {}, opportunity_issues=issues)
    reads = {int(i["number"]): ist.Accepted(AFTER, None) for i in issues}
    ist.opportunity_goals(items, intake, goals, reads, "Triage:", BOT, frozenset(), heads)
    assert len(asked) == 1  # read once for every opportunity into a goal


def test_s106_32_the_watch_makes_the_started_heads_spec_due_row(ist: ModuleType, ws: ModuleType) -> None:
    found = read(ist, [opp(40, "accept G-1"), opp(41, "accept G-1")], [head(40, subs=(check(),))])
    lines = [json.dumps({"autonomy": "propose"})] + [json.dumps(intake_rows.json_row(r)) for r in found.values()]
    rows = ws.feedback_rows("\n".join(lines), "o/r", NOW).rows
    assert [(r.state, r.detail) for r in rows] == [("SPEC_DUE", "ACCEPTED #40")]


def test_s106_32_the_goals_plan_is_not_asked_again_for_its_started_head(ist: ModuleType) -> None:
    """the plan that filed the head opened before a late accept read: the head, started, no
    longer asks its goal for a plan, while an opportunity still into the goal does"""
    plan = opened(open_plan(20), "2026-10-01T09:00:00Z")
    late = dt.datetime(2026, 10, 2, tzinfo=dt.UTC)  # the accept read after the plan opened
    started = read(ist, [opp(40, "accept G-1")], [head(40, subs=(check(),))])
    into = intake_rows.accepted_into(list(started.values()), {40: ist.Accepted(late, 20)})
    assert into == {}
    assert "G-1" not in goal_rows(ist, Fake(plans=[plan]), into)
    waiting = read(ist, [opp(40, "accept G-1")], [head(40, subs=(check(),), labels=("project", "held"))])
    into = intake_rows.accepted_into(list(waiting.values()), {40: ist.Accepted(late, 20)})
    assert into == {"G-1": (40, late)}
    assert goal_rows(ist, Fake(plans=[plan]), into)["G-1"] == ("PLAN_DUE", "opportunity #40 accepted")
