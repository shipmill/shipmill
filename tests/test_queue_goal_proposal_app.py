"""#2073: an opportunity issue under an open goal proposal reads "accepted for a new goal"
(GOAL_PROPOSED) only when the App (the --bot-login) opened that proposal, as intake_state.py
reads it (S-106-24); under any other proposal it keeps its own reading, and `queue` and
`status --item` agree on it (S-094-8). #2098: and only when intake_state.py reads the
opportunity itself accepted with `accept new goal` (its GOAL_PROPOSED), which the --open-items
read carries on its OPPORTUNITY_STATE row"""

import json
from types import ModuleType
from typing import Any

import pytest

from shipmill import queue as queue_mod
from shipmill.model import Holder, ItemRef
from shipmill.status import Facts, Issue, Row

from .test_status_item import NONE
from .test_status_picture import REPO, facts
from .test_status_plan_waits import BOT, INTAKE_STATE, intake_lines, load
from .test_triage_off_milestone import SCRIPT as TRIAGE_STATE
from .test_triage_state import proposed_goal, read_proposal
from .test_watch_goal_states import opportunity
from .test_watch_plans import WATCH_STATE

OPPORTUNITY = 1445
PROPOSAL = 2043
UNACCEPTED = "triaged as opportunity: waits on the maintainer to accept or decline it"
DUE = "triaged as opportunity and accepted for a new goal: waits on a session to open its goal proposal"
PROPOSED = f"triaged as opportunity and accepted for a new goal: its goal proposal #{PROPOSAL} waits on your answer"
INTO = "triaged as opportunity and accepted into G-1: waits on G-1's next plan to take it"


@pytest.fixture(scope="module")
def ws() -> ModuleType:
    return load(WATCH_STATE, "watch_state_queue_goal_proposal_app")


@pytest.fixture(scope="module")
def ist() -> ModuleType:
    return load(INTAKE_STATE, "intake_state_queue_goal_proposal_app")


@pytest.fixture(scope="module")
def ts() -> ModuleType:
    return load(TRIAGE_STATE, "triage_state_queue_goal_proposal_app")


def proposal_line(ist: ModuleType) -> str:
    """intake_state.py's GOAL_PROPOSED goal row for the open proposal (it lists a trusted
    author's proposal, the App's or a person's)"""
    row = ist.GoalRow(None, "GOAL_PROPOSED", "SECRET", "waits on your answer", "maintainer", None, PROPOSAL)
    return json.dumps(ist.goal_json(row))


def both_reads(ws: ModuleType, ts: ModuleType, opener: str, association: str, *lines: str) -> tuple[Facts, Facts]:
    """The facts of `queue`'s --open-items read (the PLANS row and, #2098, the OPPORTUNITY_STATE
    row) and of `status --item`'s read (its --item rows too), with the triage lines of the
    opportunity, under the proposal, and of the proposal as triage_state.py reads one opener's"""
    _, note = read_proposal(ts, proposed_goal(opener, association))
    issues = [
        Issue(OPPORTUNITY, "TRIAGED", verdict="opportunity", proposal=True, parent=ItemRef(REPO, PROPOSAL)),
        Issue(PROPOSAL, "TRIAGED", note=note),
    ]
    text = intake_lines(*lines)

    def rows(found: list[Any]) -> list[Row]:
        return [Row(r.state, r.subject, r.detail, bool(r.json()["agent"]), r.fix) for r in found]

    open_items = rows([*ws.plans_rows(text, REPO, BOT).rows, *ws.open_item_states(text, REPO, BOT)])
    item = rows([*ws.plans_rows(text, REPO, BOT).rows, *ws.item_states(text, REPO, BOT)])
    return facts(*open_items, issues=issues), facts(*item, issues=issues)


def record(found: Facts) -> dict[str, object]:
    """The record of the opportunity: queue's, and status --item --json's placing (cli.py builds
    it with the same queue.items), with its conditions"""
    got = queue_mod.items(found, lambda _: NONE, None, [OPPORTUNITY])[OPPORTUNITY]
    return {**got.placing(), "conditions": [c.record() for c in got.conditions]}


