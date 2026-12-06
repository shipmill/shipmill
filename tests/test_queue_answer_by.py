"""#2225, S-094-17: each `queue --json` record and `status --item N --json` carry `answer_by`,
an open goal plan's answer date from its own PLAN_STATE row, and null on every other record"""

import json
from types import ModuleType

import pytest

from shipmill import queue as queue_mod
from shipmill.item_status import Holder
from shipmill.status import Issue, Pull, Row

from .test_queue_plan_state import both, item_rows, plan, queue_rows, triaged_plan
from .test_status_item import NONE
from .test_status_picture import REPO, facts
from .test_status_plan_waits import INTAKE_STATE, intake_lines, load
from .test_watch_plans import WATCH_STATE


@pytest.fixture(scope="module")
def ws() -> ModuleType:
    return load(WATCH_STATE, "watch_state_queue_answer_by")


@pytest.fixture(scope="module")
def ist() -> ModuleType:
    return load(INTAKE_STATE, "intake_state_queue_answer_by")


@pytest.mark.parametrize(
    ("state", "note", "why"),
    [
        (
            "PLAN_OPEN",
            "waits on your answer; answer by 2026-12-20",
            "triaged as plan: waits on the maintainer's answer to the plan, answer by 2026-12-20",
        ),
        ("PLAN_OVERDUE", "answer by 2026-12-20", "triaged as plan: answer due 2026-12-20, overdue"),
        (
            "PLAN_OPEN",
            "edited after accept; answer by 2026-12-20",
            "triaged as plan, edited after accept: waits on the maintainer's answer to the plan again,"
            " answer by 2026-12-20",
        ),
        (
            "PLAN_OVERDUE",
            "edited after accept; answer by 2026-12-20",
            "triaged as plan, edited after accept: answer due 2026-12-20, overdue",
        ),
    ],
    ids=["open", "overdue", "edited", "edited-overdue"],
)
def test_s094_17_an_open_plan_carries_its_rows_answer_date(
    ws: ModuleType, ist: ModuleType, state: str, note: str, why: str
) -> None:
    text = intake_lines(plan(ist, 73, state, note, answer_by="2026-12-20"))
    queued, item = both(ws, text, triaged_plan(73), 73)
    assert queued == item  # both commands, the same code
    assert (queued["answer_by"], queued["why"], queued["holder"]) == ("2026-12-20", why, Holder.MAINTAINER.value)


def test_s094_17_a_plan_whose_unclear_accept_is_asked_still_carries_it(ws: ModuleType, ist: ModuleType) -> None:
    """NEEDS_DECISION: its conditions name the question, not the date, and the date stays"""
    text = intake_lines(
        plan(ist, 74, "PLAN_OPEN", "unclear accept asked; answer by 2026-12-20", answer_by="2026-12-20")
    )
    queued, item = both(ws, text, [Issue(74, "NEEDS_DECISION", verdict="plan")], 74)
    assert queued == item
    assert queued["answer_by"] == "2026-12-20" and "2026-12-20" not in str(queued["why"])


def test_s094_17_a_plan_placed_through_another_item_keeps_its_own_date(ws: ModuleType, ist: ModuleType) -> None:
    """Whatever its via: the plan waits on pull request #20, whose gate retry places it on
    attention, so the plan takes #20's line and why; its answer_by stays its own row's, and #20,
    a pull request, carries null"""
    text = intake_lines(plan(ist, 75, "PLAN_OPEN", "answer by 2026-12-20", answer_by="2026-12-20"))
    retry = Row("GATE_RETRY", "PRS_OPEN #20", "after 2026-12-06 07:00 UTC: 2 error ends in a row", False)
    issues = [Issue(75, "BLOCKED", note=f"waits on {REPO}#20:open", verdict="plan")]
    pulls = [Pull(20, False, "CLEAN", "main")]
    found = facts(*queue_rows(ws, text), Row("PRS_OPEN", REPO, "#20", False), retry, issues=issues, pulls=pulls)
    records = {n: i.record() for n, i in queue_mod.items(found, lambda _: NONE, None).items()}
    assert (records[75]["via"], records[75]["holder"]) == (20, Holder.ATTENTION.value)
    assert records[75]["answer_by"] == "2026-12-20"
    assert records[20]["answer_by"] is None


