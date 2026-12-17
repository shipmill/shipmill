"""#1866: intake_state.py's --no-goal-triggers skips the goals' PLAN_DUE and PLAN_WAITS rows, and
with them spec 027's report (`retro.py gather --goals`), and watch_state.py's intake_run passes it
for each goals' read but the full report's. The --open-items and --item reads that passed it for
`status --summary`, `queue` and `status --item` are dropped in #3048, see D-205"""

import importlib.util
import json
import subprocess
import sys
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from tests.test_intake_plans import BOT, GOALS, PLANS_NOW, Fake, issue, plan
from tests.test_intake_plans import SCRIPT as INTAKE_STATE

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
    return load(INTAKE_STATE, "intake_state_1866")


@pytest.fixture(scope="module")
def ws() -> ModuleType:
    return load(WATCH_STATE, "watch_state_1866")


def never(*_: object) -> Any:
    raise AssertionError("a goal trigger's read was made")


def plan_rows(ist: ModuleType, fake: Fake, *, triggers: bool, report: Any, room: Any) -> list[Any]:
    """fetch_plans' rows for GOALS, with or without the goal triggers"""
    intake = ist.fetch(
        "o/r",
        label="opportunity",
        accepted="planned",
        marker="Triage:",
        skip=set(ist.SKIP_LABELS),
        categories=None,
        autonomy="propose",
        run=fake,
    )
    return list(
        ist.fetch_plans(
            "o/r",
            intake,
            now=PLANS_NOW,
            goals=lambda: [ist.Goal(*g) for g in GOALS],
            marker="Triage:",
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


def test_1866_without_the_goal_triggers_no_goal_row_is_read_and_the_plans_rows_stay(ist: ModuleType) -> None:
    """G-1 and G-3 have no plan, so the goal triggers read spec 027's report for them; the plan
    issue #20 (G-2's) reads as it does with the triggers, and neither the report nor the room
    under --wip is read without them"""
    opened = plan(20, "G-2", association="OWNER")
    request = issue(25, title="Plan G-3", labels=("goal-plan",), association="OWNER")
    reads: list[int] = []

    def report() -> Any:
        reads.append(1)
        return ist.parse_goal_report(every_goal())

    whole = plan_rows(ist, Fake([opened, request], plans=[opened]), triggers=True, report=report, room=lambda n: 1)
    assert {r.goal for r in whole if r.kind == "goal"} == {"G-1", "G-3"} and reads == [1]
    found = plan_rows(ist, Fake([opened, request], plans=[opened]), triggers=False, report=never, room=never)
    assert [r for r in found if r.kind == "goal"] == []
    assert [r for r in found if r.kind == "plan"] == [r for r in whole if r.kind == "plan"] != []


def test_1866_without_the_goal_triggers_the_goal_states_are_the_proposals_alone(ist: ModuleType) -> None:
    """A goal's own state reads its triggers, so without them --goals prints the goal proposals'
    rows alone, and reads neither the release tags nor the goal reviews"""
    goals = [ist.Goal("G-1", "Ship", "goal", None, "v9.0.0", None)]
    proposal = issue(31, title="A goal", labels=("goal-proposal",), association="OWNER")

    def run(query: str, variables: dict[str, Any]) -> Any:
        raise AssertionError(f"read {query[:40]}")

    found = ist.goal_state_rows("o/r", goals, [], [], [proposal], BOT, set(), run, triggers=False)
    assert [(g.goal, g.state, g.number) for g in found] == [(None, "GOAL_PROPOSED", 31)]


def test_1866_no_goal_triggers_goes_with_plans() -> None:
    cmd = [sys.executable, str(INTAKE_STATE), "o/r", "--projects", "--no-goal-triggers"]
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    assert proc.returncode == 2 and "--no-goal-triggers goes with --plans" in proc.stderr


def intake_flags(ws: ModuleType, goals: str, *, projects_only: bool = False) -> list[str]:
    asked: list[list[str]] = []

    def execute(cmd: list[str], cwd: Path | None, env: dict[str, str] | None) -> subprocess.CompletedProcess[str]:
        asked.append(cmd)
        return subprocess.CompletedProcess(cmd, 0, "", "")

    ws.intake_run("o/r", Path("."), True, None, BOT, None, execute, projects_only=projects_only, goals=goals)
    (cmd,) = asked
    return cmd[3:-3]  # after the script and the repo, before --json and --bot-login


def test_1866_each_goals_read_runs_intake_state_with_its_flags(ws: ModuleType) -> None:
    assert intake_flags(ws, ws.NO_GOALS) == ["--plans", "--projects", "--no-goal-triggers"]
    assert intake_flags(ws, ws.GOAL_PROPOSALS) == ["--plans", "--goals", "--projects", "--no-goal-triggers"]
    assert intake_flags(ws, ws.ALL_GOALS) == ["--plans", "--goals", "--projects"]  # the full report's
    assert intake_flags(ws, ws.NO_GOALS, projects_only=True) == ["--projects"]  # #1831's, as before
