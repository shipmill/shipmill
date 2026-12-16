"""Product intake's plan texts as shipmill writes them today, for tests: the plan issue's body
with its plan marker and Work items, a filed item's body (its marker from `plans.item_marker`,
the code that matches it), and the plan-revised, plan-replaced, plan-recheck, plan-outcome and
goal-overdue comments, as product-intake's plan.md and SKILL.md show them. A session posts each
through `shipmill gh`, so a test that needs the posted form passes it to `agent_marker.marked`.
Spec 160 part 3c moves these markers to the marker grammar, here in one place (#2960). A test
that checks a marker's grammar itself keeps its own text"""

from collections.abc import Sequence

from shipmill.scripts import plans

WORK = ("W-1 feature: A release cut",)
GOAL_LINES = ("Trigger: no-work", "Measure: none yet")


def opener(goal: str = "G-1", rev: int = 1) -> str:
    """A plan body's first line, the plan marker"""
    return f"<!-- shipmill:plan goal={goal} rev={rev} -->"


def body(
    goal: str = "G-1",
    *,
    rev: int = 1,
    text: str = "Releases go out on their own",
    goal_lines: Sequence[str] = GOAL_LINES,
    work: Sequence[str] = WORK,
    order: str = "The feature first.",
    milestone: str = "none",
    notes: str | None = None,
) -> str:
    """plan.md's plan issue body: the marker, then Goal (the goal's text and its kind's lines),
    Work (each item `W-<n> <kind>: <text>`), Order, Milestone, and Notes when given"""
    lines = [opener(goal, rev), "## Goal", "", f"{goal}: {text}", "", *goal_lines, "", "## Work", ""]
    lines += [*(f"- {item}" for item in work), "", "## Order", "", order, "", "## Milestone", "", milestone]
    if notes is not None:
        lines += ["", "## Notes", "", notes]
    return "\n".join(lines) + "\n"


def item_marker(plan: int, ident: str = "W-1") -> str:
    """A filed item's first line, the plan-item marker, as `plans.item_marker` writes it"""
    return plans.item_marker(plan, ident)


def item(plan: int, ident: str = "W-1", text: str = "The item.") -> str:
    """A filed item's body: the plan-item marker on its first line, then its text"""
    return f"{item_marker(plan, ident)}\n{text}"


def revised(rev: int, text: str = "Revised as asked.") -> str:
    """A revision's comment: the plan-revised marker, then what changed"""
    return f"<!-- shipmill:plan-revised rev={rev} -->\n{text}"


def replaced(new: int, text: str | None = None) -> str:
    """The comment closing an older plan: the plan-replaced marker naming the newer plan, then
    text when given"""
    marker = f"<!-- shipmill:plan-replaced #{new} -->"
    return marker if text is None else f"{marker}\n{text}"


RECHECKED = "Nothing in this plan is done or stale."


def recheck(text: str = RECHECKED) -> str:
    """A held plan's re-check (spec 098): the plan-recheck marker, then what it found"""
    return f"<!-- shipmill:plan-recheck -->\n{text}"


def outcome(
    text: str = "The work closed.",
    *,
    goal_check: str | None = None,
    holds: str | None = "- nothing",
    missing: str = "- nothing",
) -> str:
    """A finished plan's outcome (spec 097): the plan-outcome marker, the text, its `Goal check:`
    line when given (spec 106), then `Holds:` (left out with holds None) and `Still missing:`"""
    parts = [f"<!-- shipmill:plan-outcome -->\n{text}"]
    if goal_check is not None:
        parts.append(f"Goal check: {goal_check}")
    if holds is not None:
        parts.append(f"Holds:\n{holds}")
    parts.append(f"Still missing:\n{missing}")
    return "\n\n".join(parts)


def overdue(goal: str = "G-1", by: str = "2026-12-31", text: str = "The goal is past its horizon.") -> str:
    """A goal-review issue's body: the goal-overdue marker naming the goal and its horizon"""
    return f"<!-- shipmill:goal-overdue {goal} by={by} -->\n{text}"
