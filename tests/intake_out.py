"""What `shipmill state intake` answers, for the tests of its readers: a run in this process with the gh
and uvx an environment's PATH holds, and an answer built from rows with no read"""

import datetime as dt
import json
import subprocess
from collections.abc import Callable, Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

from shipmill import present
from shipmill.commands import state_intake
from shipmill.commands.state_intake import Asked, Intake, Sources
from shipmill.domain.items.goal_state_rows import GoalRow
from shipmill.domain.items.intake_rows import Item
from shipmill.domain.items.plan_rows import Goal, GoalReport, PlanRow
from shipmill.domain.items.project_rows import Outcomes, ProjectRow, Projects
from shipmill.forge import gh_call
from shipmill.forge.intake_runs import Ahead
from shipmill.policy.autonomy import Autonomy
from shipmill.state import intake
from shipmill.views import View

from .moved_commands import Ran, command, ran

NOW = dt.datetime(2026, 10, 9, tzinfo=dt.UTC)


def intake_run(cwd: Path, env: Mapping[str, str], *words: str) -> subprocess.CompletedProcess[str]:
    """`shipmill state intake <words>` on the checkout cwd, its children run with env, as its old readers
    take it: the first JSON line, a line per row, the notes on stderr"""
    with gh_call.environment(env):
        return intake.in_process(words, cwd)


def intake_text(cwd: Path, env: Mapping[str, str], *words: str) -> subprocess.CompletedProcess[str]:
    """intake_run, as the text a person reads, its notes the first lines; a refusal as intake_run's"""
    with gh_call.environment(env):
        done = ran("state", "intake", "--repo", str(cwd), *words, "--text")
    printed = subprocess.CompletedProcess(["shipmill", "state", "intake", *words], done.code, done.out, done.err)
    return printed if done.code in (0, 1) else intake.answered(printed)


def intake_with(
    cwd: Path, execute: Callable[[list[str]], subprocess.CompletedProcess[str]], *words: str, **given: Any
) -> Ran:
    """`shipmill state intake <words>` on the checkout cwd, its gh and uvx run by execute; given goes to
    its `run`"""
    with gh_call.executing(execute):
        return command(state_intake, "--repo", str(cwd), *words, **given)


def answer(
    found: Sequence[Item] = (),
    planned: Sequence[PlanRow] = (),
    heads: Sequence[ProjectRow] = (),
    goals: Sequence[GoalRow] = (),
    readings: Sequence[tuple[Goal, GoalReport]] = (),
    outcomes: Outcomes | None = None,
    projects: Projects | None = None,
    overdue: tuple[str, ...] = (),
) -> Intake:
    """The answer with these rows, at autonomy propose"""
    asked = Asked("o/r", plans=True, projects=True, goals=True)

    def never(cmd: list[str]) -> subprocess.CompletedProcess[str]:
        raise AssertionError(cmd)

    rows = (list(found), list(planned), list(heads), list(goals), list(readings))
    with ThreadPoolExecutor(max_workers=1) as pool:
        run = state_intake.Run(asked, Path(), None, Ahead(never, pool), Sources(), NOW)
        return run.answer(Autonomy.PROPOSE, outcomes, projects, overdue, *rows)


def answering(proc: subprocess.CompletedProcess[str]) -> subprocess.CompletedProcess[str]:
    """A fake's JSON lines as `shipmill state intake` prints them (spec 169): one object with a list per
    kind of row; a run that failed as its refusal"""
    if proc.returncode not in (0, 1):
        refusal = {"code": "FAILED", "rule": None, "message": proc.stderr.strip(), "fix": None}
        failed = {"ok": False, "command": "state intake", "refusals": [refusal]}
        return subprocess.CompletedProcess(proc.args, proc.returncode, json.dumps(failed) + "\n", "")
    said = [json.loads(line) for line in proc.stdout.splitlines() if line.strip()]
    first = next((line for line in said if "autonomy" in line), {"autonomy": "propose"})
    rows = [line for line in said if "autonomy" not in line]
    kinds = {"goal": "plans", "plan": "plans", "project": "heads", "goal-state": "goals", "goal-report": "reports"}
    listed: dict[str, list[dict[str, Any]]] = {"rows": [], "plans": [], "heads": [], "goals": [], "reports": []}
    for row in rows:
        listed[kinds.get(row["kind"], "rows")].append(row)
    answer = {
        "ok": True,
        "command": "state intake",
        "repo": "o/r",
        "action": proc.returncode == 1,
        **{"outcomes": None, "projects": None, "overdue": [], **first},
        **listed,
        "notes": proc.stderr.splitlines(),
    }
    return subprocess.CompletedProcess(proc.args, proc.returncode, json.dumps(answer) + "\n", "")


def lines(found: Intake) -> list[dict[str, Any]]:
    """The answer as the JSON lines its old readers take"""
    return intake.lines(json.loads(present.render(found, present.Format.JSON, view=View.of(found))))


def text(found: Intake) -> list[str]:
    """The answer's text lines"""
    return present.render(found, present.Format.TEXT, view=View.of(found)).splitlines()


def reported(gathered: Mapping[str, Any]) -> dict[str, GoalReport]:
    """Spec 027's report as the read takes it, from the goals of a gather's JSON"""
    return {
        goal["id"]: GoalReport(
            goal["status"], goal["stalled"], goal["value_text"], goal["met_weeks"], goal["weeks_unserved"]
        )
        for goal in gathered["goals"]["goals"]
    }
