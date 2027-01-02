"""Spec 163 (D-214): `items show --view`, one pure function per question, from the item graph to
a graph that spec 162's two formats print; `domain.items.graph_filter`'s since spec 166 build 4 (P-4).
The graphs here are built by hand, as section 1 says a test may"""

import ast
import dataclasses
import json
from collections.abc import Callable
from pathlib import Path

import pytest

from shipmill import present
from shipmill.commands import items_show
from shipmill.commands.items_show import FILTERS, shown
from shipmill.domain.items import graph_filter
from shipmill.domain.items.graph import Action, Answer, Because, Detail, Edge, EdgeType, ItemGraph, Node, Take
from shipmill.domain.items.graph_filter import ItemGraphFilter as GraphView  # spec 166 build 4 renamed it (P-1)
from shipmill.domain.items.holder import Holder
from shipmill.domain.items.kind import Kind
from shipmill.domain.reference import ItemRef
from shipmill.store.cache import Cache

from .test_s158_item_cache import REPO, T0, Forge
from .test_s158_items_show import ISSUE
from .test_s158_items_show import cache as cache  # noqa: F401  (a fixture)
from .test_s158_items_show import checkout as checkout  # noqa: F401  (a fixture)
from .test_s158_items_show import clock as clock  # noqa: F401  (a fixture)
from .test_s158_items_show import forge as forge  # noqa: F401  (a fixture)
from .test_s161_goal_show import Direction, plan, project
from .test_s161_goal_show import direction as direction  # noqa: F401  (a fixture)
from .test_s161_goal_show import run as run_goal
from .test_s161_items_show import answer, run
from .test_s162_output import ROOT, at, graph_text, node, sample

View = Callable[[ItemGraph], ItemGraph]
VIEWS: dict[str, View] = {
    "item": graph_filter.view_item,
    "tree": graph_filter.view_tree,
    "waits": graph_filter.view_waits,
    "waited-by": graph_filter.view_waited_by,
    "members": graph_filter.view_members,
}
HEADINGS = ("waits on:", "members:", "waited by:")


def taken(*because: Because) -> Take:
    return Take(Answer.NO if because else Answer.YES, Action.BUILD, None, because)


def full() -> ItemGraph:
    """An issue root with every part an issue root prints and no cycle through it: #7 waits on #3,
    which waits on #4, and on its spec pull request #20; #9 waits on #7; #5 is its sub-issue, closed
    by the pull request #15; #7's parent #2 couldn't be read; the pull request #8 closes #7. Its take
    names #3, #20, #5, #2 and #8, and #9 and #4 alone go unnamed"""
    root_take = taken(
        Because("blocker", at(3), f"waits on {REPO}#3", f"{REPO}#3 closing", Holder.AGENT),
        Because("spec", at(20), "its spec #20 is open", "#20 merging", Holder.MAINTAINER),
        Because("blocker", at(5), "its sub-issue #5 is open", "#5 closing", Holder.AGENT),
        Because("unread", at(2), "its parent couldn't be read", "a read of #2", Holder.NOBODY),
        Because("state", at(8), "reads IN_PROGRESS", f"{REPO}#8 merging", Holder.AGENT),
        Because("wip", None, "the wip limit is reached", "a build ending", Holder.AGENT),
    )
    three = taken(Because("blocker", at(4), "waits on #4", "#4 closing", Holder.AGENT))
    nodes = {
        at(2): Node(None, None, None, (), None, None, None, None, (), True, "HTTP 502"),
        at(3): node(three, title="a blocker"),
        at(4): node(None, title="its blocker"),
        at(5): node(taken(), labels=("bug",), title="a sub-issue"),
        ROOT: node(root_take, state="BLOCKED", title="the root"),
        at(8): node(None, kind=Kind.PULL, title="its pull"),
        at(9): node(None, state="BLOCKED", title="a waiter"),
        at(15): node(None, kind=Kind.PULL, title="the sub-issue's pull"),
        at(20): node(None, kind=Kind.PULL, title="its spec"),
    }
    edges = (
        Edge(at(3), at(4), EdgeType.WAITS_ON),
        Edge(ROOT, at(3), EdgeType.WAITS_ON),
        Edge(at(9), ROOT, EdgeType.WAITS_ON),
        Edge(ROOT, at(20), EdgeType.SPEC),
        Edge(at(5), ROOT, EdgeType.PART_OF),
        Edge(ROOT, at(2), EdgeType.PART_OF),
        Edge(at(8), ROOT, EdgeType.CLOSES),
        Edge(at(15), at(5), EdgeType.CLOSES),
    )
    return ItemGraph(ROOT, T0, nodes, edges, Detail(step="run it"))


