"""Spec 161 section 8: a goal of the direction as an item, its ref, facts and derived state"""

import datetime as dt
import sqlite3
from pathlib import Path

import pytest

from shipmill.domain.errors import ShipmillError
from shipmill.domain.items import goal_state_rows, item_marks
from shipmill.domain.items.goal import GoalEnd, GoalFacts
from shipmill.domain.items.goal_state import GoalState, goal_state
from shipmill.domain.items.graph import Action, Answer, Because, Node, Take
from shipmill.domain.items.holder import GOAL_HOLDER, Holder
from shipmill.domain.items.kind import Kind
from shipmill.domain.items.plan_rows import Goal, PlanRow
from shipmill.domain.items.project_rows import ProjectRow
from shipmill.domain.marks import codec
from shipmill.domain.reference import ItemRef
from shipmill.store.codec import SCHEMA, TABLES
from shipmill.store.files import NAME

from .cache_shape import fingerprint

REPO = "acme/app"
GOAL = ItemRef(REPO, goal="G-3")
MET = GoalEnd(dt.date(2026, 10, 1), None)
DROPPED = GoalEnd(dt.date(2026, 10, 1), "no demand")

# -- S-161-27: the goal form of an item's ref, the goal kind, the cache's goal tables


def test_s161_27_a_goal_ref_parses_prints_and_holds_no_number() -> None:
    assert ItemRef.parse("acme/app G-3", goals=True) == GOAL
    assert ItemRef.parse("G-3", home=REPO, goals=True) == GOAL
    assert str(GOAL) == "acme/app G-3" and GOAL.goal == "G-3"
    assert GOAL.shown(REPO) == "G-3" and GOAL.shown("acme/lib") == "acme/app G-3"
    assert ItemRef("Acme/App", goal="G-3") == GOAL and hash(ItemRef("Acme/App", goal="G-3")) == hash(GOAL)
    assert str(ItemRef("Acme/App", goal="G-3")) == "Acme/App G-3"  # the repo as it was read
    assert ItemRef(REPO, 3) != GOAL
    with pytest.raises(ShipmillError, match="is a goal: it has no issue or pull request number"):
        _ = GOAL.number


def test_s161_27_a_repos_numbered_items_order_before_its_goals_by_n() -> None:
    refs = [ItemRef(REPO, goal="G-10"), ItemRef(REPO, 40), ItemRef(REPO, goal="G-2"), ItemRef(REPO, 7)]
    assert sorted(refs) == [ItemRef(REPO, 7), ItemRef(REPO, 40), ItemRef(REPO, goal="G-2"), ItemRef(REPO, goal="G-10")]
    assert ItemRef("acme/aaa", goal="G-1") < ItemRef(REPO, 1)  # the repo first


@pytest.mark.parametrize("text", ["G-0", "G3", "acme/app G-3 x", "acme/app  G-3", "acme/app G-03", "g-3"])
def test_s161_27_text_outside_the_goal_form_is_refused(text: str) -> None:
    with pytest.raises(ShipmillError, match="no owner/name#N or owner/name G-n"):
        ItemRef.parse(text, home=REPO, goals=True)


@pytest.mark.parametrize("text", ["G-3", "acme/app G-3"])
def test_s161_27_a_goal_ref_is_read_only_where_goals_are_asked_for(text: str) -> None:
    """A marker's ref keys read issues and pull requests: a goal's id there is refused"""
    with pytest.raises(ShipmillError, match="is no owner/name#N reference"):
        ItemRef.parse(text, home=REPO)
    with pytest.raises(ShipmillError, match="is no owner/name#N reference"):
        codec.typed("item", {"part_of": text}, REPO)
    assert item_marks.part_of(f"<!-- shipmill:item part_of={text} -->") is None


def test_s161_27_a_ref_holds_a_number_or_a_goal_id_never_both() -> None:
    with pytest.raises(ShipmillError, match="holds a number or a goal id"):
        ItemRef(REPO, 3, goal="G-3")
    with pytest.raises(ShipmillError, match="holds a number or a goal id"):
        ItemRef(REPO)
    with pytest.raises(ShipmillError, match="no goal id"):
        ItemRef(REPO, goal="G-0")
    assert "G-" not in repr(ItemRef(REPO, 3)) and repr(GOAL) == "ItemRef(repo='acme/app', goal='G-3')"


