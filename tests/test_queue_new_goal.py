"""#2068: spec 094's records (item_records) read an opportunity accepted for a new goal as `status --item` does (#2009):
its goal proposal holds it, not the maintainer's accept or decline"""

import json
from types import ModuleType

import pytest

from shipmill.item_records import items
from shipmill.model import Holder, ItemRef
from shipmill.status import Facts, Issue, Row

from .test_status_item import NONE
from .test_status_picture import REPO, facts
from .test_status_plan_waits import BOT, INTAKE_STATE, intake_lines, load
from .test_triage_off_milestone import SCRIPT as TRIAGE_STATE
from .test_triage_state import proposed_goal, read_proposal
from .test_watch_goal_states import opportunity
from .test_watch_plans import WATCH_STATE


@pytest.fixture(scope="module")
def ws() -> ModuleType:
    return load(WATCH_STATE, "watch_state_queue_new_goal")


@pytest.fixture(scope="module")
def ist() -> ModuleType:
    return load(INTAKE_STATE, "intake_state_queue_new_goal")


@pytest.fixture(scope="module")
def ts() -> ModuleType:
    return load(TRIAGE_STATE, "triage_state_queue_new_goal")


def open_items(ws: ModuleType, ist: ModuleType, ts: ModuleType) -> Facts:
    """The facts of an --open-items read, as `queue` reads them: the PLANS row and the
    OPPORTUNITY_STATE row (#2098), and no other row only an --item read prints (no GOAL_STATE)"""
    lines = intake_lines(
        opportunity(ist, 1445, "GOAL_PROPOSED", "goal proposal #2043 waits on your answer"),
        opportunity(ist, 1882, "GOAL_PROPOSAL_DUE", "open its goal proposal"),
    )
    read = [*ws.plans_rows(lines, REPO, BOT).rows, *ws.open_item_states(lines, REPO, BOT)]
    rows = [Row(r.state, r.subject, r.detail, bool(r.json()["agent"]), r.fix) for r in read]
    assert {r.state for r in rows} == {"PLANS", "OPPORTUNITY_STATE"}
    issues = [
        Issue(1445, "TRIAGED", verdict="opportunity", proposal=True, parent=ItemRef(REPO, 2043)),
        Issue(1882, "TRIAGED", verdict="opportunity", proposal=True),
        Issue(2043, "TRIAGED", note=read_proposal(ts, proposed_goal(BOT, "NONE"))[1]),  # the App's (#2073)
        Issue(45, "TRIAGED", verdict="opportunity", proposal=True),
    ]
    return facts(*rows, issues=issues)


def records(found: Facts) -> dict[int, dict[str, object]]:
    got = items(found, lambda _: NONE, None)
    return {n: json.loads(json.dumps(r.record())) for n, r in got.items()}


def test_2068_an_opportunity_whose_goal_proposal_is_open_waits_on_the_proposal(
    ws: ModuleType, ist: ModuleType, ts: ModuleType
) -> None:
    got = records(open_items(ws, ist, ts))[1445]
    assert got["accept"] is None
    assert got["holder"] == Holder.MAINTAINER.value
    assert (
        got["why"] == "triaged as opportunity and accepted for a new goal: its goal proposal #2043 waits on your answer"
    )
    assert got["clears"] == "answer goal proposal #2043; shipmill status --item 2043 says what holds it"


def test_2068_an_opportunity_whose_goal_proposal_is_due_reads_as_status_item_says(
    ws: ModuleType, ist: ModuleType, ts: ModuleType
) -> None:
    got = records(open_items(ws, ist, ts))[1882]
    assert got["accept"] is None
    assert got["holder"] == Holder.AGENT.value
    assert (
        got["why"] == "triaged as opportunity and accepted for a new goal: waits on a session to open its goal proposal"
    )


def test_2068_an_opportunity_waiting_for_its_answer_keeps_accept(
    ws: ModuleType, ist: ModuleType, ts: ModuleType
) -> None:
    got = records(open_items(ws, ist, ts))[45]
    assert (got["accept"], got["holder"]) == ("opportunity", Holder.MAINTAINER.value)
    assert got["why"] == "triaged as opportunity: waits on the maintainer to accept or decline it"
