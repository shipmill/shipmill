"""Spec 162 part 1 (#3120): the item graph from the cache's facts. `model.EdgeType`, `model.Edge`,
`model.Node` and `model.ItemGraph` refuse what doesn't fit (S-162-1, S-162-2); `graph_build.edges_of`
gives one edge per source row (S-162-3, S-162-4); `graph_build.graph` walks them from a root to
`DEPTH`, marks cycles and orders everything (S-162-5 to S-162-8, S-162-24). The takes are
hand-built here: `start.take` is part 2's (#3121)"""

import ast
import datetime as dt
import importlib.util
import json
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any

import pytest

from shipmill import present
from shipmill.domain.gate import start
from shipmill.domain.gate.start_record import Start, parse_start
from shipmill.domain.items import graph as items_graph
from shipmill.domain.items import graph_build, label
from shipmill.domain.items import listing as items_listing
from shipmill.domain.items.goal import GoalFacts
from shipmill.domain.items.graph import Action, Answer, Because, Edge, EdgeType, ItemGraph, Node, Take
from shipmill.domain.items.graph_build import DEPTH
from shipmill.domain.items.holder import Holder
from shipmill.domain.items.item import ItemFacts
from shipmill.domain.items.kind import Kind
from shipmill.domain.items.source import Unread
from shipmill.domain.marks import codec
from shipmill.domain.reference import ItemRef
from shipmill.forge import item_facts
from shipmill.ops import item_answer

from . import items, source_tree, threads
from .test_s158_item_cache import REPO, T0, issue, pull, ref
from .test_s161_goal_show import AMY, APP, body, plan

BOT = APP.login  # the App, whose own plan pair counts where the --bot-login names it (D-62)
YES = Take(Answer.YES, Action.BUILD, None, ())
G1 = ItemRef(REPO, goal="G-1")
G2 = ItemRef(REPO, goal="G-2")


def yes(_: ItemRef, __: graph_build.Holders) -> Take:
    return YES


def build(
    facts: Mapping[ItemRef, graph_build.Facts],
    root: ItemRef,
    take_of: graph_build.TakeOf = yes,
    starts: Mapping[ItemRef, graph_build.StartRecord] | None = None,
) -> ItemGraph:
    rows = {r: f for r, f in facts.items() if isinstance(f, ItemFacts)}
    edges = graph_build.edges_of(rows, starts or {}, {}, T0)
    return graph_build.graph(facts, edges, root, take_of, as_of=T0)


def keyed(*found: ItemFacts | GoalFacts) -> dict[ItemRef, graph_build.Facts]:
    return {f.ref: f for f in found}


def expanded(graph: ItemGraph) -> list[ItemRef]:
    return [r for r, n in graph.nodes.items() if not n.truncated]


def truncated(graph: ItemGraph) -> list[ItemRef]:
    return [r for r, n in graph.nodes.items() if n.truncated]


def edges(graph: ItemGraph) -> set[tuple[int, int | str, str]]:
    return {(e.src.item, e.dst.item, e.type.value) for e in graph.edges}  # type: ignore[misc]


def node(ready: bool | None = True, **fields: Any) -> Node:
    found: dict[str, Any] = {
        "kind": Kind.ISSUE,
        "title": "t",
        "url": None,
        "labels": (),
        "open": True,
        "state": None,
        "holder": None,
        "ready": ready,
        "conditions": (),
        "truncated": ready is None,
    }
    return Node(**(found | fields))


# -- S-162-1: the edge types and an edge's refusals


def test_s162_1_the_edge_types_in_order_six_blocking() -> None:
    assert [t.value for t in EdgeType] == [
        "waits_on",
        "stack",
        "spec",
        "hold",
        "revert",
        "veto",
        "part_of",
        "closes",
    ]
    assert [t.blocking for t in EdgeType] == [True] * 6 + [False] * 2


def test_s162_1_an_edge_refuses_a_self_edge_and_a_cycle_that_is_no_bool() -> None:
    with pytest.raises(ValueError, match="never an item to itself"):
        Edge(ref(1), ref(1), EdgeType.WAITS_ON)
    for cycle in (1, "yes", None):
        with pytest.raises(ValueError, match="cycle is true or false"):
            Edge(ref(1), ref(2), EdgeType.WAITS_ON, cycle=cycle)  # type: ignore[arg-type]
    assert Edge(ref(1), ref(2), EdgeType.WAITS_ON, cycle=True).cycle is True


