"""docs/flow.md and the skills' references give spec 106's states, labels, and markers
(S-106-27), the same ones intake_state.py reads"""

import datetime as dt
from pathlib import Path

import pytest

from shipmill import plan_marks
from shipmill.agent_marker import marked
from shipmill.domain.items import goal_state_rows, item_rules, label_registry, project_rows
from shipmill.domain.marks import intake_marks

from . import plans

ROOT = Path(__file__).resolve().parents[1]
FLOW = (ROOT / "docs" / "flow.md").read_text(encoding="utf-8")
PLAN = (ROOT / "skills" / "product-intake" / "references" / "plan.md").read_text(encoding="utf-8")
WATCH = (ROOT / "skills" / "github-ship-watch" / "SKILL.md").read_text(encoding="utf-8")
LABELS = ("project", "held", "focus", "goal-proposal", "goal-review")
MARKERS = (
    "{goal-overdue pair: goal=G-<n> by=<date>}",  # spec 160: pairs `shipmill marker render` prints
    "{plan-replaced pair: by=#<new>}",
    "{project-stopped pair: reason=<reason>}",
)


def section(text: str, heading: str) -> str:
    start = text.index(heading)
    end = text.find("\n## ", start + len(heading))
    return text[start : end if end != -1 else len(text)]


@pytest.mark.parametrize("where", [FLOW, PLAN], ids=["flow", "plan.md"])
def test_s106_27_the_labels_and_markers_are_documented(where: str) -> None:
    for label in LABELS:
        assert f"| `{label}` |" in where, label
    for marker in MARKERS:
        assert f"`{marker}`" in where, marker


def test_s106_27_flow_gives_each_state() -> None:
    lifecycle = section(FLOW, "## Goals, plans, and projects")
    for state in ("proposed", "written", "planned", "met", "dropped"):
        assert f"| {state} |" in lifecycle, state
    for state in ("held", "active", "in focus", "closing", "closed", "stopped"):
        assert f"| {state} |" in lifecycle, state
    for state in (
        "GOAL_OVERDUE",
        "PLAN_OVERDUE",
        "PLAN_REPLACED",
        "PROJECT_START_DUE",
        "PROJECT_IDLE",
        "PROJECT_STOP_DUE",
        "ACCEPTED_INTO",
        "GOAL_PROPOSAL_DUE",
        "NEEDS_GOAL",
    ):
        assert state in lifecycle, state
    assert "shipmill items show G-3" in lifecycle and "`[agents] projects = N`" in lifecycle
    for waits in ("`plan #P overdue`", "`a free slot: K of N active`", "`held by the maintainer`"):
        assert waits in lifecycle


def test_s106_27_the_documented_names_are_the_ones_intake_reads() -> None:
    assert LABELS[:3] == (item_rules.PROJECT_LABEL, project_rows.PROJECT_HELD_LABEL, project_rows.PROJECT_FOCUS_LABEL)
    assert LABELS[3:] == (goal_state_rows.GOAL_PROPOSAL_LABEL, label_registry.GOAL_REVIEW)
    overdue = plans.rendered(MARKERS[0].replace("<n>", "3").replace("<date>", "2026-12-31"))
    assert plan_marks.overdue(marked(overdue)) == plan_marks.Overdue("G-3", dt.date(2026, 12, 31), False)
    replaced = plans.rendered(MARKERS[1].replace("<new>", "12"))
    found = plan_marks.replaced(marked(replaced), plans.REPO)
    assert found is not None and found.number == 12
    stopped = plans.rendered(MARKERS[2].replace("<reason>", "moved"))
    assert intake_marks.stop_reason(marked(stopped)) == "moved"
    for state in ("GOAL_OVERDUE", "PLAN_REPLACED", "PROJECT_START_DUE", "PROJECT_IDLE", "PROJECT_STOP_DUE"):
        assert state in WATCH, state  # the watch's PLANS row names each action it starts a session for


def test_s106_31_flow_names_both_closing_cases() -> None:
    lifecycle = section(FLOW, "## Goals, plans, and projects")
    (row,) = [line for line in lifecycle.splitlines() if line.startswith("| closing |")]
    assert "its check issue closed with the head still open" in row
    assert "someone other than the builder, who runs the check" in row
    assert "an agent: triage reads the head UNBLOCKED and a gate session closes it" in row