def test_s161_27_the_goal_kind_and_the_caches_goal_tables(tmp_path: Path) -> None:
    assert Kind("goal") is Kind.GOAL
    assert SCHEMA >= 22 and f"items-v{SCHEMA}.db" == NAME  # 22 added goals
    assert "Kind: ['goal', 'issue', 'pull']" in fingerprint()
    assert "GoalFacts.end: GoalEnd | None" in fingerprint()  # typed since spec 166 build 4 (M-1)
    db = sqlite3.connect(tmp_path / NAME)
    for statement in TABLES:
        db.execute(statement)
    columns = {t: [r[1] for r in db.execute(f"PRAGMA table_info({t})")] for t in ("goals", "direction")}
    assert columns == {"goals": ["key", "repo", "read_at", "facts"], "direction": ["repo", "path", "sha", "read_at"]}
    db.close()


def test_s161_27_a_goals_facts_carry_a_goal_ref_and_a_well_formed_end() -> None:
    assert GoalFacts(GOAL, "ship it", MET, "2026-09-30", True).state == "met"
    assert GoalFacts(GOAL, "ship it", DROPPED).state == "dropped"
    assert GoalFacts(GOAL, "ship it").state is None
    with pytest.raises(ValueError, match="is no goal"):
        GoalFacts(ItemRef(REPO, 3), "ship it")
    # spec 166 build 4 (M-1): the end is typed fields, parsed once by the direction's reader
    for end in ("Met: 2026-10-01", "Dropped: 2026-10-01: no demand"):
        with pytest.raises(ValueError, match="end is None or a"):
            GoalFacts(GOAL, "ship it", end)  # type: ignore[arg-type]
    for reason in ("", " ", "two\nlines"):
        with pytest.raises(ShipmillError, match="a dropped goal's reason is one non-empty line"):
            GoalEnd(dt.date(2026, 10, 1), reason)
    with pytest.raises(ValueError, match="only a goal with a horizon"):
        GoalFacts(GOAL, "ship it", past=True)


# -- S-161-29: model.goal_state from the cache alone, and its parity with product intake's goal_rows


def line(
    number: int, state: str | None = "PLAN_OPEN", holder: Holder | None = Holder.MAINTAINER
) -> tuple[ItemRef, Node]:
    """Spec 162 section 3: an open member as the graph holds it, a node by its ref"""
    take = Take(Answer.NO, Action.NONE, None, (Because("state", None, f"reads {state}", "x", Holder.NOBODY),))
    node = Node(Kind.ISSUE, f"issue {number}", (), True, state, holder, ("x",), take, False)
    return ItemRef(REPO, number), node


class Fixture:
    """One goal's facts and the open items goal_state reads, and the same goal as product intake's
    goal_rows reads it: its plan_rows.Goal, its plans' and heads' rows, the tagged releases and the
    goal reviews"""

    def __init__(
        self,
        facts: GoalFacts,
        *,
        plans: tuple[tuple[ItemRef, Node], ...] = (),
        projects: tuple[tuple[ItemRef, Node], ...] = (),
        plan_rows: tuple[PlanRow, ...] = (),
        heads: tuple[ProjectRow, ...] = (),
        tagged: bool = False,
        reviewed: bool = False,
    ) -> None:
        self.facts, self.plans, self.projects = facts, plans, projects
        self.plan_rows, self.heads, self.tagged, self.reviewed = plan_rows, heads, tagged, reviewed

    def state(self) -> GoalState:
        plans, projects = dict(self.plans), dict(self.projects)
        return goal_state(self.facts, plans, projects, tagged=self.tagged, reviewed=self.reviewed)

    def row(self) -> goal_state_rows.GoalRow:
        goal = Goal(
            self.facts.ref.goal or "", self.facts.text, "goal", self.facts.state, self.facts.by, self.facts.past
        )
        tagged = {goal.by} if self.tagged and goal.by is not None else set()
        reviews = {(goal.id, goal_state_rows.horizon_of(goal))} if self.reviewed else set()
        (found,) = goal_state_rows.goal_rows([goal], list(self.plan_rows), list(self.heads), [], None, tagged, reviews)  # type: ignore[arg-type]
        return found


