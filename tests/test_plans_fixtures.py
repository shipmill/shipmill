"""The shared plan fixtures (tests/plans.py) are what their readers read: the plan body parses
as its goal, revision and Work items, and each marked text opens with the pair plan_marks reads (spec 160)"""

from shipmill.domain.items import goal_plan, item_marks, plan_answers
from shipmill.domain.marks import plan_marks
from shipmill.domain.marks.agent_marker import stripped
from shipmill.domain.reference import ItemRef

from . import pairs, plans


def test_the_plan_body_parses_as_its_goal_revision_and_work_items() -> None:
    work = ("W-1 existing: #212", "W-2 feature: A release cut", "W-3 fix: The lane stalls (after W-2)")
    found, problems = goal_plan.read(plans.body("G-3", rev=2, work=work, notes="- A note"), {"G-3": None})
    assert problems == () and found is not None
    assert (found.goal, found.rev, found.milestone) == ("G-3", 2, None)
    assert [(i.id, i.kind, i.after) for i in found.items] == [
        ("W-1", "existing", ()),
        ("W-2", "feature", ()),
        ("W-3", "fix", ("W-2",)),
    ]
    assert plans.body().startswith(plans.opener() + "\n## Goal\n")


def test_the_item_fixture_opens_with_its_item_pair_then_the_plan_item_pair() -> None:
    body = plans.item(20, "W-2")
    assert body.splitlines()[2:4] == plans.item_marker(20, "W-2").splitlines()
    assert item_marks.read(body, plans.REPO) is not None
    assert plan_marks.item(body, plans.REPO) == plan_marks.Filed(ItemRef(plans.REPO, 20), "W-2")


def test_the_revised_replaced_and_recheck_fixtures_open_with_their_pairs() -> None:
    assert plan_marks.revised(plans.revised(3)) == 3
    assert plan_marks.replaced(plans.replaced(21, "Replaced by #21."), plans.REPO) == ItemRef(plans.REPO, 21)
    assert stripped(plans.replaced(21)) == pairs.pair(plan_marks.REPLACED, plans.REPO, by="#21")
    assert plan_marks.recheck(plans.recheck())


def test_the_outcome_fixture_opens_with_its_pair_and_carries_the_goal_check() -> None:
    held = plans.outcome(goal_check="holds: the p90 is 20h")
    assert plan_answers.goal_check_holds(held) and "Goal check: holds: the p90 is 20h" in held
    assert not plan_answers.goal_check_holds(plans.outcome(goal_check="fails: the p90 is 30h"))
    assert not plan_answers.goal_check_holds(plans.outcome())
    assert stripped(plans.outcome(holds=None)).endswith("The work closed.\n\nStill missing:\n- nothing")


def test_the_overdue_fixture_names_its_goal_and_horizon() -> None:
    assert plan_marks.overdue(plans.overdue("G-3", "1.2.0")) == plan_marks.Overdue("G-3", None, True)
    dated = plan_marks.overdue(plans.overdue("G-3", "2026-12-31"))
    assert dated is not None and dated.horizon == "2026-12-31"