# -- S-162-2: the graph's refusals, and its JSON keyed by each ref's text


def graph_of(nodes: Mapping[ItemRef, Node], found: tuple[Edge, ...] = (), root: ItemRef | None = None) -> ItemGraph:
    return ItemGraph(root or next(iter(nodes)), T0, nodes, found, items_graph.Detail())


def test_s162_2_the_graph_refuses_what_doesnt_fit() -> None:
    one, two = {ref(1): node()}, {ref(1): node(), ref(2): node()}
    waits = Edge(ref(1), ref(2), EdgeType.WAITS_ON)
    with pytest.raises(ValueError, match="root is one of its nodes"):
        graph_of(one, root=ref(9))
    with pytest.raises(ValueError, match="no node"):
        graph_of(one, (waits,))
    with pytest.raises(ValueError, match="one edge of a type"):
        graph_of(two, (waits, waits))
    with pytest.raises(ValueError, match="ItemRef order"):
        graph_of({ref(2): node(), ref(1): node()})
    later = Edge(ref(1), ref(2), EdgeType.PART_OF)
    with pytest.raises(ValueError, match="EdgeType order"):
        graph_of(two, (later, waits))
    with pytest.raises(ValueError, match="EdgeType order"):
        graph_of({**two, ref(3): node()}, (Edge(ref(1), ref(3), EdgeType.WAITS_ON), waits))
    # S-162-2 as #4046 amends it: ready and conditions in place of the take
    with pytest.raises(ValueError, match="truncated node carries no ready and no condition"):
        graph_of({ref(1): node(truncated=True)})
    blocked = items_graph.ItemCondition("#2 closing", ref(2), Holder.AGENT)
    with pytest.raises(ValueError, match="truncated node carries no ready and no condition"):
        graph_of({ref(1): node(ready=None, conditions=(blocked,))})
    with pytest.raises(ValueError, match="expanded node says whether it is ready"):
        graph_of({ref(1): node(ready=None, truncated=False)})
    assert graph_of(two, (waits, later)).edges == (waits, later)


def test_s162_2_json_of_prints_nodes_keyed_by_each_refs_text() -> None:
    found = graph_of({ref(1): node(), G1: node(kind=Kind.GOAL)}, (Edge(ref(1), G1, EdgeType.PART_OF),))
    printed = present.json_of(found)
    assert list(printed) == ["root", "as_of", "nodes", "edges", "detail"]
    assert list(printed["nodes"]) == [f"{REPO}#1", f"{REPO} G-1"]  # type: ignore[call-overload]
    assert printed["edges"] == [{"src": f"{REPO}#1", "dst": f"{REPO} G-1", "type": "part_of", "cycle": False}]
    json.dumps(printed, allow_nan=False)  # every value has its JSON form
    with pytest.raises(TypeError, match="no two keys print as one"):
        present.plain({ref(1): 1, f"{REPO}#1": 2})


def test_s162_a_node_and_a_take_refuse_what_doesnt_fit() -> None:
    with pytest.raises(ValueError, match="labels are sorted"):
        node(labels=("b", "a"))
    with pytest.raises(ValueError, match="unread node"):
        node(unread="gone", open=True)
    twice = items_graph.ItemCondition("#2 closing", ref(2), Holder.AGENT)
    with pytest.raises(ValueError, match="each condition once"):
        node(conditions=(twice, twice))
    with pytest.raises(ValueError, match="empty for yes"):
        Take(Answer.YES, Action.BUILD, None, (Because("blocker", ref(2), "r", "c", Holder.AGENT),))
    with pytest.raises(ValueError, match="empty for yes"):
        Take(Answer.NO, Action.NONE, None, ())


# -- S-162-3: one edge per source row


def said(text: str, login: str = BOT, association: str = "NONE", *, id: int, at: str) -> dict[str, Any]:
    kind = "Bot" if login.endswith("[bot]") else "User"
    return {
        "databaseId": id,
        "body": text,
        "createdAt": at,
        "lastEditedAt": None,
        "author": {"__typename": kind, "login": login.removesuffix("[bot]")},
        "authorAssociation": association,
    }


