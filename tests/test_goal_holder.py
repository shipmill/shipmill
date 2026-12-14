"""Spec 152: a goal's and a project head's holder as the model's Holder, mapped once from the
scripts' words by `model.GOAL_HOLDER` and `model.HEAD_HOLDER`; without gh or the network"""

import ast
import json
import subprocess
from pathlib import Path
from types import ModuleType

import pytest

from shipmill import item_status, model, moves
from shipmill.cli import main
from shipmill.errors import ReleaseError
from shipmill.item_status import GoalState, HeadState, Ref, explain, goal_condition, head_condition
from shipmill.model import GOAL_HOLDER, HEAD_HOLDER, Holder
from shipmill.status import Facts, Issue, Row

from .test_goal_holder_outputs import GOAL_ROWS, HEADS
from .test_status_item import NONE, Fake
from .test_status_picture import REPO, VERSION_JSON, facts, host, repo_with_release
from .test_status_plan_waits import BOT, INTAKE_STATE, intake_lines, load
from .test_watch_goal_states import first, goal, head
from .test_watch_plans import WATCH_STATE

SRC = Path(item_status.__file__).parent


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


INVENTORY = "G-1 GOAL_WRITTEN holder=none; G-2 GOAL_PLANNED holder=projects on=#7"


def goal_part(detail: str) -> Facts:
    return facts(Row("GOAL_STATE", REPO, detail, False))


class GoalRows(Fake):
    """The picture's reads, with the watch's --item rows naming the inventory's two goals"""

    def __call__(self, cmd: list[str]) -> subprocess.CompletedProcess[str]:
        if cmd[1].endswith("watch_state.py") and "--item" in cmd:
            self.seen.append(cmd)
            rows = [{"state": "GOAL_STATE", "subject": REPO, "detail": INVENTORY, "agent": False, "fix": None}]
            text = "".join(json.dumps(r) + "\n" for r in [*rows, VERSION_JSON])
            return subprocess.CompletedProcess(cmd, 0, text, "")
        return super().__call__(cmd)


def test_s152_3_the_inventorys_goals_read_a_typed_holder(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    goals, _ = item_status.goal_states(goal_part(INVENTORY))
    assert goals["G-1"].holder is Holder.NOBODY and goals["G-2"].holder is Holder.AGENT
    assert all(isinstance(g.holder, Holder) and type(g.holder) is not str for g in goals.values())
    root = repo_with_release(tmp_path / "repo")
    read: dict[str, dict[str, object]] = {}
    for ident in ("G-1", "G-2"):
        assert main(["--repo", str(root), "status", "--item", ident, "--json"], state=GoalRows(), login=host) == 0
        read[ident] = json.loads(capsys.readouterr().out)["conditions"][0]
    assert (read["G-1"]["holder"], read["G-1"]["reason"]) == ("nobody", "written: no plan is due")
    assert (read["G-2"]["holder"], read["G-2"]["reason"]) == ("agent", "planned: its projects run (#7)")


def test_s152_4_a_goals_condition_has_the_goals_holder(ws: ModuleType, ist: ModuleType) -> None:
    lines = [goal(ist, "G-1", state, note, holder, "2027-01-01") for state, note, holder in GOAL_ROWS]
    lines.append(goal(ist, None, "GOAL_PROPOSED", "waits on your answer", "maintainer"))
    seen = 0
    for line in lines:
        (row,) = ws.item_states(intake_lines(line), REPO, BOT)
        found = facts(Row(row.state, row.subject, row.detail, False))
        goals, proposals = item_status.goal_states(found)
        for state in [*goals.values(), *proposals.values()]:
            assert goal_condition(found, state).holder is state.holder, row.detail
            seen += 1
    assert seen == len(GOAL_ROWS) + 1


def head_lines(ist: ModuleType, *, active: int = 0, limit: int = 3) -> str:
    rows = [head(ist, n, state, note, check=check) for n, state, note, check in HEADS]
    return intake_lines(*rows).replace('{"autonomy": "propose"}', first(ist, active=active, limit=limit))


def test_s152_5_a_heads_holder_is_read_through_the_table(ws: ModuleType, ist: ModuleType) -> None:
    text = head_lines(ist)
    found = facts(*[Row(r.state, r.subject, r.detail, False) for r in ws.item_states(text, REPO, BOT)])
    product = item_status.projects(found)
    rows = [json.loads(line) for line in text.splitlines() if '"kind": "project"' in line]
    words = {row["number"]: "none" if row["holder"] is None else row["holder"] for row in rows}
    assert {n: h.holder for n, h in product.heads.items()} == {n: HEAD_HOLDER[w] for n, w in words.items()}
    read = moves.read_projects(text)
    assert {n: h.holder for n, h in read.heads.items()} == {n: HEAD_HOLDER[w] for n, w in words.items()}
    assert read.heads[59].holder is Holder.NOBODY  # a JSON null
    for n, state in product.heads.items():
        condition = head_condition(found, state, product)
        if state.state in ("PROJECT_CLOSED", "PROJECT_STOPPED"):
            assert condition is None
        elif n == 53:  # labelled held: the maintainer's label
            assert condition is not None and condition.holder is Holder.MAINTAINER
        else:
            assert condition is not None and condition.holder is state.holder, state
    # a held head behind an overdue plan reads the maintainer
    overdue = facts(
        *[Row(r.state, r.subject, r.detail, False) for r in ws.item_states(text, REPO, BOT)],
        Row("PROJECT_STATE", REPO, "overdue o/r#61", False),
    )
    late = item_status.projects(overdue)
    held = head_condition(overdue, late.heads[54], late)
    assert held is not None and held.holder is Holder.MAINTAINER
    # a closing head whose check waits on an open item reads that item's holder (#2188)
    blocked = facts(*found.rows[:-1], issues=[Issue(72, "BLOCKED", note="cloudfall-dev/cloudfall#646:open")])
    closing = head_condition(blocked, item_status.projects(blocked).heads[55], product)
    (check,) = explain(blocked, Ref("72", 72, None), lambda _: NONE, None).conditions
    assert closing is not None and closing.holder is check.holder is Holder.ELSEWHERE


@pytest.mark.parametrize(
    ("state", "part"),
    [("GOAL_STATE", "G-1 GOAL_WRITTEN holder=someone"), ("PROJECT_STATE", "#5 PROJECT_ACTIVE holder=someone")],
)
def test_s152_6_an_unknown_holder_word_is_refused(state: str, part: str) -> None:
    bad = facts(Row(state, REPO, part, False))
    reader = item_status.goal_states if state == "GOAL_STATE" else item_status.projects
    with pytest.raises(ReleaseError, match=f"watch_state.py's {state} row is unreadable: '{part}'"):
        reader(bad)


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
    for cls in (GoalState, HeadState, moves.Head):
        assert cls.__annotations__["holder"] in (Holder, "Holder")
    sample = ast.parse('x.holder == "none"').body[0]
    assert isinstance(sample, ast.Expr) and isinstance(sample.value, ast.Compare)
    assert compares_holder_with_text(sample.value)  # the check finds what it looks for


def test_s152_5_moves_head_and_head_state_carry_the_same_holder(ist: ModuleType) -> None:
    line = head(ist, 53, "PROJECT_HELD", "labelled held")
    (read,) = moves.read_projects(line).heads.values()
    assert read.holder is Holder.POSTPONED and read.holder is model.HEAD_HOLDER["start"]
