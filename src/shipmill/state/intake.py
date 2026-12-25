"""The intake read as its old readers still take it, for the watch, the queue and the moves: the rules
of `domain` and the reads of `forge`, imported back under the names they had here, an input one refuses
ending the run, and `shipmill state intake`'s answer as the JSON lines it printed before spec 169
(answered, in_process). The command is `commands/state_intake.py`, whose docstring is its usage.
"""

import contextlib
import functools
import io
import json
import subprocess
import sys
from collections.abc import Callable, Iterator, Sequence
from pathlib import Path
from typing import Any

from shipmill import script_commands
from shipmill.domain.items import intake_answers, plan_answers
from shipmill.domain.items.intake_answers import NEW_GOAL as NEW_GOAL
from shipmill.domain.items.intake_rows import PLACED
from shipmill.domain.items.intake_text import IntakeStopped
from shipmill.domain.items.item_rules import is_check as is_check
from shipmill.domain.items.plan_answers import plan_pair as plan_pair


@contextlib.contextmanager
def failing() -> Iterator[None]:
    """A lifted rule's or read's refusal (intake_text.IntakeStopped) as this read's fail: its line
    on stderr, or gh's own for a gh run that failed, and exit 2"""
    try:
        yield
    except IntakeStopped as stopped:
        sys.stderr.write(stopped.said)
        raise SystemExit(2) from None


def refusing[**Params, Found](lifted: Callable[Params, Found]) -> Callable[Params, Found]:
    """A lifted function as its callers from outside this module took it when it lived here: input
    it refuses ends the run (failing)"""

    @functools.wraps(lifted)
    def called(*args: Params.args, **kwargs: Params.kwargs) -> Found:
        with failing():
            return lifted(*args, **kwargs)

    return called


def past_marker[Found](lifted: Callable[..., Found], at: int | None = None) -> Callable[..., Found]:
    """refusing, for a lifted function whose callers hand it the `--marker` prefix, by name or as
    their argument number `at`: nothing reads it since spec 160, so the lifted function takes none"""
    guarded = refusing(lifted)

    @functools.wraps(lifted)
    def called(*args: Any, **kwargs: Any) -> Found:
        if at is not None and len(args) > at:
            args = (*args[:at], *args[at + 1 :])
        kwargs.pop("marker", None)
        return guarded(*args, **kwargs)

    return called


accept_goal = past_marker(intake_answers.accept_goal, 1)
decline_reason = past_marker(intake_answers.decline_reason, 1)
plan_answer = past_marker(plan_answers.plan_answer, 2)
relayed_answer = past_marker(intake_answers.relayed_answer, 2)
stop_reason = past_marker(intake_answers.stop_reason, 2)


def answered(proc: subprocess.CompletedProcess[str]) -> subprocess.CompletedProcess[str]:
    """`shipmill state intake`'s run (spec 169, S-169-26) as its old readers take one: stdout the JSON line
    of the autonomy and the limits, then a line per row without the fields that don't apply to it; stderr
    the notes; a run that gave no result exits 2 (an unexpected failure's 1 is no answer), its stderr why"""
    try:
        answer = json.loads(proc.stdout)
    except ValueError:
        answer = None
    if not isinstance(answer, dict) or not whole(answer) or proc.returncode not in (0, 1):
        why = (script_commands.child_failure(proc) or "it printed no result").rstrip()
        return subprocess.CompletedProcess(proc.args, max(proc.returncode, 2), "", f"{why}\n")
    first, *found = lines(answer)
    out = "".join(f"{line}\n" for line in (json.dumps(first), *(json.dumps(row, sort_keys=True) for row in found)))
    said = "".join(f"{note}\n" for note in answer["notes"])
    return subprocess.CompletedProcess(proc.args, proc.returncode, out, said + (proc.stderr or ""))


ROWS = ("rows", "plans", "heads", "goals", "reports")  # the result's lists, in the order the lines came


def whole(answer: dict[str, Any]) -> bool:
    """Whether the object is the command's result: its autonomy, its rows each with a state or, in the
    goals' report, a status, and its notes, so an answer of another shape is refused and never read as a
    repo with nothing to take in"""
    listed = [answer.get(name, "") for name in ROWS]
    return (
        answer.get("ok") is True
        and isinstance(answer.get("autonomy"), str)
        and isinstance(answer.get("rows"), list)
        and isinstance(answer.get("notes"), list)
        and all(rows is None or isinstance(rows, list) for rows in listed)
        and all(
            isinstance(row, dict) and isinstance(row.get("state", row.get("status")), str)
            for rows in listed
            for row in rows or ()
        )
    )


def lines(answer: dict[str, Any]) -> list[dict[str, Any]]:
    """The result's lines as the script printed them"""
    first: dict[str, Any] = {"autonomy": answer["autonomy"]}
    for name in ("outcomes", "projects"):
        if answer[name] is not None:
            first[name] = {key: value for key, value in answer[name].items() if key != "home"}
    if answer["overdue"]:
        first["overdue"] = answer["overdue"]
    found = [without(row, () if row["state"] in PLACED else OPENER, ("decided",)) for row in answer["rows"]]
    found += [without(row, (), PLAN_OPTIONAL) for row in answer["plans"] or ()]
    found += [{**row, "kind": "project"} for row in answer["heads"] or ()]
    found += [{**row, "kind": "goal-state"} for row in answer["goals"] or ()]
    found += [{**row, "kind": "goal-report"} for row in answer["reports"] or ()]
    return [first, *found]


OPENER = ("author", "association", "handed")  # a request's, which only a PLACED state's line had
PLAN_OPTIONAL = ("kept", "dropped", "follows", "missing", "hold", "answer_by")


def without(row: dict[str, Any], never: tuple[str, ...], null: tuple[str, ...]) -> dict[str, Any]:
    """The row less the fields it never had, and those null where they don't apply"""
    return {k: v for k, v in row.items() if k not in never and not (k in null and v is None)}


def in_process(words: Sequence[str], here: Path | None = None) -> subprocess.CompletedProcess[str]:
    """`shipmill state intake <words>` run in this process on the checkout here, the working folder when
    None, as its old readers take it (answered). Its output is its own, never this process's streams"""
    from shipmill.commands import Found, entry  # noqa: PLC0415 - the runner loads the views, which few callers need

    out, err = io.StringIO(), io.StringIO()
    place = () if here is None else ("--repo", str(here))
    found = Found(("state", "intake"), "state_intake", (*place, *words))
    code = entry.execute(found, out, err)
    ran = ["shipmill", "state", "intake", *words]
    return answered(subprocess.CompletedProcess(ran, code, out.getvalue(), err.getvalue()))