def related(number: int) -> dict[str, Any]:
    return {"number": number, "state": "OPEN", "closedAt": None, "repository": {"nameWithOwner": REPO}}


def root_node() -> dict[str, Any]:
    """#10 as the triage read gives it: blocked by #11, its own body's `item depends=` pair on
    #12, the App's waits-on comment on #13, an owner's comment the App's reading holds on #14, an
    outsider's comment the App's reading holds on #15, and its sub-issue #40"""
    a, b, c, d = "2026-12-15T09:00:00Z", "2026-12-15T09:10:00Z", "2026-12-15T09:20:00Z", "2026-12-15T09:30:00Z"
    return {
        "number": 10,
        "title": "the root",
        "body": items.body("Builds the parser.", depends=("#12",), repo=REPO),
        "createdAt": a,
        "updatedAt": a,
        "author": {"__typename": "Bot", "login": BOT.removesuffix("[bot]")},
        "authorAssociation": "NONE",
        "labels": {"nodes": []},
        "comments": {
            "nodes": [
                said(threads.waits_on(f"{REPO}#13", "the parser lands first", repo=REPO), id=1, at=a),
                said("On hold: waits on #14.", "amy", "OWNER", id=2, at=b),
                said(threads.reading(2, b, holds=("#14",), repo=REPO), id=3, at=c),
                said("Waits on #15, I think.", "eve", "NONE", id=4, at=c),
                said(threads.reading(4, c, holds=("#15",), repo=REPO), id=5, at=d),
            ]
        },
        "timelineItems": {"nodes": []},
        "blockedBy": {"nodes": [related(11)]},
        "subIssues": {"nodes": [related(40)]},
        "parent": None,
    }


def record(*holds: Mapping[str, object]) -> Start:
    found = {"unheld": "NEEDS_PR", "holds": [{"until": None, "vetoed": None, "pr": None} | dict(h) for h in holds]}
    ((_, parsed),) = parse_start({"10": found})
    return parsed


def hold(kind: str, number: int, state: str = "open", **more: object) -> dict[str, object]:
    return {"kind": kind, "on": f"{REPO}#{number}", "state": state, **more}


def listed(number: int, kind: Kind, labels: tuple[str, ...] = (), branch: str | None = None) -> items_listing.Listed:
    return items_listing.Listed(number, kind, f"#{number}", T0, label.Labels.of(labels), branch=branch)


def test_s162_3_edges_of_gives_one_edge_per_source_row() -> None:
    root = item_facts.issue_facts(root_node(), tuple(REPO.split("/")), bot_login=BOT)  # type: ignore[arg-type]
    assert root.waits_on == (ref(11), ref(12), ref(13))  # the links rows: the relation, the pair and the App's comment
    soon, past = (T0 + dt.timedelta(hours=1)).isoformat(), (T0 - dt.timedelta(hours=1)).isoformat()
    candidate = record(
        hold("blocker", 16),
        hold("blocker", 17, pr="#18"),  # its pull request #18 is open and branchable: a stack base
        hold("blocker", 26, state="closed"),
        hold("spec", 19),
        hold("spec", 20, state="closed"),
        hold("revert", 21),
        hold("revert", 22, state="merged"),
        hold("veto", 23, until=soon),
        hold("veto", 24, until=past),
        hold("veto", 25, until=past, vetoed="amy"),
    )
    listing = items_listing.Listing(
        {
            18: listed(18, Kind.PULL, branch="feat/parser"),
            30: listed(30, Kind.ISSUE, ("shipmill-hold",)),
            31: listed(31, Kind.ISSUE, ("bug",)),
            32: listed(32, Kind.PULL, ("shipmill-hold",), branch="x"),
        }
    )
    facts = start.gather(REPO, [start.OpenPull(18, "feat/parser", False, False)], ())
    bases = {ref(10): [h.on for h in start.stack_bases(start.Candidate(10, candidate), facts)]}
    relay = codec.Marker.of(
        codec.READ_KIND, REPO, of="body", edited="2026-12-14T00:00:00Z", v=1, answer="accept", goal="G-1"
    )
    rows = [
        root,
        issue(40, parent=ref(10)),
        plan(50, "G-1", author=APP),
        plan(51, "G-1", labelled=False, author=APP),  # an unlabelled issue whose body opens `plan goal=G-1`
        issue(52, labels=label.Labels.of(["goal-plan"]), body=body("\n".join(codec.render(relay)))),
        issue(60, closes=(ref(61),)),
    ]
    found = graph_build.edges_of(
        {f.ref: f for f in rows}, {ref(10): candidate}, {REPO: listing}, T0, stacks=bases, bot_login=BOT
    )
    assert [(e.src.item, e.dst.item, e.type.value) for e in found] == [
        (10, 11, "waits_on"),  # the blocked-by relation
        (10, 12, "waits_on"),  # the `item depends=` pair
        (10, 13, "waits_on"),  # the App's waits-on comment
        (10, 14, "waits_on"),  # the owner's comment, held by its reading; the outsider's #15 none
        (10, 16, "waits_on"),  # the start record's open blocker hold
        (10, 18, "stack"),  # the stack base #17's pull request, and no waits_on to #17
        (10, 19, "spec"),
        (10, 30, "hold"),
        (10, 21, "revert"),
        (10, 23, "veto"),  # the window open at T0
        (10, 25, "veto"),  # the veto standing; #24's window passed with none
        (40, 10, "part_of"),
        (50, "G-1", "part_of"),
        (61, 60, "closes"),
    ]
    assert not any(e.cycle for e in found)