def pull_root() -> ItemGraph:
    """A pull request root #8 that closes #7 and waits on #30"""
    take = Take(
        Answer.NO, Action.NONE, None, (Because("blocker", at(30), "waits on #30", "#30 closing", Holder.AGENT),)
    )
    nodes = {at(7): node(None), at(8): node(take, kind=Kind.PULL, title="the pull"), at(30): node(None)}
    edges = (Edge(at(8), at(30), EdgeType.WAITS_ON), Edge(at(8), at(7), EdgeType.CLOSES))
    return ItemGraph(at(8), T0, nodes, edges, Detail())


GOAL = ItemRef(REPO, goal="G-1")


def goal_root() -> ItemGraph:
    """A goal with a closed plan #5 over its open project #6, and an open plan #10"""
    goal_take = Take(Answer.NO, Action.NONE, None, (Because("goal", None, "project #6 open", "x", Holder.AGENT),))
    closed = Take(Answer.NO, Action.NONE, None, (Because("state", None, "closed", "nothing", Holder.NOBODY),))
    nodes = {
        at(5): node(closed, open=False, state=None, holder=None, labels=("goal-plan",), title="the plan"),
        at(6): node(taken(), labels=("project",), title="the project"),
        at(10): node(taken(), labels=("goal-plan",), title="another plan"),
        GOAL: node(goal_take, kind=Kind.GOAL, state="GOAL_PLANNED", title="Releases go out"),
    }
    edges = (
        Edge(at(5), GOAL, EdgeType.PART_OF),
        Edge(at(6), at(5), EdgeType.PART_OF),
        Edge(at(10), GOAL, EdgeType.PART_OF),
    )
    return ItemGraph(GOAL, T0, nodes, edges, Detail(by="2027-06-30"))


def cycle() -> ItemGraph:
    """The root #7 and X, #3, waiting on each other"""
    nodes = {
        at(3): node(taken(Because("blocker", ROOT, "waits on #7", "#7 closing", Holder.AGENT)), title="X"),
        ROOT: node(taken(Because("blocker", at(3), "waits on #3", "#3 closing", Holder.AGENT)), title="the root"),
    }
    edges = (
        Edge(at(3), ROOT, EdgeType.WAITS_ON, cycle=True),
        Edge(ROOT, at(3), EdgeType.WAITS_ON),
    )
    return ItemGraph(ROOT, T0, nodes, edges, Detail())


GRAPHS = (sample, full, pull_root, goal_root, cycle)


def sections(text: str) -> dict[str, list[str]]:
    """A graph's text by its parts: `root` for the root's lines, each tree under its heading, and
    each one-line part (`part of`, `closed by`, `closes`, `by`) under its name"""
    found: dict[str, list[str]] = {"root": []}
    at_part = "root"
    for line in text.splitlines(keepends=True):
        if line.rstrip("\n") in HEADINGS:
            at_part = line.rstrip("\n:")
            found[at_part] = []
        elif line.startswith(("part of: ", "closed by: ", "closes: ", "by: ")):
            found[line.split(": ", 1)[0]] = [line]
            at_part = ""
        else:
            assert at_part, line
            found[at_part].append(line)
    return found


def edges_of(graph: ItemGraph) -> set[tuple[int, int, str]]:
    return {(e.src.number, e.dst.number, e.type.value) for e in graph.edges}


# -- S-163-1: --view on items show N and items show G-n


# proves: S-163-1 (amended by #4046)
def test_s163_1_graph_view_names_the_five_views_in_order() -> None:
    assert [v.value for v in GraphView] == ["item", "tree", "waits", "waited-by", "members"]
    assert not hasattr(graph_filter, "view_take")
    assert {v: f for v, f in FILTERS.items()} == {GraphView(n): f for n, f in VIEWS.items()}
    for name, view in VIEWS.items():
        assert view is getattr(graph_filter, "view_" + name.replace("-", "_"))


