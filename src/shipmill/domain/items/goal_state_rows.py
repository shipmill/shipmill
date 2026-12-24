"""The goal rows (spec 106): a goal's state from the direction, its plans and its projects.

Lifted from `state/intake.py` (spec 169, slice 15), which imports each name back.
"""

from dataclasses import dataclass
from typing import Any

from shipmill.domain.items import item_text, label_registry
from shipmill.domain.items.intake_text import labels
from shipmill.domain.items.plan_rows import Goal, GoalReport, PlanRow
from shipmill.domain.items.project_rows import ProjectRow
from shipmill.domain.marks import plan_marks

GOAL_PROPOSAL_LABEL = label_registry.GOAL_PROPOSAL
GOAL_REVIEW_LABEL = label_registry.GOAL_REVIEW
# the goal rows' holders (spec 106's table)
GOAL_ACTION = frozenset({"GOAL_OVERDUE"})


@dataclass(frozen=True)
class GoalRow:
    """One goal's row (S-106-4): its state, holder, and horizon; a proposal's row has no goal id
    and the proposal issue's number"""

    goal: str | None
    state: str
    title: str
    note: str
    holder: str | None
    by: str | None
    number: int | None = None


def horizon_of(goal: Goal) -> str | None:
    """A goal's horizon as a goal-overdue pair names it: its date, or `release` for a release
    horizon (a release's `past` is None); None for a goal with none"""
    if goal.by is None:
        return None
    return goal.by if goal.past is not None else plan_marks.RELEASE


def goal_rows(
    goals: list[Goal],
    plans: list[PlanRow],
    heads: list[ProjectRow],
    open_issues: list[dict[str, Any]],
    bot_login: str | None,
    tagged: set[str],
    reviews: set[tuple[str, str]],
    checked: frozenset[str] = frozenset(),
) -> list[GoalRow]:
    """S-106-4, S-106-5: a row per open goal-proposal issue by a trusted author or the
    --bot-login, then one per goal of kind goal: met or dropped from the direction; planned
    while an accepted plan of it is open (PLAN_ACCEPTED or PLAN_FILED) or a project head whose
    parent is one of its plans is open; written otherwise, held by the agent only while plans
    reads a PLAN_DUE or PLAN_WAITS row for it and by nobody when no plan is due (#1905). A
    written or planned goal whose date horizon has ended, or whose release is tagged, reads
    GOAL_OVERDUE until the --bot-login's goal-review issue names that goal and horizon (a date,
    or `release` for any release, horizon_of). A measure and a goal of no kind read none"""
    found: list[GoalRow] = []
    for issue in open_issues:
        if GOAL_PROPOSAL_LABEL not in labels(issue) or not item_text.by_trusted(issue, bot_login):
            continue
        number = int(issue["number"])
        title = str(issue.get("title") or "")
        found.append(GoalRow(None, "GOAL_PROPOSED", title, "waits on your answer", "maintainer", None, number))
    plans_of: dict[str, list[PlanRow]] = {}
    triggers: dict[str, PlanRow] = {}  # #1905: each goal's own PLAN_DUE or PLAN_WAITS row from plan_due
    for plan in plans:
        if plan.kind == "plan" and plan.goal is not None:
            plans_of.setdefault(plan.goal, []).append(plan)
        elif plan.kind == "goal" and plan.goal is not None and plan.state in ("PLAN_DUE", "PLAN_WAITS"):
            triggers[plan.goal] = plan
    ended = ("PROJECT_CLOSED", "PROJECT_STOPPED")
    open_heads = {h.parent: h.number for h in heads if h.parent is not None and h.state not in ended}
    for goal in goals:
        if goal.kind != "goal":
            continue
        if goal.state is not None:
            found.append(GoalRow(goal.id, f"GOAL_{goal.state.upper()}", goal.text, goal.state, None, goal.by))
            continue
        mine = plans_of.get(goal.id, [])
        accepted = [p for p in mine if p.state in ("PLAN_ACCEPTED", "PLAN_FILED")]
        project = next((open_heads[p.number] for p in mine if p.number in open_heads), None)
        own = [p for p in mine if p.state not in ("PLAN_DECLINED", "PLAN_DONE")]
        holder: str | None
        if accepted:
            state, note, holder = "GOAL_PLANNED", f"plan #{accepted[0].number} accepted", "projects"
        elif project is not None:
            state, note, holder = "GOAL_PLANNED", f"project #{project} open", "projects"
        elif goal.id in checked:
            state, note, holder = "GOAL_PLANNED", "its check holds; the goal met waits on your merge", "maintainer"
        elif own and own[0].state == "PLAN_OPEN":
            state, note, holder = "GOAL_WRITTEN", f"plan #{own[0].number} waits on your answer", "maintainer"
        elif own:
            state, note, holder = "GOAL_WRITTEN", f"plan #{own[0].number} reads {own[0].state}", "agent"
        elif goal.id in triggers and triggers[goal.id].state == "PLAN_DUE":
            state, note, holder = "GOAL_WRITTEN", "a plan is due", "agent"
        elif goal.id in triggers:
            state, note, holder = "GOAL_WRITTEN", f"a plan waits: {triggers[goal.id].note}", "agent"
        else:  # #1905: plan_due read no trigger (served by open work, declined, done, or met)
            state, note, holder = "GOAL_WRITTEN", "no plan is due", None
        due = goal.past is True or (goal.by is not None and goal.past is None and goal.by in tagged)
        due = due and goal.id not in checked  # its check holds: the goal met waits, not a new horizon
        if due and goal.by is not None and (goal.id, horizon_of(goal)) not in reviews:
            when = f"past {goal.by}" if goal.past else f"release {goal.by} tagged"
            found.append(GoalRow(goal.id, "GOAL_OVERDUE", goal.text, f"{when}; {note}", "agent", goal.by))
            continue
        found.append(GoalRow(goal.id, state, goal.text, note, holder, goal.by))
    return found


def show_goal(row: GoalRow) -> str:
    where = row.goal if row.goal is not None else f"#{row.number}"
    return f"{row.state:<16} {where:<7} {row.note}  {row.title}"


def goal_json(row: GoalRow) -> dict[str, Any]:
    """A goal row's --json line (S-106-4): state, holder, and by (the horizon, or null)"""
    return {
        "kind": "goal-state",
        "goal": row.goal,
        "number": row.number,
        "state": row.state,
        "title": row.title,
        "note": row.note,
        "holder": row.holder,
        "by": row.by,
    }


def goal_report_json(goal: Goal, reading: GoalReport) -> dict[str, Any]:
    """S-110-1: a goal's --json line from spec 027's report: its kind (spec 105) and state
    (spec 106) from the direction, beside its measure's reading"""
    return {
        "kind": "goal-report",
        "goal": goal.id,
        "goal_kind": goal.kind,
        "status": reading.status,
        "value_text": reading.value_text,
        "met_weeks": reading.met_weeks,
        "stalled": reading.stalled,
        "weeks_unserved": reading.weeks_unserved,
        "ended": goal.state,
    }
