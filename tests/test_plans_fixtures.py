"""The shared plan fixtures (tests/plans.py) are what their readers read: the plan body parses
as its goal, revision and Work items, and each marker comment opens with the marker intake reads"""

from shipmill.scripts import plans as plan_grammar
from shipmill.state import intake

from . import plans


def test_the_plan_body_parses_as_its_goal_revision_and_work_items() -> None:
    work = ("W-1 existing: #212", "W-2 feature: A release cut", "W-3 fix: The lane stalls (after W-2)")
    found, problems = plan_grammar.parse(plans.body("G-3", rev=2, work=work, notes="- A note"), frozenset({"G-3"}))
    assert problems == [] and found is not None
    assert (found.goal, found.rev, found.milestone) == ("G-3", 2, None)
    assert [(i.id, i.kind, i.after) for i in found.items] == [
        ("W-1", "existing", ()),
        ("W-2", "feature", ()),
        ("W-3", "fix", ("W-2",)),
    ]
    assert plans.body().startswith(plans.opener() + "\n## Goal\n")


def test_the_item_fixture_opens_with_the_marker_plans_py_matches() -> None:
    first = plans.item(20, "W-2").splitlines()[0]
    assert first == plan_grammar.item_marker(20, "W-2")
    found = intake.PLAN_ITEM.match(first)
    assert found is not None and found[1] == "20"


def test_the_revised_replaced_and_recheck_fixtures_open_with_their_markers() -> None:
    revised = intake.REVISED.match(plans.revised(3).splitlines()[0])
    assert revised is not None and revised[1] == "3"
    replaced = intake.REPLACED_MARKER.match(plans.replaced(21, "Replaced by #21.").splitlines()[0])
    assert replaced is not None and replaced[1] == "21"
    assert plans.replaced(21) == "<!-- shipmill:plan-replaced #21 -->"
    assert plans.recheck().splitlines()[0] == intake.RECHECK_MARKER


def test_the_outcome_fixture_opens_with_its_marker_and_carries_the_goal_check() -> None:
    held = plans.outcome(goal_check="holds: the p90 is 20h")
    assert held.splitlines()[0] == intake.OUTCOME_MARKER and intake.goal_check_holds(held)
    assert not intake.goal_check_holds(plans.outcome(goal_check="fails: the p90 is 30h"))
    assert not intake.goal_check_holds(plans.outcome())
    assert plans.outcome(holds=None).endswith("The work closed.\n\nStill missing:\n- nothing")


def test_the_overdue_fixture_names_its_goal_and_horizon() -> None:
    found = intake.OVERDUE_MARKER.match(plans.overdue("G-3", "1.2.0").splitlines()[0])
    assert found is not None and (found[1], found[2]) == ("G-3", "1.2.0")
