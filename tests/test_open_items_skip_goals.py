"""#1866: intake_state.py's --no-goal-triggers skips the goals' PLAN_DUE and PLAN_WAITS rows, and
with them spec 027's report (`retro.py gather --goals`), and watch_state.py asks intake for them
in no goals' read but the full report's. The --open-items and --item reads that passed it for
`status --summary`, `queue` and `status --item` are dropped in #3048, see D-205"""

import importlib.util
import json
import sys
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from shipmill.domain.items import intake_rows
from shipmill.domain.items import plan_rows as plan_rows_live
from shipmill.forge import goal_reads, intake_reads, plan_reads
from shipmill.state import intake as intake_module
from tests import intake_out
from tests.test_intake_plans import BOT, GOALS, PLANS_NOW, Fake, issue, plan

from . import watch_out

WATCH_STATE = Path(__file__).resolve().parents[1] / "skills" / "github-ship-watch" / "scripts" / "watch_state.py"


def load(path: Path, name: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module  # dataclasses look their module up by name
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def ist() -> ModuleType:
    return intake_module


@pytest.fixture(scope="module")
def ws() -> ModuleType:
    return watch_out


def never(*_: object) -> Any:
    raise AssertionError("a goal trigger's read was made")


def plan_rows(fake: Fake, *, triggers: bool, report: Any, room: Any) -> list[Any]:
    """fetch_plans' rows for GOALS, with or without the goal triggers"""
    intake = intake_reads.fetch(
        "o/r",
        label="opportunity",
        accepted="planned",
        skip=set(intake_rows.SKIP_LABELS),
        categories=None,
        autonomy="propose",
        run=fake,
    )
    return list(
        plan_reads.fetch_plans(
            "o/r",
            intake,
            now=PLANS_NOW,
            goals=lambda: [plan_rows_live.Goal(*g) for g in GOALS],
            bot_login=BOT,
            wip=1,
            room=room,
            run=fake,
            report=report,
            triggers=triggers,
        )
    )


def every_goal() -> str:
    """`retro.py gather --goals --json`'s report: each goal of GOALS neither met nor stalled"""
    entry = {"text": "t", "status": "no measure", "value_text": None, "met_weeks": 0, "weeks_unserved": 0}
    goals = [{**entry, "id": g, "stalled": False} for g, _ in GOALS]
    return json.dumps({"goals": {"direction": True, "goals": goals}})


def test_1866_without_the_goal_triggers_no_goal_row_is_read_and_the_plans_rows_stay() -> None:
    """G-1 and G-3 have no plan, so the goal triggers read spec 027's report for them; the plan
    issue #20 (G-2's) reads as it does with the triggers, and neither the report nor the room
    under --wip is read without them"""
    opened = plan(20, "G-2", association="OWNER")
    request = issue(25, title="Plan G-3", labels=("goal-plan",), association="OWNER")
    reads: list[int] = []

    def report() -> Any:
        reads.append(1)
        return intake_out.reported(json.loads(every_goal()))

    whole = plan_rows(Fake([opened, request], plans=[opened]), triggers=True, report=report, room=lambda n: 1)
    assert {r.goal for r in whole if r.kind == "goal"} == {"G-1", "G-3"} and reads == [1]
    found = plan_rows(Fake([opened, request], plans=[opened]), triggers=False, report=never, room=never)
    assert [r for r in found if r.kind == "goal"] == []
    assert [r for r in found if r.kind == "plan"] == [r for r in whole if r.kind == "plan"] != []


def test_1866_without_the_goal_triggers_the_goal_states_are_the_proposals_alone() -> None:
    """A goal's own state reads its triggers, so without them --goals prints the goal proposals'
    rows alone, and reads neither the release tags nor the goal reviews"""
    goals = [plan_rows_live.Goal("G-1", "Ship", "goal", None, "v9.0.0", None)]
    proposal = issue(31, title="A goal", labels=("goal-proposal",), association="OWNER")

    def run(query: str, variables: dict[str, Any]) -> Any:
        raise AssertionError(f"read {query[:40]}")

    found = goal_reads.goal_state_rows("o/r", goals, [], [], [proposal], BOT, set(), run, triggers=False)
    assert [(g.goal, g.state, g.number) for g in found] == [(None, "GOAL_PROPOSED", 31)]


def test_1866_each_goals_read_asks_intake_for_its_rows(ws: ModuleType) -> None:
    """Only the full report reads the goals, with their triggers (spec 027's report)"""

    def rows(goals: bool) -> tuple[bool, bool, bool, bool]:
        asked = ws.intake_asked(ws.watch(), goals)
        return asked.plans, asked.projects, asked.goals, asked.triggers

    assert rows(False) == (True, True, False, False)
    assert rows(True) == (True, True, True, True)