def test_s162_3_comment_holds_count_only_from_a_trusted_author() -> None:
    root = item_facts.issue_facts(root_node(), tuple(REPO.split("/")), bot_login=BOT)  # type: ignore[arg-type]
    assert graph_build.held_by_comments(root, BOT) == (ref(13), ref(14))  # not the outsider's #15


# -- S-162-4: membership is never dependency


def test_s162_4_a_sub_issue_is_part_of_alone_even_when_its_parent_waits_on_it() -> None:
    parent = issue(1, children=(ref(2), ref(3)), waits_on=(ref(2),), blocked_by=(ref(2),))
    rows = keyed(parent, issue(2, parent=ref(1)), issue(3, parent=ref(1)))
    starts = {ref(1): record(hold("blocker", 2), hold("blocker", 3))}
    found = graph_build.edges_of(rows, starts, {}, T0)  # type: ignore[arg-type]
    assert [(e.src.item, e.dst.item, e.type.value) for e in found] == [(2, 1, "part_of"), (3, 1, "part_of")]
    graph = build(rows, ref(1), starts=starts)
    assert not any(e.type.blocking for e in graph.edges)
    assert {(e.src, e.dst) for e in graph.edges} == {(ref(2), ref(1)), (ref(3), ref(1))}


def edge_built(nodes: Iterable[ast.AST]) -> bool:
    """Whether a module's nodes build an `Edge`: called on a module, or by the name, or the other
    name, it is imported under from any module of the package"""
    walked = tuple(nodes)
    names = {
        a.asname or a.name
        for n in walked
        if isinstance(n, ast.ImportFrom) and (n.module or "").startswith("shipmill")
        for a in n.names
        if a.name == "Edge"
    }
    return any(
        (isinstance(n.func, ast.Attribute) and n.func.attr == "Edge")
        or (isinstance(n.func, ast.Name) and n.func.id in names)
        for n in walked
        if isinstance(n, ast.Call)
    )


def test_s162_4_no_module_but_graph_build_builds_an_edge() -> None:
    builders = [str(p.relative_to(source_tree.SRC)) for p in source_tree.files() if edge_built(source_tree.nodes(p))]
    assert builders == ["domain/items/graph_build.py"]


@pytest.mark.parametrize(
    "text",
    [
        "from shipmill.domain.items.graph import Edge\nEdge(a, b, c)",
        "from shipmill.domain.items.graph import Edge as Link\nLink(a, b, c)",
        "from shipmill.domain import graph\ngraph.Edge(a, b, c)",
    ],
)
def test_s162_4_an_edge_is_found_whichever_module_it_comes_from(text: str) -> None:
    assert edge_built(ast.walk(ast.parse(text)))
    assert not edge_built(ast.walk(ast.parse(text.rsplit("\n", 1)[0])))  # importing it builds none


# -- S-162-5: the walks


