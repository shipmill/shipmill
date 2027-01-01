"""#1787: the watch's report-only PLAN_FILED row (#1724) is placed in the plain `shipmill
status` summary, as PLAN_OPEN is (S-009-13): it is never a notice. Such a plan waits
on its open items, never on the maintainer, so the summary is silent about it and `status
--item` reads it; without gh or the network"""

from types import ModuleType

import pytest

from shipmill.domain.gate.status_report import StatusVerdict
from shipmill.ops.status_report import Issue, report

from . import watch_out
from .status_said import notices, problems, steps
from .test_3967_status_answer import where
from .test_status_picture import REPO, facts
from .test_status_plan_filed import filed_line, rows_for
from .test_status_plan_waits import intake_lines


@pytest.fixture(scope="module")
def ws() -> ModuleType:
    return watch_out


def test_1787_a_plan_filed_row_adds_no_step_and_no_notice(ws: ModuleType) -> None:
    rows = rows_for(ws, intake_lines(filed_line()))
    assert [r.state for r in rows] == ["PLAN_FILED"]
    issues = [Issue(40, "TRIAGED", verdict="plan", proposal=True), Issue(212, "NEEDS_PR")]
    found = report(facts(*rows, issues=issues))
    assert notices(found) == problems(found) == []  # S-009-13: placed, and silent: the plan waits on its work
    assert where(found) == {40: f"item {REPO}#212", 212: "next build"}
    # not the maintainer's: nothing WAITS ON YOU, as PLAN_OPEN brings
    assert steps(found) == [] and report(facts(*rows)).verdict is StatusVerdict.IDLE
