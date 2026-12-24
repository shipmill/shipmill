"""#1724: an accepted goal plan whose kept existing items all have another parent gets no
children (D-114), so intake_state.py reads it PLAN_FILED at once. The watch carries it as a
report-only PLAN_FILED row, and the plans row reads PLAN_DONE once those items close. What
`status --item` read of it went with the command (#3048, D-205); without gh or the network"""

import datetime as dt
import json
from types import ModuleType

import pytest

from shipmill.domain.items import plan_rows
from shipmill.gate import Action, decide, parse_findings
from shipmill.state import intake as intake_module
from shipmill.status import Row

from .test_status_picture import REPO
from .test_status_plan_waits import BOT, intake_lines, load
from .test_watch_plans import WATCH_STATE

NOW = dt.datetime(2026, 10, 20, 12, tzinfo=dt.UTC)
UNANSWERED = "triaged as plan: waits on the maintainer's answer to the plan"
# intake_state.py's own note for it (tests/test_intake_plans.py's D-114 test locks the note)
ELSEWHERE = "nothing to file; another parent: #212, #213"


@pytest.fixture(scope="module")
def ws() -> ModuleType:
    return load(WATCH_STATE, "watch_state_status_plan_filed")


@pytest.fixture(scope="module")
def ist() -> ModuleType:
    return intake_module


def plan_line(ist: ModuleType, number: int, state: str, note: str, author: str = BOT, **kw: object) -> str:
    """intake_state.py's own --json line for a plan issue, as the watch reads it"""
    row = ist.PlanRow("G-1", state, "Plan for G-1", note, number, "plan", author, "NONE", **kw)
    return json.dumps(plan_rows.plan_json(row), sort_keys=True)


def filed_line(ist: ModuleType, number: int = 40, note: str = ELSEWHERE, author: str = BOT) -> str:
    return plan_line(ist, number, "PLAN_FILED", note, author, kept=("W-1", "W-2"), dropped=())


def rows_for(ws: ModuleType, text: str) -> list[Row]:
    """The watch's plan rows, as `shipmill status` parses its --json lines"""
    found = [*ws.plans_rows(text, REPO, BOT).rows, *ws.plans_waiting(text, REPO, BOT), *ws.plans_filed(text, REPO, BOT)]
    return [Row(r.state, r.subject, r.detail, bool(r.json()["agent"]), r.fix) for r in found]


def test_1724_the_watch_carries_an_unlinked_filed_plan_report_only(ws: ModuleType, ist: ModuleType) -> None:
    text = intake_lines(
        filed_line(ist),
        filed_line(ist, 41, "filed: #301; another parent: #214; dropped: W-3"),
        filed_line(ist, 42, "filed: #301, #302"),  # its items are its children: in no row
    )
    (row,) = ws.plans_filed(text, REPO, BOT)
    assert (row.state, row.subject) == ("PLAN_FILED", REPO)
    assert row.detail == "#40(another parent: #212, #213); #41(another parent: #214)"
    assert (row.action, row.json()["agent"], row.fix) == (False, False, None)
    # S-096-13 stands: the PLANS row lists no filed plan, so no session starts for one
    assert ws.plans_rows(text, REPO, BOT).rows == []
    assert "PLAN_FILED" not in ws.ACTION and "PLAN_FILED" not in ws.AGENT
    assert "PLAN_FILED" not in ws.SWEPT and all("PLAN_FILED" not in s for s in ws.TIERS.values())
    findings = parse_findings(json.dumps(row.json(), sort_keys=True) + "\n")
    assert decide(findings, [], None, NOW, dt.timedelta(hours=6)).action is Action.QUIET


def test_1724_the_plan_filed_row_trusts_a_plan_as_plan_open_does(ws: ModuleType, ist: ModuleType) -> None:
    outsider = intake_lines(filed_line(ist, author="drive-by"))
    assert ws.plans_filed(outsider, REPO, BOT) == []
    with pytest.raises(ws.Refused, match="malformed plan row"):
        ws.plans_filed(intake_lines(filed_line(ist, note="another parent: #212, x")), REPO, BOT)


def test_1724_once_its_work_closed_the_plans_row_reads_plan_done(ws: ModuleType, ist: ModuleType) -> None:
    done = plan_line(ist, 40, "PLAN_DONE", "work closed: W-1 #212 completed, W-2 #213 completed")
    rows = rows_for(ws, intake_lines(done))
    assert [(r.state, r.detail) for r in rows] == [("PLANS", "PLAN_DONE #40")]