def project_family() -> dict[ItemRef, graph_build.Facts]:
    """#3114 waits on #3113 (a blocked-by relation), both sub-issues of #2889 beside #3115"""
    return keyed(
        issue(2889, children=(ref(3113), ref(3114), ref(3115)), labels=label.Labels.of(["project"])),
        issue(3113, parent=ref(2889)),
        issue(3114, parent=ref(2889), waits_on=(ref(3113),), blocked_by=(ref(3113),)),
        issue(3115, parent=ref(2889)),
    )


def test_s162_5_a_blocker_is_waited_by_its_waiter_alone_and_its_parent_is_an_ancestor() -> None:
    graph = build(project_family(), ref(3113))
    assert expanded(graph) == [ref(3113), ref(3114)]
    assert truncated(graph) == [ref(2889)]  # an ancestor over part_of, its take not computed
    assert [e.src for e in graph.edges if e.type.blocking and e.dst == ref(3113)] == [ref(3114)]
    assert ref(3115) not in graph.nodes and graph.nodes[ref(2889)].ready is None
    assert (3113, 2889, "part_of") in edges(graph) and (2889, 3113, "waits_on") not in edges(graph)


def test_s162_5_a_project_has_its_sub_issues_as_members_and_their_waits_among_them() -> None:
    graph = build(project_family(), ref(2889))
    assert expanded(graph) == [ref(2889), ref(3113), ref(3114), ref(3115)]
    assert truncated(graph) == []
    assert (3114, 3113, "waits_on") in edges(graph)


def goal(goal_id: str = "G-1") -> GoalFacts:
    return GoalFacts(ItemRef(REPO, goal=goal_id), "Releases go out on their own")


def test_s162_5_a_goal_has_its_plans_projects_and_their_sub_issues_as_members() -> None:
    rows = keyed(
        goal(),
        plan(40, "G-1", author=AMY),
        issue(60, labels=label.Labels.of(["project"]), parent=ref(40)),
        issue(61, parent=ref(60), closes=(ref(70),)),
        pull(70),
    )
    graph = build(rows, G1)
    assert expanded(graph) == [ref(40), ref(60), ref(61), G1]
    assert truncated(graph) == [ref(70)]  # the member's closing pull request
    assert {(40, "G-1", "part_of"), (60, 40, "part_of"), (61, 60, "part_of"), (70, 61, "closes")} == edges(graph)


def test_s162_5_a_goal_whose_only_plan_is_closed_passes_it_to_its_open_project() -> None:
    rows = keyed(
        goal("G-2"),
        plan(41, "G-2", opened=False),
        issue(62, labels=label.Labels.of(["project"]), parent=ref(41)),
        issue(63, parent=ref(41)),  # the closed plan's other sub-issue
        issue(64, parent=ref(62)),
    )
    graph = build(rows, G2)
    assert list(graph.nodes) == [ref(41), ref(62), ref(64), G2]
    assert expanded(graph) == [ref(41), ref(62), ref(64), G2] and graph.nodes[ref(41)].open is False


# -- S-162-6: the depth cap, a take's other end, a closed blocker


def test_s162_6_the_node_at_the_cap_is_truncated_and_not_followed() -> None:
    chain = keyed(*(issue(n, waits_on=(ref(n + 1),)) for n in range(1, DEPTH + 4)))
    graph = build(chain, ref(1))
    capped = ref(1 + DEPTH)
    assert graph.nodes[capped].truncated and graph.nodes[capped].ready is None
    assert expanded(graph) == [ref(n) for n in range(1, DEPTH + 1)]
    assert ref(DEPTH + 2) not in graph.nodes and not any(e.src == capped for e in graph.edges)


def test_s162_6_a_take_naming_an_unreached_item_brings_it_truncated_and_nothing_beyond() -> None:
    rows = keyed(issue(1), issue(99, waits_on=(ref(100),)), issue(100))
    held = Take(
        Answer.NO, Action.BUILD, None, (Because("blocker", ref(99), "waits on #99", "#99 closing", Holder.AGENT),)
    )
    graph = build(rows, ref(1), lambda r, _: held if r == ref(1) else YES)
    assert truncated(graph) == [ref(99)] and ref(100) not in graph.nodes
    condition = items_graph.ItemCondition("#99 closing", ref(99), Holder.AGENT)
    assert graph.nodes[ref(1)].conditions == (condition,) and graph.nodes[ref(99)].conditions == ()


