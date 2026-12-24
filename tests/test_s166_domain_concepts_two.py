"""Spec 166 build 4 (#3270): `domain/` concepts, part two. The goal and its typed end (M-1), the
direction's reads, the goal's state and the item graph move from `model.py`, the
graph's filters and their walk from `present.py` (P-4), `views.GraphView` becomes
`domain.items.graph_filter.ItemGraphFilter` (P-1), and the lane and the version move from `lanes.py`
and `version.py`. Each old module imports each moved name back, as the same object, and the
graph's output stays byte for byte (S-166-32's part)"""

import ast
import dataclasses
import datetime as dt
import json
import typing
from pathlib import Path

import pytest

from shipmill import lanes, model, ops, present, product, version, views
from shipmill.commands import items_show
from shipmill.commands.items_show import ItemsShown, shown
from shipmill.domain.items import goal, goal_state, graph, graph_filter
from shipmill.domain.release import lane
from shipmill.domain.release import version as domain_version
from shipmill.errors import ReleaseError
from shipmill.policy import direction
from shipmill.store import codec

from .test_s163_views import GOAL, GRAPHS, goal_root
from .test_v2_imports import SRC, v2_files

GOLDEN = Path(__file__).resolve().parent / "fixtures" / "s166_32_graph_views.json"
MET = goal.GoalEnd(dt.date(2026, 10, 1), None)
DROPPED = goal.GoalEnd(dt.date(2026, 10, 1), "no demand")

MOVED = {
    goal: ("DirectionReads", "DirectionTree", "GoalEnd", "GoalFacts", "KeptDirection"),
    goal_state: ("GOAL_STATES", "GoalState", "goal_state"),
    graph: ("Action", "Answer", "Because", "Detail", "Edge", "EdgeType", "ItemGraph", "Node", "Record", "Take"),
}

FILTERS = (
    "NAMED_BY",
    "ahead",
    "behind",
    "kept",
    "member_project",
    "members",
    "named_edge",
    "passes",
    "view_members",
    "view_take",
    "view_tree",
    "view_waited_by",
    "view_waits",
    "walked",
)


def met() -> model.ItemGraph:
    """A goal root whose facts ended met, as `items show G-n` gives them"""
    facts = model.GoalFacts(GOAL, "Releases go out", MET, "2026-09-30", True)
    return dataclasses.replace(goal_root(), detail=model.Detail(by="2026-09-30", facts=facts))


def dropped() -> model.ItemGraph:
    """A goal root whose facts ended dropped, for a reason"""
    facts = model.GoalFacts(GOAL, "Releases go out", DROPPED, "v2.0")
    return dataclasses.replace(goal_root(), detail=model.Detail(by="v2.0", facts=facts))


def graph_json(shown: ItemsShown) -> str:
    """The printed JSON without the two keys every moved command's result starts with (S-169-16)"""
    record = json.loads(present.render(shown, present.Format.JSON))
    assert record.pop("ok") is True and record.pop("command") == "items show"
    return json.dumps(record) + "\n"


def test_s166_32_each_filters_json_and_text_equal_their_output_before_4_0() -> None:
    """S-166-32 (P-4): `items show`'s JSON and text for each `--view`, on the same graphs, equal
    what main printed before build 4, captured in the golden file: an issue, a pull request and a
    goal root, a cycle, and goals whose typed end prints as the sentence it printed before"""
    golden = json.loads(GOLDEN.read_text(encoding="utf-8"))
    found = {}
    for make in (*GRAPHS, met, dropped):
        whole = make()
        for name in graph_filter.ItemGraphFilter:
            picked = shown(whole, name)
            found[f"{make.__name__} {name.value} json"] = graph_json(picked)
            found[f"{make.__name__} {name.value} text"] = present.render(picked, present.Format.TEXT)
    assert found == golden
    assert '\\"end\\": \\"Met: 2026-10-01\\"' in json.dumps(golden["met tree json"])


def test_s166_8_goal_facts_hold_the_end_as_typed_fields() -> None:
    """S-166-8 (M-1): a goal's end is its date and its reason (None for met), parsed once by the
    direction's reader into the domain's `GoalEnd`, which `product` imports back"""
    assert [f.name for f in dataclasses.fields(goal.GoalEnd)] == ["on", "reason"]
    assert typing.get_type_hints(goal.GoalFacts)["end"] == goal.GoalEnd | None
    assert typing.get_type_hints(goal.GoalEnd) == {"on": dt.date, "reason": str | None}
    assert product.GoalEnd is goal.GoalEnd is model.GoalEnd
    assert direction.parse_end(". Met: 2026-10-01") == MET
    assert direction.parse_end(". Dropped: 2026-10-01: no demand") == DROPPED
    assert (MET.state, DROPPED.state) == ("met", "dropped")
    assert model.GoalFacts(GOAL, "x", MET).state == "met" and model.GoalFacts(GOAL, "x").state is None
    with pytest.raises(ValueError, match="end is None or a"):
        model.GoalFacts(GOAL, "x", "Met: 2026-10-01")  # type: ignore[arg-type]
    with pytest.raises(ReleaseError, match="a dropped goal names its reason"):
        direction.parse_end(". Dropped: 2026-10-01")


def test_s166_8_the_cache_keeps_a_goals_end_as_its_typed_fields() -> None:
    """S-166-8 (M-1): a goal row keeps the end's date and reason, not its sentence, and reads them
    back to the same facts"""
    for end in (None, MET, DROPPED):
        facts = model.GoalFacts(GOAL, "ship it", end, "2026-09-30", False)
        record = codec.goal_record(facts)
        assert "Met:" not in json.dumps(record) and "Dropped:" not in json.dumps(record)
        assert codec.goal_of(json.dumps(record)) == facts
    with pytest.raises(ReleaseError, match="malformed"):
        codec.goal_of(json.dumps(codec.goal_record(model.GoalFacts(GOAL, "x")) | {"end": "Met: 2026-10-01"}))


