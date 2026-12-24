"""#2225, S-094-17: an open goal plan's answer date comes from its own PLAN_STATE part, as tier
7's sweep prints it (watch_state.py's plans_open) and item_status.answer_dates reads it for the
gate's walk, which gives each issue its `answer_by`; every other plan has none. `queue --json`'s
and `status --item N --json`'s records went with those commands (#3048, D-205)"""

import json
from types import ModuleType

import pytest

from shipmill import item_status
from shipmill.domain.items import plan_rows
from shipmill.state import intake as intake_module
from shipmill.status import Row

from .test_status_picture import REPO, facts
from .test_status_plan_waits import BOT, intake_lines, load
from .test_watch_plans import WATCH_STATE


@pytest.fixture(scope="module")
def ws() -> ModuleType:
    return load(WATCH_STATE, "watch_state_queue_answer_by")


@pytest.fixture(scope="module")
def ist() -> ModuleType:
    return intake_module


def plan(
    ist: ModuleType,
    number: int,
    state: str,
    note: str,
    hold: tuple[str, str | None] | None = None,
    answer_by: str | None = None,
) -> str:
    """intake_state.py's own --json line for a plan issue"""
    row = ist.PlanRow("G-1", state, "SECRET plan", note, number, "plan", BOT, "NONE", hold=hold, answer_by=answer_by)
    return json.dumps(plan_rows.plan_json(row), sort_keys=True)


def dates(ws: ModuleType, text: str) -> dict[int, str]:
    """The answer dates the walk reads from tier 7's plan rows"""
    rows = [Row(r.state, r.subject, r.detail, bool(r.json()["agent"]), r.fix) for r in ws.plans_open(text, REPO, BOT)]
    return item_status.answer_dates(facts(*rows))


@pytest.mark.parametrize(
    ("state", "note"),
    [
        ("PLAN_OPEN", "waits on your answer; answer by 2026-12-20"),
        ("PLAN_OVERDUE", "answer by 2026-12-20"),
        ("PLAN_OPEN", "edited after accept; answer by 2026-12-20"),
        ("PLAN_OVERDUE", "edited after accept; answer by 2026-12-20"),
    ],
    ids=["open", "overdue", "edited", "edited-overdue"],
)
def test_s094_17_an_open_plan_carries_its_rows_answer_date(
    ws: ModuleType, ist: ModuleType, state: str, note: str
) -> None:
    assert dates(ws, intake_lines(plan(ist, 73, state, note, answer_by="2026-12-20"))) == {73: "2026-12-20"}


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
    assert dates(ws, intake_lines(plan(ist, 76, state, note, hold=hold))) == {}


def test_s094_17_only_the_open_plans_carry_a_date(ws: ModuleType, ist: ModuleType) -> None:
    text = intake_lines(
        plan(ist, 77, "PLAN_OPEN", "answer by 2026-12-20", answer_by="2026-12-20"),
        plan(ist, 78, "PLAN_HELD", "until release", hold=("release", None)),
    )
    assert dates(ws, text) == {77: "2026-12-20"}


def test_s094_17_the_date_comes_from_the_row_not_from_the_prose(ws: ModuleType, ist: ModuleType) -> None:
    """The row's date wins over a date the note's prose names, so a reader never depends on why"""
    text = intake_lines(plan(ist, 82, "PLAN_OPEN", "answer by 2027-02-01", answer_by="2026-12-20"))
    assert dates(ws, text) == {82: "2026-12-20"}
