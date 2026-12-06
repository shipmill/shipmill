"""#2224: `queue` reads a goal plan and a project head as `status --item` does (S-094-8): a
held plan postponed until its condition (S-098-13), an open plan with its answer date and an
overdue one past it (S-106-25), and a head by its project state, from the PLAN_HELD,
PLAN_STATE, and PROJECT_STATE rows the --open-items read builds from the same intake run"""

import json
from types import ModuleType
from typing import Any

import pytest

from shipmill import queue as queue_mod
from shipmill.item_status import Holder
from shipmill.status import Facts, Issue, Row

from .test_status_item import NONE
from .test_status_picture import REPO, facts
from .test_status_plan_waits import BOT, INTAKE_STATE, intake_lines, load
from .test_watch_goal_states import first, head
from .test_watch_plans import WATCH_STATE


@pytest.fixture(scope="module")
def ws() -> ModuleType:
    return load(WATCH_STATE, "watch_state_queue_plan_state")


@pytest.fixture(scope="module")
def ist() -> ModuleType:
    return load(INTAKE_STATE, "intake_state_queue_plan_state")


def plan(
    ist: ModuleType,
    number: int,
    state: str,
    note: str,
    hold: tuple[str, str | None] | None = None,
    answer_by: str | None = None,
    author: str = BOT,
    association: str = "NONE",
) -> str:
    """intake_state.py's own --json line for a plan issue"""
    row = ist.PlanRow(
        "G-1", state, "SECRET plan", note, number, "plan", author, association, hold=hold, answer_by=answer_by
    )
    return json.dumps(ist.plan_json(row), sort_keys=True)


def as_rows(found: list[Any]) -> list[Row]:
    return [Row(r.state, r.subject, r.detail, bool(r.json()["agent"]), r.fix) for r in found]


def queue_rows(ws: ModuleType, text: str, trusted_only: bool = False) -> list[Row]:
    """The intake rows of an --open-items read, as watch_state.py's item_rows builds them"""
    return as_rows(
        [
            *ws.plans_rows(text, REPO, BOT, trusted_only).rows,
            *ws.plans_filed(text, REPO, BOT, trusted_only),
            *ws.open_item_states(text, REPO, BOT, trusted_only),
        ]
    )


def item_rows(ws: ModuleType, text: str) -> list[Row]:
    """The intake rows of an --item read, as watch_state.py's item_rows builds them"""
    return as_rows(
        [
            *ws.plans_rows(text, REPO, BOT).rows,
            *ws.plans_held(text, REPO, BOT),
            *ws.plans_filed(text, REPO, BOT),
            *ws.item_states(text, REPO, BOT),
        ]
    )


def record(found: Facts, number: int) -> dict[str, object]:
    """The record of item number: queue's, and status --item --json's placing (cli.py builds it
    with the same queue.items), with its conditions"""
    got = queue_mod.items(found, lambda _: NONE, None, [number])[number]
    return {**got.placing(), "conditions": [c.record() for c in got.conditions]}


def both(ws: ModuleType, text: str, issues: list[Issue], number: int) -> tuple[dict[str, object], dict[str, object]]:
    queued = facts(*queue_rows(ws, text), issues=issues)
    item = facts(*item_rows(ws, text), issues=issues)
    return record(queued, number), record(item, number)


def triaged_plan(number: int) -> list[Issue]:
    return [Issue(number, "TRIAGED", verdict="plan")]


def test_s094_8_s098_13_queue_reads_a_held_plan_postponed_as_status_item_does(ws: ModuleType, ist: ModuleType) -> None:
    text = intake_lines(plan(ist, 70, "PLAN_HELD", "until 2027-01-05", hold=("2027-01-05", None)))
    queued, item = both(ws, text, triaged_plan(70), 70)
    assert queued == item
    assert (queued["holder"], queued["accept"], queued["why"]) == (
        Holder.POSTPONED.value,
        "plan",  # the verdict the maintainer still answers, as status --item gives it
        "held until 2027-01-05",
    )


def test_s094_8_s098_13_queue_reads_a_hold_met_plan_as_the_agents(ws: ModuleType, ist: ModuleType) -> None:
    met = plan(ist, 71, "PLAN_HOLD_MET", "hold met: v1.2.0; re-check due", hold=("release", "2026-12-01T00:00:00Z"))
    queued, item = both(ws, intake_lines(met), triaged_plan(71), 71)
    assert queued == item and queued["holder"] == Holder.AGENT.value