@pytest.mark.parametrize(
    ("state", "note", "hold"),
    [
        ("PLAN_HELD", "until 2027-01-05", ("2027-01-05", None)),
        ("PLAN_HOLD_MET", "hold met: v1.2.0; re-check due", ("release", "2026-12-01T00:00:00Z")),
        ("PLAN_REPLACED", "by #90", None),
        ("PLAN_ANSWERED", "edit", None),
        ("PLAN_ACCEPTED", "", None),
    ],
    ids=["held", "hold-met", "replaced", "sent-back", "accepted"],
)
def test_s094_17_a_plan_no_longer_open_carries_null(
    ws: ModuleType, ist: ModuleType, state: str, note: str, hold: tuple[str, str | None] | None
) -> None:
    text = intake_lines(plan(ist, 76, state, note, hold=hold))
    queued, item = both(ws, text, triaged_plan(76), 76)
    assert queued == item
    assert queued["answer_by"] is None


def test_s094_17_any_other_issue_and_a_pull_request_carry_null_and_every_record_the_key(
    ws: ModuleType, ist: ModuleType
) -> None:
    """The key is on every record of `queue --json`, issue and pull request alike, with the
    schema still 1; only the open plan's is a date"""
    text = intake_lines(plan(ist, 77, "PLAN_OPEN", "answer by 2026-12-20", answer_by="2026-12-20"))
    issues = [*triaged_plan(77), Issue(78, "NEEDS_DECISION"), Issue(79, "TRIAGED", verdict="opportunity")]
    found = facts(
        *queue_rows(ws, text),
        Row("PRS_OPEN", REPO, "#20", False),
        issues=issues,
        pulls=[Pull(20, False, "CLEAN", "main")],
    )
    printed = json.loads(json.dumps(queue_mod.queue(found, lambda _: NONE, None).record()))
    assert next(iter(printed)) == "schema" and printed["schema"] == 1
    assert {i["number"]: i["answer_by"] for i in printed["items"]} == {20: None, 77: "2026-12-20", 78: None, 79: None}


def test_s094_17_a_plan_row_left_out_for_an_unreadable_date_reads_null(
    ws: ModuleType, ist: ModuleType, capsys: pytest.CaptureFixture[str]
) -> None:
    """The --open-items read leaves out a plan line whose date can't be read (#2224), so queue's
    record of it is null; an --item read refuses the line instead"""
    text = intake_lines(
        plan(ist, 80, "PLAN_OPEN", "answer by soon", answer_by="soon"),
        plan(ist, 81, "PLAN_OPEN", "answer by 2026-12-20", answer_by="2026-12-20"),
    )
    found = facts(*queue_rows(ws, text), issues=[*triaged_plan(80), *triaged_plan(81)])
    got = queue_mod.items(found, lambda _: NONE, None)
    assert (got[80].answer_by, got[81].answer_by) == (None, "2026-12-20")
    assert "malformed" in capsys.readouterr().err
    with pytest.raises(ws.Refused, match="malformed"):
        item_rows(ws, text)


def test_s094_17_queue_reads_the_date_from_the_row_not_from_the_prose(ws: ModuleType, ist: ModuleType) -> None:
    """The row's date wins over a date the note's prose names, so a reader never depends on why"""
    text = intake_lines(plan(ist, 82, "PLAN_OPEN", "answer by 2027-02-01", answer_by="2026-12-20"))
    queued, item = both(ws, text, triaged_plan(82), 82)
    assert queued == item and queued["answer_by"] == "2026-12-20"