def test_s162_6_a_waits_walk_stops_at_a_closed_blocker() -> None:
    closed = issue(5, open=False, closed_at="2026-12-14T00:00:00Z", waits_on=(ref(6),))
    graph = build(keyed(issue(1, waits_on=(ref(5),)), closed, issue(6)), ref(1))
    assert graph.nodes[ref(5)].open is False and ref(6) not in graph.nodes
    assert (1, 5, "waits_on") in edges(graph)


# -- S-162-7: cycles, and the same bytes twice


def cycled(graph: ItemGraph) -> list[tuple[int | str, int | str]]:
    return [(e.src.item, e.dst.item) for e in graph.edges if e.cycle]


def test_s162_7_two_issues_waiting_on_each_other_carry_one_cycle_edge() -> None:
    rows = keyed(issue(1, waits_on=(ref(2),)), issue(2, waits_on=(ref(1),)))
    assert cycled(build(rows, ref(1))) == [(2, 1)]
    assert cycled(build(rows, ref(2))) == [(1, 2)]


def test_s162_7_a_cycle_beside_the_root_carries_one_cycle_edge() -> None:
    rows = keyed(issue(1), issue(5, waits_on=(ref(1), ref(6))), issue(6, waits_on=(ref(5),)))
    graph = build(rows, ref(1))
    assert len([e for e in graph.edges if e.cycle and {e.src, e.dst} == {ref(5), ref(6)}]) == 1
    assert cycled(graph) == [(6, 5)]


def test_s162_7_two_builds_print_the_same_bytes() -> None:
    rows = list({**project_family(), **keyed(issue(3116, waits_on=(ref(3114), ref(3113)), parent=ref(2889)))}.values())

    def printed(order: list[graph_build.Facts]) -> str:
        found = build({f.ref: f for f in order if isinstance(f, ItemFacts)}, ref(2889))
        return json.dumps(present.json_of(found), allow_nan=False)

    assert printed(rows) == printed(list(reversed(rows)))


# -- S-162-8: an unread item, and a graph that reads nothing


def test_s162_8_an_unread_item_is_a_node_with_why_and_its_edges_are_kept() -> None:
    rows: dict[ItemRef, graph_build.Facts] = {**keyed(issue(1, waits_on=(ref(9),))), ref(9): Unread(ref(9), "HTTP 502")}
    unknown = Take(Answer.UNKNOWN, Action.NONE, None, (Because("unread", None, "HTTP 502", "a read", Holder.NOBODY),))
    graph = build(rows, ref(1), lambda r, _: unknown if r == ref(9) else YES)
    found = graph.nodes[ref(9)]
    assert (found.unread, found.open, found.state, found.holder, found.labels) == ("HTTP 502", None, None, None, ())
    assert (1, 9, "waits_on") in edges(graph)
    assert found.ready is False and not found.truncated  # reached by the waits walk: expanded, its take unknown


FORBIDDEN = {
    "subprocess",
    "sqlite3",
    "socket",
    "urllib",
    "http",
    "time",
    "shipmill.forge.issue_gh",
    "shipmill.gh",
    "shipmill.forge.gh_call",
    "shipmill.forge.app_api",
    "shipmill.store.cache",
    "shipmill.forge.item_list",
    "shipmill.items_show",
    "shipmill.domain.gate.start",
    "shipmill.ops.claim",
    "shipmill.commands.gate",
    "shipmill.domain.gate.listing",
    "shipmill.reconcile.walk",
}


def module(name: str) -> Path | None:
    """The source file of a module by its dotted name; None for a name that is no module (a
    class imported from one) or a module with no Python source"""
    try:
        spec = importlib.util.find_spec(name)
    except ModuleNotFoundError:
        return None
    origin = None if spec is None else spec.origin
    return Path(origin) if origin is not None and origin.endswith(".py") else None


def run_time(tree: ast.AST) -> list[ast.AST]:
    """A module's nodes outside `if TYPE_CHECKING:` blocks, whose imports name types alone"""
    found: list[ast.AST] = []
    todo = [tree]
    while todo:
        one = todo.pop()
        if isinstance(one, ast.If) and isinstance(one.test, ast.Name) and one.test.id == "TYPE_CHECKING":
            todo.extend(one.orelse)
            continue
        found.append(one)
        todo.extend(ast.iter_child_nodes(one))
    return found