def text_tests(path: Path) -> list[str]:
    """Each pattern or prefix test in the module at `path` whose text names `Met:` or `Dropped:`"""
    return [f"{path.name}:{line}" for line in text_tests_of(path.read_text(encoding="utf-8"))]


def text_tests_of(source: str) -> list[int]:
    """The lines of each pattern or prefix test in source whose text names `Met:` or `Dropped:`: a
    call of `re` or of a string's `startswith`, `removeprefix`, `partition` and the like, or a
    membership or equality test, given such a constant, a tuple of them, or the name of a module
    constant holding one (#3331)"""
    found = []
    words = ("Met:", "Dropped:")
    tree = ast.parse(source)
    named: dict[str, ast.expr] = {}
    for top in tree.body:
        if isinstance(top, ast.Assign):
            named |= {t.id: top.value for t in top.targets if isinstance(t, ast.Name)}
        elif isinstance(top, ast.AnnAssign) and isinstance(top.target, ast.Name) and top.value is not None:
            named[top.target.id] = top.value

    def held(value: ast.expr, seen: frozenset[str] = frozenset()) -> bool:
        """Whether a string in value, or in a constant it names, holds one of the words"""
        for part in ast.walk(value):
            if isinstance(part, ast.Constant) and isinstance(part.value, str) and any(w in part.value for w in words):
                return True
            if not isinstance(part, ast.Name) or part.id not in named or part.id in seen:
                continue
            if held(named[part.id], seen | {part.id}):
                return True
        return False

    for node in ast.walk(tree):
        given: list[ast.expr] = []
        if isinstance(node, ast.Call):
            func = node.func
            name = func.attr if isinstance(func, ast.Attribute) else func.id if isinstance(func, ast.Name) else ""
            reads = ("startswith", "endswith", "removeprefix", "removesuffix", "partition", "split", "index", "find")
            if name in (*reads, "match", "fullmatch", "search", "compile", "sub", "findall"):
                given = list(node.args)
        elif isinstance(node, ast.Compare) and any(isinstance(op, (ast.In, ast.NotIn, ast.Eq)) for op in node.ops):
            given = [node.left, *node.comparators]
        found += [value.lineno for value in given if held(value)]
    return found


def test_s166_8_domain_holds_no_met_or_dropped_pattern_or_prefix_test() -> None:
    """S-166-8 (M-1): no `domain` module reads a `Met:` or `Dropped:` sentence"""
    domain_files = [p for p in v2_files(SRC) if p.is_relative_to(SRC / "domain")]
    assert domain_files
    assert [hit for path in domain_files for hit in text_tests(path)] == []
    # the scan sees such a test: the two the old GoalFacts held
    old = 're.fullmatch(r"(?:Met: \\d{4}-\\d{2}-\\d{2}|Dropped: .*)", end)\nend.startswith("Met: ")\n'
    assert text_tests_of(old) == [1, 2]
    # and one whose text a module constant holds, by itself or in a tuple (#3331)
    named = 'MET = "Met: "\nENDS = (MET, "Dropped: ")\nend.startswith(MET)\nend.startswith(ENDS)\nMET in end\n'
    assert text_tests_of(named) == [3, 4, 5]
    assert text_tests_of('MET = "Met: "\nprint(f"{MET}{day}")\n') == []  # writing the sentence is no test


@pytest.mark.parametrize("module", list(MOVED))
def test_model_imports_each_moved_name_back(module: object) -> None:
    """Spec 166 section 2: `model` imports each name build 4 moved back, as the same object"""
    for name in MOVED[module]:  # type: ignore[index]
        assert getattr(model, name) is getattr(module, name), name


def test_present_imports_the_filters_back_and_views_declares_none() -> None:
    """P-4, P-1: the filters and their walk are `domain.items.graph_filter`'s, which `present` imported
    back until build 11 made it generic (P-2), and `views` holds no graph filter name"""
    for name in FILTERS:
        assert callable(getattr(graph_filter, name)) or name == "NAMED_BY", name
        assert not hasattr(present, name), name
    assert [f.value for f in graph_filter.ItemGraphFilter] == ["tree", "take", "waits", "waited-by", "members"]
    assert set(items_show.FILTERS) == set(graph_filter.ItemGraphFilter)
    assert not hasattr(views, "GraphView") and not hasattr(views, "ItemGraphFilter")


def test_items_show_refuses_an_unknown_view() -> None:
    """S-169-16: `--view`'s refusal is the frame's, and names the views it takes"""
    with pytest.raises(ops.Refused) as raised:
        items_show.run(["1", "--view", "tress"])
    [refusal] = raised.value.refusals
    assert refusal.code is ops.Code.BAD_ARGUMENTS and "argument --view: invalid choice: 'tress'" in refusal.message


def test_lane_and_version_are_the_domains() -> None:
    """The lane and the version are `domain`'s, imported back by `lanes` and `version`, and a
    version's refusal is still a `ReleaseError`"""
    assert lanes.Lane is lane.Lane
    for name in ("PATTERN", "TAG_PREFIX", "ZERO", "Part", "Version", "_PRE_RANK", "_SEMVER_PRE"):
        assert getattr(version, name) is getattr(domain_version, name), name
    assert str(version.Version.parse("1.4.0rc2.dev7")) == "1.4.0rc2.dev7"
    with pytest.raises(ReleaseError, match="not an X.Y.Z"):
        version.Version.parse("1.4")
