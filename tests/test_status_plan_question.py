"""#1680: a goal plan that also waits on a needs-decision question is that question's alone
in `shipmill status`, as fleet.py queue lists an item in QUESTION in no other kind (S-069-6)"""

from shipmill.ops.status_report import Issue, report

from .status_said import steps
from .test_status_picture import REPO, facts
from .test_status_plan_waits import URL, plan_row


def test_a_plan_with_a_question_waits_on_the_question_alone() -> None:
    found = report(facts(plan_row(23, 25), issues=[Issue(23, "NEEDS_DECISION")]))
    assert steps(found) == [
        ("answer", f"{REPO}#23", f"answer the question on {URL}/issues/23"),
        ("accept", f"{REPO}#25", "shipmill goal-plan answer 25 accept --by <login>"),
    ]