def test_s094_8_s098_13_queue_reads_a_rechecked_plan_as_the_maintainers(ws: ModuleType, ist: ModuleType) -> None:
    rechecked = plan(
        ist, 72, "PLAN_OPEN", "hold met: v1.2.0", hold=("release", "2026-12-01T00:00:00Z"), answer_by="2026-12-15"
    )
    queued, item = both(ws, intake_lines(rechecked), triaged_plan(72), 72)
    assert queued == item
    assert (queued["holder"], queued["why"]) == (
        Holder.MAINTAINER.value,
        "triaged as plan: waits on the maintainer's answer to the plan, answer by 2026-12-15",
    )


def test_s094_8_s106_25_queue_gives_an_open_plan_its_answer_date(ws: ModuleType, ist: ModuleType) -> None:
    opened = plan(ist, 73, "PLAN_OPEN", "waits on your answer; answer by 2026-12-20", answer_by="2026-12-20")
    queued, item = both(ws, intake_lines(opened), triaged_plan(73), 73)
    assert queued == item
    assert queued["why"] == "triaged as plan: waits on the maintainer's answer to the plan, answer by 2026-12-20"


def test_s094_8_s106_25_queue_reads_an_overdue_plan_as_overdue(ws: ModuleType, ist: ModuleType) -> None:
    late = plan(ist, 74, "PLAN_OVERDUE", "answer by 2026-11-20", answer_by="2026-11-20")
    queued, item = both(ws, intake_lines(late), triaged_plan(74), 74)
    assert queued == item
    assert (queued["holder"], queued["why"]) == (
        Holder.MAINTAINER.value,
        "triaged as plan: answer due 2026-11-20, overdue",
    )


def test_s094_8_s106_25_queue_reads_a_project_head_by_its_state(ws: ModuleType, ist: ModuleType) -> None:
    room = first(ist, active=1, limit=2)
    text = "\n".join(
        [
            room,
            head(ist, 53, "PROJECT_HELD", "labelled held"),
            head(ist, 55, "PROJECT_CLOSING", "no cleanup listed", check=72),
        ]
    )
    issues = [Issue(53, "BLOCKED", note="project #53 held"), Issue(55, "TRIAGED")]
    queued, item = both(ws, text + "\n", issues, 53)
    assert queued == item and queued["why"] == "held: held by the maintainer"
    queued, item = both(ws, text + "\n", issues, 55)
    assert queued == item and queued["why"] == "closing: its work is done, and check #72 waits to be run"


def test_s094_8_queue_takes_no_outsiders_plan_state(ws: ModuleType, ist: ModuleType) -> None:
    """D-16: an outsider's held or dated plan adds no part to the --open-items read, as an
    --item read's rows add none"""
    text = intake_lines(
        plan(ist, 75, "PLAN_HELD", "until release", hold=("release", None), author="drive-by"),
        plan(ist, 76, "PLAN_OPEN", "answer by 2026-12-20", answer_by="2026-12-20", author="drive-by"),
    )
    assert {r.state for r in queue_rows(ws, text)} & {"PLAN_HELD", "PLAN_STATE"} == set()
    trusted = intake_lines(
        plan(ist, 75, "PLAN_HELD", "until release", hold=("release", None), author="ana", association="OWNER")
    )
    assert "PLAN_HELD" in {r.state for r in queue_rows(ws, trusted)}
    assert "PLAN_HELD" not in {r.state for r in queue_rows(ws, trusted, trusted_only=True)}


def test_2224_an_unreadable_plan_line_leaves_the_open_items_read_standing(
    ws: ModuleType, ist: ModuleType, capsys: pytest.CaptureFixture[str]
) -> None:
    """A plan line whose state part can't be read is left out of the --open-items read's rows
    (its item reads as triage reads it, as before), said on stderr; the other plans still read,
    and an --item read still refuses it"""
    bad_hold = plan(ist, 77, "PLAN_HELD", "until someday", hold=("someday soon", None))
    bad_date = plan(ist, 78, "PLAN_OPEN", "answer by soon", answer_by="soon")
    good = plan(ist, 79, "PLAN_HELD", "until release", hold=("release", None))
    text = intake_lines(bad_hold, bad_date, good)
    rows = {r.state: r.detail for r in ws.open_item_states(text, REPO, BOT)}
    assert rows == {"PLAN_HELD": "#79 until release"}
    said = capsys.readouterr().err.splitlines()
    assert len(said) == 2 and all("malformed" in line and "--open-items" in line for line in said)
    with pytest.raises(ws.Refused, match="malformed"):
        ws.plans_held(text, REPO, BOT)
    with pytest.raises(ws.Refused, match="malformed"):
        ws.item_states(text, REPO, BOT)
