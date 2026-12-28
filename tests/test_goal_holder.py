"""Spec 152: a goal's and a project head's holder as the model's Holder, mapped once from the
scripts' words by `model.GOAL_HOLDER` and `model.HEAD_HOLDER`; without gh or the network"""

import ast
import json
from types import ModuleType

import pytest

from shipmill.domain.items import project_rows
from shipmill.domain.items.goal_state import GoalState
from shipmill.domain.items.holder import GOAL_HOLDER, HEAD_HOLDER, Holder

from . import source_tree, watch_out
from .test_goal_holder_outputs import HEADS
from .test_status_plan_waits import intake_lines
from .test_watch_goal_states import first, head


@pytest.fixture(scope="module")
def ws() -> ModuleType:
    return watch_out


def test_s152_1_the_tables_map_each_word_to_a_holder() -> None:
    assert dict(GOAL_HOLDER) == {
        "maintainer": Holder.MAINTAINER,
        "agent": Holder.AGENT,
        "projects": Holder.AGENT,
        "none": Holder.NOBODY,
    }
    assert dict(HEAD_HOLDER) == {
        "maintainer": Holder.MAINTAINER,
        "agent": Holder.AGENT,
        "start": Holder.POSTPONED,
        "agents": Holder.AGENT,
        "checker": Holder.PEOPLE,
        "none": Holder.NOBODY,
    }
    assert [h.value for h in Holder] == [
        "maintainer",
        "agent",
        "attention",
        "people",
        "elsewhere",
        "postponed",
        "nobody",
    ]


def test_s152_2_the_tables_keys_are_the_scripts_words() -> None:
    assert set(HEAD_HOLDER) == {"none" if word is None else word for word in project_rows.PROJECT_HOLDERS.values()}


@pytest.mark.parametrize("word", ["someone", "projects", "agent"])
def test_a_goals_state_refuses_a_holder_that_is_no_holder(word: str) -> None:
    """#3525: what S-152-6 held while a holder was read from a line; a goal's state takes the type alone"""
    with pytest.raises(ValueError, match="holder"):
        GoalState("GOAL_WRITTEN", word, "no open plan")  # type: ignore[arg-type]


def head_lines(*, active: int = 0, limit: int = 3) -> str:
    rows = [head(n, state, note, check=check) for n, state, note, check in HEADS]
    return intake_lines(*rows).replace('{"autonomy": "propose"}', first(active=active, limit=limit))


def test_s152_5_a_heads_holder_is_read_through_the_table() -> None:
    text = head_lines()
    rows = [json.loads(line) for line in text.splitlines() if '"kind": "project"' in line]
    words = {row["number"]: "none" if row["holder"] is None else row["holder"] for row in rows}
    assert set(words) == {n for n, *_ in HEADS} and set(words.values()) <= set(HEAD_HOLDER)
    assert HEAD_HOLDER[words[59]] is Holder.NOBODY  # a JSON null
    assert HEAD_HOLDER[words[53]] is Holder.POSTPONED


@pytest.mark.parametrize(
    ("state", "holder"),
    [
        ("PROJECT_HELD", Holder.POSTPONED),
        ("PROJECT_ACTIVE", Holder.AGENT),
        ("PROJECT_FOCUS", Holder.MAINTAINER),
        ("PROJECT_CLOSING", Holder.PEOPLE),
        ("PROJECT_CLOSED", Holder.NOBODY),
    ],
)
def test_a_heads_row_names_its_holder_as_a_holder(state: str, holder: Holder) -> None:
    """Spec 173: the row's holder is the type every reader of an item uses, and its --json keeps spec 106's word"""
    row = project_rows.ProjectRow(7, state, "a head", "", None, 1, 0)
    assert row.holder is holder
    assert project_rows.project_json(row)["holder"] == project_rows.PROJECT_HOLDERS[state]


def compares_holder_with_text(node: ast.Compare) -> bool:
    """A comparison with a name or attribute called holder on one side and a string literal, or
    a tuple, list, or set of string literals, on the other"""

    def holder(side: ast.expr) -> bool:
        return (isinstance(side, ast.Name) and side.id == "holder") or (
            isinstance(side, ast.Attribute) and side.attr == "holder"
        )

    def text(side: ast.expr) -> bool:
        if isinstance(side, ast.Constant):
            return isinstance(side.value, str)
        return isinstance(side, (ast.Tuple, ast.List, ast.Set)) and any(text(e) for e in side.elts)

    sides = [node.left, *node.comparators]
    return any((holder(a) and text(b)) or (text(a) and holder(b)) for a, b in zip(sides, sides[1:], strict=False))


def test_s152_7_no_holder_is_compared_with_text() -> None:
    found = [
        f"{path.name}:{node.lineno}"
        for path in source_tree.files()
        for node in source_tree.nodes(path)
        if isinstance(node, ast.Compare) and compares_holder_with_text(node)
    ]
    assert found == []
    sample = ast.parse('x.holder == "none"').body[0]
    assert isinstance(sample, ast.Expr) and isinstance(sample.value, ast.Compare)
    assert compares_holder_with_text(sample.value)  # the check finds what it looks for