# proves: S-163-4
def test_s163_1_each_view_prints_its_graph_as_json_and_text(
    checkout: Path, cache: Cache, forge: Forge, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(checkout, forge, str(ISSUE), "--json") == 0  # warm the checkout's cache
    whole = capsys.readouterr().out
    assert run(checkout, forge, str(ISSUE), "--json") == 0
    plain_json = capsys.readouterr().out
    assert run(checkout, forge, str(ISSUE), "--text") == 0
    plain_text = capsys.readouterr().out
    assert run(checkout, forge, str(ISSUE), "--view", "item", "--json") == 0
    assert capsys.readouterr().out == plain_json  # no --view is item, byte for byte (S-163-4)
    assert run(checkout, forge, str(ISSUE), "--view", "item", "--text") == 0
    assert capsys.readouterr().out == plain_text
    assert json.loads(plain_json) == present.json_of(shown(answer(cache, ISSUE), GraphView.ITEM))
    assert run(checkout, forge, str(ISSUE), "--view", "tree", "--json") == 0
    assert json.loads(capsys.readouterr().out) == present.json_of(shown(answer(cache, ISSUE), GraphView.TREE))
    assert json.loads(whole)["root"] == f"{REPO}#{ISSUE}"
    found = answer(cache, ISSUE)
    for name, view in VIEWS.items():
        assert run(checkout, forge, str(ISSUE), "--view", name, "--json") == 0
        printed = json.loads(capsys.readouterr().out)
        assert printed == present.json_of(shown(found, GraphView(name))), name  # D-216: no cache, so nothing differs
        assert run(checkout, forge, str(ISSUE), "--view", name, "--text") == 0
        asked = ("members",) if name == "members" else ()
        assert capsys.readouterr().out == graph_text(view(found), asked), name


def test_s163_1_items_show_g_n_takes_each_view(
    checkout: Path, forge: Forge, direction: Direction, capsys: pytest.CaptureFixture[str]
) -> None:
    forge.put(plan(40))
    forge.put(project(60, 40))
    assert run_goal(checkout, forge, direction, "G-1", "--text") == 0
    whole = capsys.readouterr().out
    assert run_goal(checkout, forge, direction, "G-1", "--view", "item", "--text") == 0
    assert capsys.readouterr().out == whole
    for name in VIEWS:
        assert run_goal(checkout, forge, direction, "G-1", "--view", name, "--json") == 0
        record = json.loads(capsys.readouterr().out)
        assert record["root"] == f"{REPO} G-1" and record["detail"]["by"] == "2027-06-30", name
        assert run_goal(checkout, forge, direction, "G-1", "--view", name, "--text") == 0
        assert "by: 2027-06-30\n" in capsys.readouterr().out, name
    assert run_goal(checkout, forge, direction, "G-1", "--view", "members", "--json") == 0
    record = json.loads(capsys.readouterr().out)
    assert record["nodes"][f"{REPO}#60"]["labels"] == ["project"]
    assert {e["src"] for e in record["edges"]} == {f"{REPO}#40", f"{REPO}#60"}


# proves: S-163-4
def test_s163_1_an_unknown_view_exits_2(checkout: Path, forge: Forge, capsys: pytest.CaptureFixture[str]) -> None:
    for name in ("tress", "waited_by", "", "take"):
        assert run(checkout, forge, str(ISSUE), "--view", name) == 2
        refusal = json.loads(capsys.readouterr().out)["refusals"][0]
        assert refusal["code"] == "BAD_ARGUMENTS" and "--view" in refusal["message"]
        if name == "take":  # S-163-4: `take` is gone, and the refusal names the five views
            # argparse quotes the choices on some Pythons (3.14.7, 3.15) and not on others (3.14.4)
            offered = refusal["message"].rpartition("(choose from ")[2].rstrip(")").split(", ")
            assert {v.strip("'") for v in offered} == {"item", "tree", "waits", "waited-by", "members"}


# proves: S-163-4
def test_s163_4_the_view_help_names_no_take(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit):
        items_show.run(["--help"])
    helped = " ".join(capsys.readouterr().out.split())
    assert "item, the item and its direct links (the default); tree, the whole graph" in helped
    assert "take" not in helped


# -- S-163-2: each view a pure function from graph to graph


def test_s163_2_tree_is_the_whole_graph() -> None:
    for make in GRAPHS:
        assert graph_filter.view_tree(make()) == make()


def test_s163_2_each_view_keeps_what_it_names_on_hand_built_graphs() -> None:
    graph = sample()
    waits = graph_filter.view_waits(graph)
    assert set(waits.nodes) == {ROOT, at(3), ItemRef("acme/lib", 4), at(77)}
    assert len(waits.edges) == 5 and all(e.type.blocking for e in waits.edges)
    assert edges_of(graph_filter.view_waited_by(graph)) == {(3, 7, "waits_on"), (7, 3, "waits_on"), (9, 7, "waits_on")}
    assert edges_of(graph_filter.view_members(graph)) == {(5, 7, "part_of"), (8, 7, "closes")}
    assert set(graph_filter.view_members(graph).nodes) == {ROOT, at(5), at(8)}
    graph = full()
    assert edges_of(graph_filter.view_waits(graph)) == {(7, 3, "waits_on"), (3, 4, "waits_on"), (7, 20, "spec")}
    assert edges_of(graph_filter.view_waited_by(graph)) == {(9, 7, "waits_on")}
    assert edges_of(graph_filter.view_members(graph)) == {(5, 7, "part_of"), (8, 7, "closes"), (15, 5, "closes")}
    goal = graph_filter.view_members(goal_root())
    assert set(goal.nodes) == set(goal_root().nodes) and goal.nodes[at(6)].labels == ("project",)


# proves: S-163-5
def test_s163_5_the_item_view_keeps_the_root_and_its_direct_links_alone() -> None:
    graph = full()
    item = graph_filter.view_item(graph)
    assert edges_of(item) == {
        (7, 3, "waits_on"),  # a waits_on edge out
        (9, 7, "waits_on"),  # and one in
        (7, 20, "spec"),
        (7, 2, "part_of"),  # to its parent
        (5, 7, "part_of"),  # from a part
        (8, 7, "closes"),  # a closes edge in
    }
    assert set(item.nodes) == {ROOT, at(2), at(3), at(5), at(8), at(9), at(20)}  # not #4 nor #15
    assert (item.root, item.as_of, item.detail) == (graph.root, graph.as_of, graph.detail)
    assert all(graph.nodes[r] == n for r, n in item.nodes.items()) and set(item.edges) <= set(graph.edges)
    ItemGraph(**{f.name: getattr(item, f.name) for f in dataclasses.fields(item)})  # S-162-2's checks
    assert graph_filter.view_item(item) == item
    pull = graph_filter.view_item(pull_root())
    assert edges_of(pull) == {(8, 30, "waits_on"), (8, 7, "closes")} and set(pull.nodes) == {at(7), at(8), at(30)}
    assert graph_filter.view_item(pull) == pull


def test_s163_2_a_view_keeps_the_graphs_shape_and_gives_itself_again(capsys: pytest.CaptureFixture[str]) -> None:
    for make in GRAPHS:
        whole = make()
        keys = present.json_of(whole)
        node_keys = {k for n in keys["nodes"].values() for k in n}  # type: ignore[attr-defined]
        edge_keys = {k for e in keys["edges"] for k in e}  # type: ignore[attr-defined]
        for name, view in VIEWS.items():
            shown = view(whole)
            assert isinstance(shown, ItemGraph), name
            assert (shown.root, shown.as_of, shown.detail) == (whole.root, whole.as_of, whole.detail)
            assert all(whole.nodes[r] == n for r, n in shown.nodes.items()), name
            assert set(shown.edges) <= set(whole.edges), name
            ItemGraph(**{f.name: getattr(shown, f.name) for f in dataclasses.fields(shown)})  # S-162-2's checks
            assert view(shown) == shown, (make.__name__, name)
            record = present.json_of(shown)
            assert list(record) == list(keys), name
            assert all(set(n) == node_keys for n in record["nodes"].values())  # type: ignore[attr-defined]
            assert all(set(e) == edge_keys for e in record["edges"])  # type: ignore[attr-defined]
    assert capsys.readouterr() == ("", "")


def test_s163_2_present_imports_nothing_that_reads() -> None:
    package = Path(present.__file__).parent
    trees = [ast.parse(path.read_text(encoding="utf-8")) for path in sorted(package.glob("*.py"))]
    imported = {
        *(a.name for tree in trees for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names),
        *(n.module or "" for tree in trees for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)),
    }
    # spec 166 build 11 (P-2): the filters are `domain.items.graph_filter`'s, and present imports no domain type
    assert imported <= {
        "dataclasses",
        "json",
        "collections.abc",
        "enum",
        "typing",
        "shipmill.present.render",
        "shipmill.present.result",
        "shipmill.views",
    }
    views = ast.parse((package.parent / "views" / "items_show.py").read_text(encoding="utf-8"))
    names = {a.name for n in ast.walk(views) if isinstance(n, ast.ImportFrom) for a in n.names}
    assert not names & {"ItemGraphFilter", *(f"view_{f.name.lower()}" for f in GraphView)}  # its filters moved (P-1)


