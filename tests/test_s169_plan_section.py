"""Spec 169 (S-169-12): `domain.plan_section`, the one reader of a pull request's `## Plan`, held to
the five readers it replaces. The texts they read differently are the `changed` tests, listed in
docs/v2-cases/text-readers.md. Each comparison goes with the old reader it names"""

import itertools

import pytest

from shipmill.domain.plan_section import PlanField, PlanSection, plan, plans
from shipmill.scripts import metrics, pr_gate, retro, test_proof
from shipmill.state import intake

PLAN = "- Serves: G-1\n- Files: `a.py`\n- Order: one\n- Proof: S-001-1"
GATE = (PlanField.SERVES, PlanField.FILES, PlanField.ORDER, PlanField.PROOF)


def fields(body: str) -> dict[str, list[str]] | None:
    """The gate's fields of the body's one plan, as `pr_gate.plan_fields` gives them"""
    found = plan(body)
    if found is None:
        return None
    return {field.value: list(values) for field in GATE if (values := found.values(field))}


def old_fields(body: str) -> dict[str, list[str]] | None:
    found = pr_gate.plan_fields(body)
    return None if isinstance(found, str) else found


@pytest.mark.parametrize(
    "heading", ["## Plan", "## Plan ##", "##  Plan\t#", "   ## Plan", "## Plan  ", "## Plan ########"]
)
def test_s169_12_a_heading_as_commonmark_writes_it(heading: str) -> None:
    """S-169-12: `## Plan ##` is a plan's heading, as the gate reads it"""
    body = f"Why\n\n{heading}\n\n{PLAN}\n\n## Test plan\n\nServes: G-9"
    assert fields(body) == old_fields(body)
    assert fields(body) == {"Serves": ["G-1"], "Files": ["`a.py`"], "Order": ["one"], "Proof": ["S-001-1"]}


@pytest.mark.parametrize("heading", ["# Plan", "### Plan", "##Plan", "    ## Plan", "## Plan#", "## Plans", "## plan"])
def test_s169_12_another_heading_is_no_plan(heading: str) -> None:
    body = f"{heading}\n\n{PLAN}"
    assert plan(body) is None
    assert old_fields(body) is None


@pytest.mark.parametrize(
    "quoted",
    [
        f"```\n## Plan\n{PLAN}\n```",
        f"````markdown\n```\n## Plan\n{PLAN}\n```\n````",
        f"~~~\n```\n## Plan\n{PLAN}\n~~~",
        f"```\n~~~\n## Plan\n{PLAN}",
        f"```text\n```python\n## Plan\n{PLAN}\n```",
    ],
)
def test_s169_12_no_plan_is_read_in_a_fence(quoted: str) -> None:
    """S-169-12: a plan quoted in a fence is none, in one inside a longer fence, in an unclosed one,
    and after a line that only looks like the fence's end"""
    assert plan(quoted) is None


def test_s169_12_two_plans_are_none() -> None:
    """S-169-12: a body with two plans has none, and `plans` says there are two"""
    body = f"## Plan\n{PLAN}\n\n## Plan\nServes: G-2"
    assert plan(body) is None
    assert len(plans(body)) == 2
    assert plans("Why") == ()


def test_s169_12_a_fields_values() -> None:
    """A field's line starts with its label, after a `-` or `*` or none; an empty value is kept"""
    found = PlanSection(("Kind: fix", "* Tests changed: none", "- Serves:", "  Serves: G-2 ", "+ Serves: G-3", "Serve"))
    assert found.values(PlanField.KIND) == ("fix",)
    assert found.values(PlanField.TESTS_CHANGED) == ("none",)
    assert found.values(PlanField.SERVES) == ("", "G-2")
    assert found.values(PlanField.ORDER) == ()


LINES = ("## Plan", "## Plan ##", "## Other", "- Serves: G-1", "Files: `a`", "```", "````", "~~~", "    ```", "")


def test_s169_12_the_reading_is_the_gates_on_the_same_bodies() -> None:
    """S-169-12: over every body of up to four of these lines, the plan and its fields are the
    gate's, and `script retro` reads the same goals"""
    for size in range(1, 5):
        for lines in itertools.product(LINES, repeat=size):
            body = "\n".join(lines)
            assert fields(body) == old_fields(body), body
            found = plan(body)
            serves = () if found is None else found.values(PlanField.SERVES)
            assert retro.plan_serves(body) == ({"G-1"} if len(serves) == 1 else set()), body


@pytest.mark.parametrize(
    ("body", "read"),
    [
        (f"```x```\n## Plan\n{PLAN}", True),  # a line of code spans opens no fence
        (f"```\n```python\n```\n## Plan\n{PLAN}", True),  # a line with text after it closes none
        (f"```text\n```python\n## Plan\n{PLAN}\n```", False),
    ],
)
def test_s169_12_changed_a_fence_is_commonmarks(body: str, read: bool) -> None:
    """A changed case: the gate's fence opens on a line of code spans and closes on a line with an
    info string, so it misses a plan GitHub shows as one, and reads one GitHub shows as quoted"""
    assert (old_fields(body) is not None) is not read
    assert (plan(body) is not None) is read


def test_s169_12_changed_metrics() -> None:
    """The changed cases of `script metrics`"""
    for heading in ("## Plan ##", "##  Plan"):
        assert metrics.plan_paths(f"{heading}\n{PLAN}") is None
        assert plan(f"{heading}\n{PLAN}") is not None
    assert metrics.plan_paths(f"    ## Plan\n{PLAN}") == ["a.py"]
    assert plan(f"    ## Plan\n{PLAN}") is None
    nested = f"````\n```\n## Plan\n{PLAN}\n```\n````"
    assert metrics.plan_paths(nested) == ["a.py"]
    assert plan(nested) is None
    longer = f"````\n```\n````\n## Plan\n{PLAN}"
    assert metrics.plan_paths(longer) is None
    assert plan(longer) is not None
    inside = "## Plan\n```\nFiles: `a.py`\n```"
    assert metrics.plan_paths(inside) is None
    assert fields(inside) == old_fields(inside) == {"Files": ["`a.py`"]}
    plus = "## Plan\n+ Files: `a.py`"
    assert metrics.plan_paths(plus) == ["a.py"]
    assert fields(plus) == old_fields(plus) == {}


def test_s169_12_changed_two_plans_for_intake_and_test_proof() -> None:
    """The changed case of `state intake` and `script test-proof`: each reads both plans"""
    body = "## Plan\nServes: G-1\n\n## Plan\nServes: G-2"
    assert intake.plan_serves(body) == {"G-1", "G-2"}
    assert test_proof.plan_lines(body) == ["Serves: G-1", "", "Serves: G-2"]
    assert plan(body) is None


def test_s169_12_changed_a_fenced_field_for_test_proof() -> None:
    """The changed case of `script test-proof`: it skips a field in a fence inside the plan, which
    the gate reads"""
    body = "## Plan\n```\nServes: G-1\n```"
    assert test_proof.plan_lines(body) == []
    assert fields(body) == old_fields(body) == {"Serves": ["G-1"]}
