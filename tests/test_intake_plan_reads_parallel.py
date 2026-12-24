"""#1995: intake_state.py --plans reads the accepted plans' filings (their items, the existing
items' parents, and how the items closed) beside each other, and builds the rows one after
another in the plans' order: the rows, and a failed read's message, are the serial run's. Run on
a fake gh that answers each read after a delay and counts the reads it answers at once"""

import os
import threading
import time
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from shipmill.commands import state_intake
from shipmill.domain.items import intake_rows
from shipmill.forge.intake_runs import graphql_or_unreadable
from shipmill.scripts import gh_call

from . import plans
from .test_intake_plans import BOT, GOALS, PLANS_NOW, Fake, carrier, full_plan, ist, open_plan, owner

__all__ = ["ist"]  # the module fixture

# plan number: (its goal, its existing item W-1, how long its items read takes)
PLANS = {20: ("G-1", 212, 0.3), 21: ("G-2", 213, 0.2), 22: ("G-3", 214, 0.05)}
DECLINED = open_plan(19, owner("decline", 9), state="CLOSED", reason="NOT_PLANNED")


def filed(plan: int) -> list[dict[str, Any]]:
    """W-2 and W-3 of the plan, filed as issues of this repo"""
    return [{**carrier(plan * 10 + k, f"W-{k}"), "body": plans.item(plan, f"W-{k}")} for k in (2, 3)]


class Plans(Fake):
    """Three accepted plans and a declined one; #22's items all closed. A plan in fail answers
    its items read with GraphQL errors"""

    def __init__(self, fail: frozenset[int] = frozenset()) -> None:
        accepted = [
            open_plan(n, owner("accept", 10), body=full_plan(goal).replace("#212", f"#{existing}"))
            for n, (goal, existing, _) in PLANS.items()
        ]
        done = {n: ("CLOSED", "COMPLETED") for n in (214, 222, 223)}
        parents = {existing: ("o/r", n) for n, (_, existing, _) in PLANS.items()}
        super().__init__(plans=[DECLINED, *accepted], states=done, parents=parents)
        self.fail = fail
        self.lock = threading.Lock()
        self.reading = 0
        self.most = 0

    def __call__(self, query: str, variables: dict[str, Any]) -> dict[str, Any]:
        if "planItems: subIssues" not in query:
            return super().__call__(query, variables)
        number = int(variables["number"])
        with self.lock:
            self.reading += 1
            self.most = max(self.most, self.reading)
        time.sleep(PLANS[number][2])
        with self.lock:
            self.reading -= 1
        if number in self.fail:
            return {"errors": [{"message": f"boom {number}"}]}
        (plan_issue,) = [p for p in self.plans if p["number"] == number]
        subs = {"pageInfo": {"hasNextPage": False}, "nodes": filed(number)}
        repo_issue = {"number": number, "body": plan_issue["body"], "planItems": subs}
        return {"data": {"repository": {"issue": repo_issue}}}


def plan_rows(ist: ModuleType, fake: Plans, plan_reads: int) -> list[Any]:
    intake = ist.fetch(
        "o/r",
        label="opportunity",
        accepted="planned",
        marker="Triage:",
        skip=set(intake_rows.SKIP_LABELS),
        categories=None,
        autonomy="propose",
        run=fake,
    )
    found: list[Any] = ist.fetch_plans(
        "o/r",
        intake,
        now=PLANS_NOW,
        goals=lambda: [ist.Goal(i, t) for i, t in GOALS],
        marker="Triage:",
        bot_login=BOT,
        wip=None,
        room=lambda limit: 1,
        run=fake,
        plan_reads=plan_reads,
    )
    return found


def test_1995_the_plan_rows_are_the_serial_reads(ist: ModuleType) -> None:
    serial = Plans()
    rows = plan_rows(ist, serial, 1)
    assert serial.most == 1
    states = {r.number: (r.state, r.note) for r in rows if r.kind == "plan"}
    assert states[19][0] == "PLAN_DECLINED"  # no filing read
    assert states[20][0] == states[21][0] == "PLAN_FILED"
    assert states[22] == (
        "PLAN_DONE",
        "work closed: W-1 #214 completed, W-2 #222 completed, W-3 #223 completed",
    )
    beside = Plans()
    assert plan_rows(ist, beside, state_intake.PLAN_READS) == rows
    assert beside.most == 3  # every accepted plan's items read at once
    assert sorted(beside.asked) == sorted(serial.asked)  # each read once, none the serial run didn't make


@pytest.mark.parametrize("fail", [frozenset({21, 22}), frozenset({22}), frozenset({20, 22})])
def test_1995_a_failed_filing_read_stops_with_the_serial_runs_message(
    ist: ModuleType, fail: frozenset[int], capsys: pytest.CaptureFixture[str]
) -> None:
    with pytest.raises(SystemExit) as serial:
        plan_rows(ist, Plans(fail), 1)
    said = capsys.readouterr()
    first = min(fail)
    assert f"boom {first}" in said.err and said.err.count("error: ") == 1
    with pytest.raises(SystemExit) as beside:
        plan_rows(ist, Plans(fail), state_intake.PLAN_READS)  # #22 fails first in time, and is read last
    assert beside.value.code == serial.value.code == 2
    assert capsys.readouterr() == said


def test_1995_a_failed_hold_read_writes_ghs_stderr_and_exits_2(
    ist: ModuleType, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """graphql_or_unreadable's refusal writes through errors() too: a failed gh run that isn't an
    unreadable item still writes gh's stderr and exits 2, not a TypeError; a 401, since
    gh_call.py runs a 5xx once more and notes it (S-011-11)"""
    gh = tmp_path / "gh"
    gh.write_text("#!/bin/sh\necho 'gh: HTTP 401' >&2\nexit 1\n", encoding="utf-8")
    gh.chmod(0o755)
    env = {**os.environ, "PATH": f"{tmp_path}{os.pathsep}{os.environ.get('PATH', '')}"}
    env["XDG_STATE_HOME"] = str(tmp_path / "host-state")  # spec 155: its gh runs on the test's own ledger
    # ist, the script loaded by its path, called in this process; its gh found on env's PATH (#3141)
    with gh_call.environment(env), pytest.raises(SystemExit) as exited:
        ist.refusing(graphql_or_unreadable)(gh_call.run, "query { viewer { login } }", {})
    assert (exited.value.code, capsys.readouterr().err) == (2, "gh: HTTP 401\n")