# -- S-163-3: the text of a view's graph prints the parts its edges give


def test_s163_3_each_view_of_an_issue_root_prints_its_parts_alone() -> None:
    whole = sections(graph_text(full()))
    assert set(whole) == {"root", "waits on", "members", "waited by", "part of", "closed by"}

    def text(view: View) -> dict[str, list[str]]:
        return sections(graph_text(view(full())))

    assert text(graph_filter.view_tree) == whole
    assert text(graph_filter.view_waits) == {k: whole[k] for k in ("root", "waits on")}
    assert text(graph_filter.view_waited_by) == {k: whole[k] for k in ("root", "waited by")}
    assert text(graph_filter.view_members) == {k: whole[k] for k in ("root", "members", "closed by")}
    assert any(line.startswith("    closes #15 ") for line in whole["members"])  # under its member


# proves: S-163-5
def test_s163_5_the_item_views_text_prints_each_kept_edge_one_level_deep() -> None:
    whole = sections(graph_text(full()))
    item = sections(graph_text(graph_filter.view_item(full())))
    assert set(item) == {"root", "waits on", "members", "waited by", "part of", "closed by"}
    assert {k: item[k] for k in ("root", "part of", "closed by")} == {
        k: whole[k] for k in ("root", "part of", "closed by")
    }
    for heading in ("waits on", "members", "waited by"):
        assert item[heading] == [line for line in whole[heading] if not line.startswith("    ")], heading
    assert [line.split()[:2] for line in item["waits on"]] == [["waits_on", "#3"], ["spec", "#20"]]
    assert "closes: #7\n" in graph_text(graph_filter.view_item(pull_root()))