def plan_row(number: int, state: str) -> PlanRow:
    return PlanRow("G-3", state, f"plan {number}", "", number, kind="plan")


def head(number: int, parent: int) -> ProjectRow:
    return ProjectRow(number, "PROJECT_OPEN", f"project {number}", "", None, 1, 0, parent=parent)


# a project open under a plan that closed: the plan is no open line, the project is
PROJECT = (line(80, "IN_PROGRESS", Holder.AGENT),)
UNDER_CLOSED = {"projects": PROJECT, "plan_rows": (plan_row(70, "PLAN_DONE"),), "heads": (head(80, 70),)}

FIXTURES = {
    "met": (Fixture(GoalFacts(GOAL, "ship it", MET)), ("GOAL_MET", None, "met")),
    "dropped": (
        Fixture(GoalFacts(GOAL, "ship it", DROPPED)),
        ("GOAL_DROPPED", None, "dropped"),
    ),
    "open project": (
        Fixture(GoalFacts(GOAL, "ship it"), **UNDER_CLOSED),  # type: ignore[arg-type]
        ("GOAL_PLANNED", Holder.AGENT, "project #80 open"),
    ),
    "open plan": (
        Fixture(GoalFacts(GOAL, "ship it"), plans=(line(60), line(70, "NEEDS_DECISION"))),
        ("GOAL_WRITTEN", Holder.MAINTAINER, "plan #70 reads NEEDS_DECISION"),  # the newest open plan
    ),
    "no plan": (Fixture(GoalFacts(GOAL, "ship it")), ("GOAL_WRITTEN", None, "no open plan")),
    "past date": (
        Fixture(GoalFacts(GOAL, "ship it", by="2026-09-30", past=True), **UNDER_CLOSED),  # type: ignore[arg-type]
        ("GOAL_OVERDUE", Holder.AGENT, "past 2026-09-30; project #80 open"),
    ),
    "tagged": (
        Fixture(GoalFacts(GOAL, "ship it", by="v2.0"), tagged=True, **UNDER_CLOSED),  # type: ignore[arg-type]
        ("GOAL_OVERDUE", Holder.AGENT, "release v2.0 tagged; project #80 open"),
    ),
    "reviewed": (
        Fixture(GoalFacts(GOAL, "ship it", by="2026-09-30", past=True), reviewed=True, **UNDER_CLOSED),  # type: ignore[arg-type]
        ("GOAL_PLANNED", Holder.AGENT, "project #80 open"),
    ),
}


@pytest.mark.parametrize("name", list(FIXTURES))
def test_s162_15_goal_state_from_the_graphs_nodes_gives_s161_29s_state_holder_and_note(name: str) -> None:
    """S-161-29's fixtures, amended by spec 162 (D-213): goal_state reads the graph's member nodes
    where it read lines, and gives the same state, holder and note"""
    fixture, (state, holder, needs) = FIXTURES[name]
    assert fixture.state() == GoalState(state, holder, needs)


@pytest.mark.parametrize("name", ["met", "dropped", "open project", "past date", "tagged", "reviewed"])
def test_s161_29_product_intakes_goal_rows_gives_the_same_state_and_holder(name: str) -> None:
    fixture, _ = FIXTURES[name]
    row, state = fixture.row(), fixture.state()
    assert row.state == state.state
    assert (None if row.holder is None else GOAL_HOLDER[row.holder]) == state.holder


def test_s161_29_a_date_not_yet_passed_or_a_release_not_tagged_is_not_overdue() -> None:
    def state(goal: GoalFacts) -> str:
        return goal_state(goal, {}, {}, tagged=False, reviewed=False).state

    assert state(GoalFacts(GOAL, "x", by="2027-01-01", past=False)) == "GOAL_WRITTEN"
    assert state(GoalFacts(GOAL, "x", by="v2.0")) == "GOAL_WRITTEN"
    assert state(GoalFacts(GOAL, "x", MET, by="2026-09-30", past=True)) == "GOAL_MET"  # never overdue
