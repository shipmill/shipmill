"""S-152-8: on one fixture of goals in every state, a goal proposal, and project heads in every
state, intake_state.py's --goals and --projects JSON, watch_state.py's GOAL_STATE and
PROJECT_STATE rows, and `status --item --json`'s record of each print as before spec 152.

This file imports nothing spec 152 adds, so it ran unchanged on the default branch before it,
which wrote `fixtures/goal_holder_outputs.txt`; without gh or the network"""

import json
from pathlib import Path
from types import ModuleType

import pytest

from shipmill.item_status import Ref, explain, explain_goal
from shipmill.model import GoalRef
from shipmill.status import Issue, Row

from .test_status_item import NONE
from .test_status_picture import REPO, facts
from .test_status_plan_waits import BOT, INTAKE_STATE, intake_lines, load
from .test_watch_goal_states import first, goal, head
from .test_watch_goal_states import plan as planned
from .test_watch_plans import WATCH_STATE

OUTPUTS = Path(__file__).parent / "fixtures" / "goal_holder_outputs.txt"

# every (state, note, holder word) intake_state.py's goal_rows writes
GOAL_ROWS = [
    ("GOAL_PLANNED", "plan #60 accepted", "projects"),
    ("GOAL_PLANNED", "project #51 open", "projects"),
    ("GOAL_PLANNED", "its check holds; the goal met waits on your merge", "maintainer"),
    ("GOAL_WRITTEN", "plan #60 waits on your answer", "maintainer"),
    ("GOAL_WRITTEN", "plan #60 reads PLAN_ANSWERED", "agent"),
    ("GOAL_WRITTEN", "a plan is due", "agent"),
    ("GOAL_WRITTEN", "a plan waits: no-work; waits for room", "agent"),
    ("GOAL_WRITTEN", "no plan is due", None),
    ("GOAL_OVERDUE", "2026-11-01 passed; a plan is due", "agent"),
    ("GOAL_MET", "met", None),
    ("GOAL_DROPPED", "dropped", None),
]
# one head per state of spec 106's table (two for held and for closing): number, state, note, check
HEADS = [
    (50, "PROJECT_START_DUE", "its turn to start", None),
    (51, "PROJECT_IDLE", "no update since 2026-11-01", 70),
    (52, "PROJECT_STOP_DUE", "stop: out of scope", 71),
    (53, "PROJECT_HELD", "labelled held", None),
    (54, "PROJECT_HELD", "no check issue", None),
    (55, "PROJECT_CLOSING", "no cleanup listed", 72),
    (56, "PROJECT_ACTIVE", "1 of 3 parts open", 73),
    (57, "PROJECT_FOCUS", "1 of 3 parts open", 74),
    (58, "PROJECT_CLOSING", "check #75 closed; the head is open", 75),
    (59, "PROJECT_CLOSED", "closed", 76),
    (61, "PROJECT_STOPPED", "stopped", 77),
]


@pytest.fixture(scope="module")
def ws() -> ModuleType:
    return load(WATCH_STATE, "watch_state_goal_holder_outputs")


@pytest.fixture(scope="module")
def ist() -> ModuleType:
    return load(INTAKE_STATE, "intake_state_goal_holder_outputs")


def every_output(ws: ModuleType, ist: ModuleType) -> str:
    """The fixture as intake_state.py prints it, watch_state.py's rows of it, and each goal's,
    the proposal's and each head's status --item --json record"""
    goals = [goal(ist, f"G-{k}", s, note, holder, "2027-01-01") for k, (s, note, holder) in enumerate(GOAL_ROWS, 1)]
    goals.append(goal(ist, None, "GOAL_PROPOSED", "waits on your answer", "maintainer"))
    heads = [head(ist, n, state, note, check=check) for n, state, note, check in HEADS]
    plan = planned(ist, 60, "PLAN_OPEN", "waits on your answer; answer by 2026-12-01", "2026-12-01")
    text = intake_lines(*goals, *heads, plan).replace('{"autonomy": "propose"}', first(ist, active=1, limit=3))
    rows = ws.item_states(text, REPO, BOT)
    found = facts(
        *[Row(r.state, r.subject, r.detail, False) for r in rows],
        issues=[Issue(45, "TRIAGED"), *(Issue(h[0], "TRIAGED") for h in HEADS)],
    )
    records: list[object] = [explain_goal(found, GoalRef(f"G-{k}", f"G-{k}")).record() for k in range(1, 12)]
    numbers = (45, *(h[0] for h in HEADS))
    records += [explain(found, Ref(str(n), n, None), lambda _: NONE, None).record() for n in numbers]
    return "\n".join([text, *(f"{r.state} {r.detail}" for r in rows), *(json.dumps(r) for r in records)]) + "\n"


def test_s152_8_every_output_is_as_before(ws: ModuleType, ist: ModuleType) -> None:
    assert len(GOAL_ROWS) == 11
    assert every_output(ws, ist) == OUTPUTS.read_text(encoding="utf-8")