# proves: S-163-3 (amended by #4046)
def test_s163_3_a_pull_request_roots_closes_line_prints_in_tree_and_item_alone() -> None:
    for name, view in VIEWS.items():
        printed = "closes: #7\n" in graph_text(view(pull_root()))
        assert printed is (name in ("tree", "item")), name


def test_s163_3_a_goal_root_prints_its_by_line_in_each_view() -> None:
    for name, view in VIEWS.items():
        assert "by: 2027-06-30\n" in graph_text(view(goal_root())), name
    members = graph_text(graph_filter.view_members(goal_root()))
    assert "    part_of #6 TRIAGED agent ready=yes [project] the project\n" in members


def test_s163_3_the_members_view_of_an_issue_closed_by_one_pull_prints_its_closed_by_line() -> None:
    nodes = {at(7): node(taken()), at(8): node(None, kind=Kind.PULL)}
    graph = ItemGraph(at(7), T0, nodes, (Edge(at(8), at(7), EdgeType.CLOSES),), Detail())
    assert "closed by: #8\n" in graph_text(graph_filter.view_members(graph))


def test_s163_3_a_cycle_through_the_root_prints_both_trees_in_waits_and_waited_by() -> None:
    for view in (graph_filter.view_waits, graph_filter.view_waited_by):
        parts = sections(graph_text(view(cycle())))
        assert set(parts) == {"root", "waits on", "waited by"}
        for heading in ("waits on", "waited by"):
            lines = parts[heading]
            assert len(lines) == 2 and sum("(cycle)" in line for line in lines) == 1, (view, heading)


# proves: S-163-3 (amended in #3177, D-216)
def test_3177_the_members_view_of_a_root_with_no_member_says_members_none(
    checkout: Path, forge: Forge, capsys: pytest.CaptureFixture[str]
) -> None:
    """#3177: the `members` view of a root with no member prints `members: none` after the root's
    lines, as the command asks for its tree; no other view, and the whole graph, prints it"""
    lone = ItemGraph(ROOT, T0, {ROOT: node(taken())}, (), Detail())
    assert graph_text(graph_filter.view_members(lone), ("members",)).endswith("serves: unknown\nmembers: none\n")
    assert "members: none" not in graph_text(graph_filter.view_members(lone))
    assert run(checkout, forge, str(ISSUE), "--view", "members", "--text") == 0
    members = capsys.readouterr().out
    for name in VIEWS:
        assert run(checkout, forge, str(ISSUE), "--view", name, "--text") == 0
        printed = capsys.readouterr().out
        assert ("members: none\n" in printed) is (name == "members" and "members:\n" not in members), name
