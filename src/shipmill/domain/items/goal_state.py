"""S-161-29, spec 161 section 8, S-162-15: a goal's derived state from the cache alone, read off
its facts and the graph's nodes of its open plans and projects. Lifted from `model.py` (spec 166
build 4), which imports each name back"""

import datetime as dt
from collections.abc import Mapping
from dataclasses import dataclass

from shipmill.domain.items.fields import typed
from shipmill.domain.items.goal import GoalFacts, Horizon
from shipmill.domain.items.graph import Node
from shipmill.domain.items.holder import GOAL_HOLDER, Holder
from shipmill.domain.reference import ItemRef


@dataclass(frozen=True, slots=True)
class GoalState:
    """S-161 section 8: a goal's derived state, who holds it (None when nobody does) and what
    clears it, `model.goal_state`'s answer"""

    state: str
    holder: Holder | None
    needs: str

    def __post_init__(self) -> None:
        if self.state not in GOAL_STATES:
            raise ValueError(f"a goal's state is one of {sorted(GOAL_STATES)}, got {self.state!r}")
        typed("a goal's state", "holder", self.holder, Holder, optional=True)
        typed("a goal's state", "needs", self.needs, str)


GOAL_STATES = frozenset({"GOAL_MET", "GOAL_DROPPED", "GOAL_PLANNED", "GOAL_WRITTEN", "GOAL_OVERDUE"})


def goal_state(
    goal: GoalFacts, plans: Mapping[ItemRef, Node], projects: Mapping[ItemRef, Node], *, tagged: bool, reviewed: bool
) -> GoalState:
    """S-161-29, section 8, S-162-15: a goal's state from the cache alone. Met or dropped from the
    direction, held by none; planned while one of its projects is open, held by the projects (an
    agent builds them, `GOAL_HOLDER`); written otherwise, held by its newest open plan's holder, or
    by none with no open plan. A written or planned goal whose date horizon has passed, or whose
    release horizon is tagged (`tagged`), reads overdue, held by the agent, until a goal review by
    the App names that goal and horizon (`reviewed`). plans and projects are the goal's open plans
    and open projects, the graph's nodes by ref (spec 162 section 3)"""
    for name, found_nodes in (("plans", plans), ("projects", projects)):
        if not all(isinstance(r, ItemRef) and isinstance(n, Node) for r, n in found_nodes.items()):
            raise ValueError(f"{goal.ref}: a goal's {name} are the graph's Nodes by ItemRef")
    if goal.state is not None:
        return GoalState(f"GOAL_{goal.state.upper()}", None, goal.state)
    if projects:
        project = min(projects)
        found = GoalState("GOAL_PLANNED", GOAL_HOLDER["projects"], f"project {project.shown(goal.ref)} open")
    elif plans:
        ref = max(plans)
        plan = plans[ref]
        reads = plan.state if plan.state is not None else "no state"
        found = GoalState("GOAL_WRITTEN", plan.holder, f"plan {ref.shown(goal.ref)} reads {reads}")
    else:
        found = GoalState("GOAL_WRITTEN", None, "no open plan")
    due = goal.past is True or (goal.by is not None and goal.past is None and tagged)
    if not due or reviewed:
        return found
    when = f"past {goal.by}" if goal.past else f"release {goal.by} tagged"
    return GoalState("GOAL_OVERDUE", Holder.AGENT, f"{when}; {found.needs}")


def utc_day(at: dt.datetime) -> dt.date:
    """The UTC date of a moment, the calendar a date horizon is read in"""
    return at.astimezone(dt.UTC).date()


def passed_since(by: str | None, read: dt.datetime, now: dt.datetime) -> bool:
    """#3993: whether a goal's date horizon passed between a read at read and now, each its UTC date, by
    `Horizon.past` as the fresh read takes it (a `by` of that day is not yet past). A read that found the goal
    written or planned after its date had found it reviewed, so only a date that passed since makes it overdue;
    a release horizon, whose passing only the tags say, or none never does"""
    if by is None:
        return False
    horizon = Horizon.parse(by)
    return horizon.past(utc_day(now)) is True and horizon.past(utc_day(read)) is False
