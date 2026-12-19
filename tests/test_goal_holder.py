"""Spec 152: a goal's and a project head's holder as the model's Holder, mapped once from the
scripts' words by `model.GOAL_HOLDER` and `model.HEAD_HOLDER`; without gh or the network"""

import ast
import json
from pathlib import Path
from types import ModuleType

import pytest

from shipmill import model, moves
from shipmill.errors import ReleaseError
from shipmill.model import GOAL_HOLDER, HEAD_HOLDER, Holder

from .test_goal_holder_outputs import HEADS
from .test_status_plan_waits import INTAKE_STATE, intake_lines, load
from .test_watch_goal_states import first, head
from .test_watch_plans import WATCH_STATE

SRC = Path(moves.__file__).parent


@pytest.fixture(scope="module")
def ws() -> ModuleType:
    return load(WATCH_STATE, "watch_state_goal_holder")


@pytest.fixture(scope="module")
def ist() -> ModuleType:
    return load(INTAKE_STATE, "intake_state_goal_holder")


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


def test_s152_2_the_tables_keys_are_the_scripts_words(ws: ModuleType, ist: ModuleType) -> None:
    assert set(GOAL_HOLDER) == {*ws.GOAL_HOLDERS, "none"}
    assert set(HEAD_HOLDER) == {*ws.PROJECT_HOLDERS, "none"}
    assert set(HEAD_HOLDER) == {"none" if word is None else word for word in ist.PROJECT_HOLDERS.values()}


def head_lines(ist: ModuleType, *, active: int = 0, limit: int = 3) -> str:
    rows = [head(ist, n, state, note, check=check) for n, state, note, check in HEADS]
    return intake_lines(*rows).replace('{"autonomy": "propose"}', first(ist, active=active, limit=limit))


def test_s152_5_a_heads_holder_is_read_through_the_table(ist: ModuleType) -> None:
    text = head_lines(ist)
    rows = [json.loads(line) for line in text.splitlines() if '"kind": "project"' in line]
    words = {row["number"]: "none" if row["holder"] is None else row["holder"] for row in rows}
    read = moves.read_projects(text)
    assert {n: h.holder for n, h in read.heads.items()} == {n: HEAD_HOLDER[w] for n, w in words.items()}
    assert read.heads[59].holder is Holder.NOBODY  # a JSON null


@pytest.mark.parametrize(
    "line",
    [
        {"kind": "project", "number": 5, "state": "PROJECT_ACTIVE", "check": None, "holder": "someone"},
        {"kind": "project", "number": 5, "state": "PROJECT_ACTIVE", "check": None},
    ],
)
def test_s152_6_read_projects_refuses_a_head_without_a_known_holder(line: dict[str, object]) -> None:
    text = json.dumps(line)
    with pytest.raises(ReleaseError, match="printed a head without its fields") as refused:
        moves.read_projects(text)
    assert text[:200] in str(refused.value)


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
        for path in sorted(SRC.rglob("*.py"))
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8")))
        if isinstance(node, ast.Compare) and compares_holder_with_text(node)
    ]
    assert found == []
    assert moves.Head.__annotations__["holder"] in (Holder, "Holder")
    sample = ast.parse('x.holder == "none"').body[0]
    assert isinstance(sample, ast.Expr) and isinstance(sample.value, ast.Compare)
    assert compares_holder_with_text(sample.value)  # the check finds what it looks for


def test_s152_5_moves_head_and_head_state_carry_the_same_holder(ist: ModuleType) -> None:
    line = head(ist, 53, "PROJECT_HELD", "labelled held")
    (read,) = moves.read_projects(line).heads.values()
    assert read.holder is Holder.POSTPONED and read.holder is model.HEAD_HOLDER["start"]
