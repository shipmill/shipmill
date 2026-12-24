"""Spec 169 (S-169-27): `domain.items.goal_plan`, the one reader of a goal's plan, and `forge.goal_plan`, its
read from GitHub, on the texts and answers they take differently from the readers they replace; each
is listed in docs/v2-cases/script_plans.md"""

import pytest

from shipmill.domain.items import goal_plan
from shipmill.domain.reference import ItemRef
from shipmill.forge.goal_plan import filed_plan

from .test_plans import FOLLOWING, PLAN, Fake, issue_node, item_pair


@pytest.mark.parametrize(
    ("notes", "headed"),
    [
        ("```\n``` a\n## Quoted\n```\n", False),  # a line with text after its backticks ends no fence
        ("```x``` words\n\n## Extra\n", True),  # a line of code between backticks opens none
        ("~~~\n```\n## Quoted\n~~~\n", False),
        ("````\n```\n## Quoted\n````\n", False),
        ("    ```\n\n## Extra\n", True),  # indented code
    ],
)
def test_s169_27_headings_and_fences_are_read_as_commonmark(notes: str, headed: bool) -> None:
    """A goal's plan and a pull request's `## Plan` are split at their headings by one function"""
    plan, problems = goal_plan.read(f"{PLAN}\n{notes}")
    assert (plan is None) is headed
    assert ["is not a plan heading" in problem.rule for problem in problems] == [True] * headed


@pytest.mark.parametrize("digits", [19, 5000])
def test_s169_27_a_number_past_18_digits_is_a_broken_line(digits: int) -> None:
    plan, problems = goal_plan.read(FOLLOWING.replace("#752", f"#{'9' * digits}"))
    assert plan is None and "a Follows line is `Follows: #<n>`" in problems[0].rule
    plan, problems = goal_plan.read(PLAN.replace("- W-2 feature", f"- W-{'9' * digits} feature"))
    assert plan is None and any("a Work line is an item" in problem.rule for problem in problems)


@pytest.mark.parametrize("ref", ["#1٣", "o/r#١", "o/r#1٣"])
def test_s169_27_an_existing_items_reference_is_in_ascii_digits(ref: str) -> None:
    """The old reader, and `state intake`'s filing, which skips the item, read only ASCII digits"""
    plan, problems = goal_plan.read(PLAN.replace("existing: #212", f"existing: {ref}"))
    assert plan is None and any("is `existing`: its text is one issue reference" in p.rule for p in problems)


def test_s169_27_a_long_heading_is_read_at_once() -> None:
    """A heading of many spaces, which the old pattern read in cubic time, is any other"""
    plan, _ = goal_plan.read(PLAN.replace("## Work", "## " + " " * 50_000 + "Work" + " " * 50_000 + "x"))
    assert plan is None


def test_s169_27_a_sub_issue_the_token_cannot_read_is_passed_over() -> None:
    fake = Fake(PLAN, [issue_node(301, item_pair(300, "W-2"), association="OWNER", bot=False)])
    fake.subs.insert(0, None)  # type: ignore[arg-type]  # GitHub answers null for one it hides
    found = filed_plan(ItemRef("o/r", 300), None, fake)
    assert [None if carrier is None else carrier.number for _, carrier in found.items] == [None, 301, None, None]