def imported(start_at: str) -> set[str]:
    """The modules a module imports, and theirs within the package, transitively: a package
    module by its dotted name, any other by its top-level name"""
    seen: set[str] = set()
    todo = [start_at]
    while todo:
        source = module(todo.pop())
        if source is None:
            continue
        for found in run_time(ast.parse(source.read_text(encoding="utf-8"))):
            names: list[str] = []
            if isinstance(found, ast.Import):
                names = [a.name for a in found.names]
            elif isinstance(found, ast.ImportFrom) and found.module:
                names = [found.module, *(f"{found.module}.{a.name}" for a in found.names)]
            for one in names:
                own = one.startswith("shipmill")
                if own and module(one) is None:
                    continue  # a name imported from a module, not a module
                key = one if own else one.split(".")[0]
                if key not in seen:
                    seen.add(key)
                    if own:
                        todo.append(one)
    return seen


def test_s162_8_graph_build_imports_nothing_that_reads_github_the_cache_or_the_clock() -> None:
    found = imported("shipmill.domain.items.graph_build")
    assert "shipmill.domain.items.graph" in found and not (found & FORBIDDEN)
    tree = ast.parse(Path(graph_build.__file__).read_text(encoding="utf-8"))
    called = {n.func.attr for n in ast.walk(tree) if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)}
    assert not called & {"now", "today", "utcnow", "time", "monotonic"}


# -- S-162-24: each node's labels


def test_s162_24_labels_are_sorted_on_every_node_and_none_on_a_goal_or_an_unread_one() -> None:
    labels = label.Labels.of(["zeta", "Alpha", "bug"])
    rows: dict[ItemRef, graph_build.Facts] = {
        **keyed(issue(1, waits_on=(ref(9),), parent=ref(2), labels=labels), issue(2, labels=labels)),
        ref(9): Unread(ref(9), "gone"),
    }
    graph = build(rows, ref(1))
    assert graph.nodes[ref(1)].labels == ("Alpha", "bug", "zeta")  # expanded
    assert graph.nodes[ref(2)].truncated and graph.nodes[ref(2)].labels == ("Alpha", "bug", "zeta")
    assert graph.nodes[ref(9)].labels == ()


def test_s162_24_a_goals_plan_carries_both_sub_issues_and_project_on_one_alone() -> None:
    rows = keyed(
        goal(),
        plan(40, "G-1", author=AMY),
        issue(60, labels=label.Labels.of(["project"]), parent=ref(40)),
        issue(65, parent=ref(40)),
    )
    graph = build(rows, G1)
    assert graph.nodes[G1].labels == () and graph.nodes[G1].kind is Kind.GOAL
    assert {r: graph.nodes[r].labels for r in (ref(60), ref(65))} == {ref(60): ("project",), ref(65): ()}
    assert not graph.nodes[ref(60)].truncated and not graph.nodes[ref(65)].truncated


# -- the rest of part 1


def test_s162_the_depth_cap_is_the_drills_bound_and_plan_goal_one_rule() -> None:
    assert DEPTH == item_answer.DEPTH == 20
    assert graph_build.plan_goal(plan(40, "G-1", author=AMY), None) == "G-1"
    assert graph_build.plan_goal(plan(40, "G-1", labelled=False), None) is None


def test_s162_placed_state_and_holder_fill_the_nodes() -> None:
    rows = keyed(issue(1, waits_on=(ref(2),)), issue(2))
    edges_found = graph_build.edges_of({r: f for r, f in rows.items() if isinstance(f, ItemFacts)}, {}, {}, T0)
    placed = {ref(1): ("BLOCKED", Holder.AGENT), ref(2): ("NEEDS_PR", Holder.AGENT)}
    graph = graph_build.graph(rows, edges_found, ref(1), yes, as_of=T0, placed=placed)
    assert [(n.state, n.holder) for n in graph.nodes.values()] == [
        ("BLOCKED", Holder.AGENT),
        ("NEEDS_PR", Holder.AGENT),
    ]