def test_s106_24_an_unaccepted_opportunity_under_a_maintainers_proposal_keeps_its_reading(
    ws: ModuleType, ist: ModuleType, ts: ModuleType
) -> None:
    queued, _ = both_reads(ws, ts, "ana", "MEMBER", proposal_line(ist))
    got = record(queued)
    assert (got["accept"], got["holder"], got["why"]) == ("opportunity", Holder.MAINTAINER.value, UNACCEPTED)


def test_s106_24_an_opportunity_accepted_under_a_maintainers_proposal_waits_on_its_own(
    ws: ModuleType, ist: ModuleType, ts: ModuleType
) -> None:
    # accepted with `accept new goal`: intake reads GOAL_PROPOSAL_DUE until the App's proposal holds it
    due = opportunity(ist, OPPORTUNITY, "GOAL_PROPOSAL_DUE", "open its goal proposal")
    queued, _ = both_reads(ws, ts, "ana", "MEMBER", proposal_line(ist), due)
    got = record(queued)
    assert (got["accept"], got["holder"], got["why"]) == (None, Holder.AGENT.value, DUE)


def test_s106_24_an_opportunity_under_the_apps_proposal_reads_accepted_for_a_new_goal(
    ws: ModuleType, ist: ModuleType, ts: ModuleType
) -> None:
    proposed = opportunity(ist, OPPORTUNITY, "GOAL_PROPOSED", f"goal proposal #{PROPOSAL} waits on your answer")
    queued, _ = both_reads(ws, ts, BOT, "NONE", proposal_line(ist), proposed)
    got = record(queued)
    assert (got["accept"], got["holder"], got["why"]) == (None, Holder.MAINTAINER.value, PROPOSED)


def test_s106_24_an_unaccepted_opportunity_under_the_apps_proposal_keeps_its_reading(
    ws: ModuleType, ist: ModuleType, ts: ModuleType
) -> None:
    """#2098: linked by hand under the App's proposal, never answered `accept new goal`: intake
    reads no GOAL_PROPOSED for it, so neither does `queue`"""
    queued, item = both_reads(ws, ts, BOT, "NONE", proposal_line(ist))
    got = record(queued)
    assert (got["accept"], got["holder"], got["why"]) == ("opportunity", Holder.MAINTAINER.value, UNACCEPTED)
    assert record(item) == got  # proves: S-094-8


def test_s106_24_an_opportunity_accepted_into_a_goal_under_the_apps_proposal_reads_its_goal(
    ws: ModuleType, ist: ModuleType, ts: ModuleType
) -> None:
    """#2098: answered `accept G-1`, then linked under the App's proposal: intake reads
    ACCEPTED_INTO G-1, and `queue` reads it so too, not accepted for a new goal"""
    queued, item = both_reads(
        ws, ts, BOT, "NONE", proposal_line(ist), opportunity(ist, OPPORTUNITY, "ACCEPTED_INTO", "G-1")
    )
    got = record(queued)
    assert (got["accept"], got["holder"], got["why"]) == (None, Holder.AGENT.value, INTO)
    assert record(item) == got  # proves: S-094-8


@pytest.mark.parametrize(
    ("opener", "association", "state", "note", "why"),
    [
        ("ana", "MEMBER", None, "", UNACCEPTED),
        ("ana", "MEMBER", "GOAL_PROPOSAL_DUE", "open its goal proposal", DUE),
        (BOT, "NONE", "GOAL_PROPOSED", f"goal proposal #{PROPOSAL} waits on your answer", PROPOSED),
        (BOT, "NONE", None, "", UNACCEPTED),  # #2098: never answered `accept new goal`
        (BOT, "NONE", "ACCEPTED_INTO", "G-1", INTO),  # #2098: answered `accept G-1`
    ],
)
def test_s094_8_queue_and_status_item_agree_on_an_opportunity_under_a_goal_proposal(
    ws: ModuleType,
    ist: ModuleType,
    ts: ModuleType,
    opener: str,
    association: str,
    state: str | None,
    note: str,
    why: str,
) -> None:
    lines = [proposal_line(ist)]
    if state is not None:
        lines.append(opportunity(ist, OPPORTUNITY, state, note))
    queued, item = both_reads(ws, ts, opener, association, *lines)
    assert record(queued)["why"] == why
    assert record(item) == record(queued)
