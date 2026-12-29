"""What `shipmill state intake` answers, for the tests of its readers: a run in this process with the gh
and uvx an environment's PATH holds, and an answer built from rows with no read"""

import datetime as dt
import io
import json
import subprocess
from collections.abc import Callable, Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

from shipmill import present
from shipmill.commands import Found, entry, state_intake
from shipmill.commands.state_intake import Asked, Intake, Sources
from shipmill.domain.items.goal_state_rows import GoalRow
from shipmill.domain.items.intake_rows import PLACED, Item
from shipmill.domain.items.plan_rows import Goal, GoalReport, PlanRow
from shipmill.domain.items.project_rows import Outcomes, ProjectRow, Projects
from shipmill.forge import gh_call
from shipmill.forge.intake_runs import Ahead
from shipmill.host.child import child_failure
from shipmill.policy.autonomy import Autonomy
from shipmill.views import View

from .moved_commands import Ran, command, ran

NOW = dt.datetime(2026, 10, 9, tzinfo=dt.UTC)


def answered(proc: subprocess.CompletedProcess[str]) -> subprocess.CompletedProcess[str]:
    """`shipmill state intake`'s run (spec 169, S-169-26) as its old readers take one: stdout the JSON line
    of the autonomy and the limits, then a line per row without the fields that don't apply to it; stderr
    the notes; a run that gave no result exits 2 (an unexpected failure's 1 is no answer), its stderr why.
    Moved here from `state/intake.py` by #3585, since only tests read it"""
    try:
        found = json.loads(proc.stdout)
    except ValueError:
        found = None
    if not isinstance(found, dict) or not whole(found) or proc.returncode not in (0, 1):
        why = (child_failure(proc) or "it printed no result").rstrip()
        return subprocess.CompletedProcess(proc.args, max(proc.returncode, 2), "", f"{why}\n")
    first, *rows = json_lines(found)
    out = "".join(f"{line}\n" for line in (json.dumps(first), *(json.dumps(row, sort_keys=True) for row in rows)))
    said = "".join(f"{note}\n" for note in found["notes"])
    return subprocess.CompletedProcess(proc.args, proc.returncode, out, said + (proc.stderr or ""))


ROWS = ("rows", "plans", "heads", "goals", "reports")  # the result's lists, in the order the lines came


def whole(found: dict[str, Any]) -> bool:
    """Whether the object is the command's result: its autonomy, its rows each with a state or, in the
    goals' report, a status, and its notes, so an answer of another shape is refused and never read as a
    repo with nothing to take in"""
    listed = [found.get(name, "") for name in ROWS]
    return (
        found.get("ok") is True
        and isinstance(found.get("autonomy"), str)
        and isinstance(found.get("rows"), list)
        and isinstance(found.get("notes"), list)
        and all(rows is None or isinstance(rows, list) for rows in listed)
        and all(
            isinstance(row, dict) and isinstance(row.get("state", row.get("status")), str)
            for rows in listed
            for row in rows or ()
        )
    )


def json_lines(found: dict[str, Any]) -> list[dict[str, Any]]:
    """The result's lines as the script printed them"""
    first: dict[str, Any] = {"autonomy": found["autonomy"]}
    for name in ("outcomes", "projects"):
        if found[name] is not None:
            first[name] = {key: value for key, value in found[name].items() if key != "home"}
    if found["overdue"]:
        first["overdue"] = found["overdue"]
    rows = [without(row, () if row["state"] in PLACED else OPENER, ("decided",)) for row in found["rows"]]
    rows += [without(row, (), PLAN_OPTIONAL) for row in found["plans"] or ()]
    rows += [{**row, "kind": "project"} for row in found["heads"] or ()]
    rows += [{**row, "kind": "goal-state"} for row in found["goals"] or ()]
    rows += [{**row, "kind": "goal-report"} for row in found["reports"] or ()]
    return [first, *rows]


OPENER = ("author", "association", "handed")  # a request's, which only a PLACED state's line had
PLAN_OPTIONAL = ("kept", "dropped", "follows", "missing", "hold", "answer_by")


def without(row: dict[str, Any], never: tuple[str, ...], null: tuple[str, ...]) -> dict[str, Any]:
    """The row less the fields it never had, and those null where they don't apply"""
    return {k: v for k, v in row.items() if k not in never and not (k in null and v is None)}


def in_process(words: Sequence[str], here: Path | None = None) -> subprocess.CompletedProcess[str]:
    """`shipmill state intake <words>` run in this process on the checkout here, the working folder when
    None, as its old readers take it (answered). Its output is its own, never this process's streams"""
    out, err = io.StringIO(), io.StringIO()
    place = () if here is None else ("--repo", str(here))
    found = Found(("state", "intake"), "state_intake", (*place, *words))
    code = entry.execute(found, out, err)
    words_run = ["shipmill", "state", "intake", *words]
    return answered(subprocess.CompletedProcess(words_run, code, out.getvalue(), err.getvalue()))


def intake_run(cwd: Path, env: Mapping[str, str], *words: str) -> subprocess.CompletedProcess[str]:
    """`shipmill state intake <words>` on the checkout cwd, its children run with env, as its old readers
    take it: the first JSON line, a line per row, the notes on stderr"""
    with gh_call.environment(env):
        return in_process(words, cwd)


def intake_text(cwd: Path, env: Mapping[str, str], *words: str) -> subprocess.CompletedProcess[str]:
    """intake_run, as the text a person reads, its notes the first lines; a refusal as intake_run's"""
    with gh_call.environment(env):
        done = ran("state", "intake", "--repo", str(cwd), *words, "--text")
    printed = subprocess.CompletedProcess(["shipmill", "state", "intake", *words], done.code, done.out, done.err)
    return printed if done.code in (0, 1) else answered(printed)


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
    return json_lines(json.loads(present.render(found, present.Format.JSON, view=View.of(found))))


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
