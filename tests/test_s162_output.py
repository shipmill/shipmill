"""Spec 162 part 2 (#3121), sections 5 and 6: the graph's text prints any `model.ItemGraph`
from the graph alone (S-162-18), and the answer types, views and fields spec 161 had are gone
(S-162-20). The graph here is built by hand, as section 5 says a test may. Spec 166 build 11
(P-3) moved `present.graph_text`'s trees into the graph's view, `GRAPH`, whose lines
`present` prints escaped"""

import ast
import datetime as dt
import inspect
import json
import re
from collections.abc import Iterable
from pathlib import Path

from shipmill import present
from shipmill.commands.items_show import ItemsShown
from shipmill.domain.items.graph import (
    Action,
    Answer,
    Because,
    ClosedShown,
    Detail,
    Edge,
    EdgeType,
    ItemGraph,
    Node,
    Outcome,
    PullShown,
    Take,
    conditions_of,
    ready_of,
)
from shipmill.domain.items.holder import Holder
from shipmill.domain.items.kind import Kind
from shipmill.domain.reference import ItemRef
from shipmill.ops import item_answer
from shipmill.views import items_show as graph_view

from .test_s158_item_cache import REPO, T0

SRC = Path(present.__file__).parent.parent


def graph_text(graph: ItemGraph, asked: Iterable[str] = ()) -> str:
    """The graph's text as `present.graph_text` printed it before spec 166 build 11: its view's
    lines, each escaped on its own line"""
    return present.printed(graph_view.graph_lines(graph, tuple(asked)))


def at(number: int) -> ItemRef:
    return ItemRef(REPO, number)


LIB = ItemRef("acme/lib", 4)
ROOT = at(7)


def node(take: Take | None, **fields: object) -> Node:
    """A node whose readiness and conditions are read off take, as section 9 reads them; a
    truncated one for none"""
    opened = fields.get("open", True) is True
    conditions = () if take is None else conditions_of(take, opened)
    found: dict[str, object] = {
        "kind": Kind.ISSUE,
        "title": "an issue",
        "url": None,
        "labels": (),
        "open": True,
        "state": "TRIAGED",
        "holder": Holder.AGENT,
        "ready": None if take is None else ready_of(take, opened, conditions),
        "conditions": conditions,
        "truncated": take is None,
    }
    return Node(**(found | fields))  # type: ignore[arg-type]


def sample() -> ItemGraph:
    """#7 waits on #3 and acme/lib#4 and is held by the hold #77; #3 waits on #77 and on #7 (a
    cycle); #9 waits on #7; #5 is a member of #7, #7 part of #2, and the pull request #8 closes
    #7. acme/lib#4 couldn't be read"""
    root_take = Take(
        Answer.NO,
        Action.BUILD,
        T0 + dt.timedelta(hours=1),
        (
            Because("blocker", at(3), f"waits on {REPO}#3", f"{REPO}#3 closing", Holder.AGENT),
            Because("blocker", LIB, "waits on acme/lib#4", "acme/lib#4 closing", Holder.ELSEWHERE),
            Because("hold", at(77), "the release hold #77 is open", "#77 closing", Holder.MAINTAINER),
        ),
    )
    three = Take(
        Answer.NO,
        Action.BUILD,
        None,
        (
            Because("blocker", ROOT, f"waits on {REPO}#7", f"{REPO}#7 closing", Holder.AGENT),
            Because("blocker", at(77), f"waits on {REPO}#77", f"{REPO}#77 closing", Holder.MAINTAINER),
        ),
    )
    member = Take(
        Answer.NO, Action.NONE, None, (Because("state", None, "reads IN_PROGRESS", "its pull", Holder.AGENT),)
    )
    nodes = {
        LIB: Node(None, None, None, (), None, None, None, None, (), True, "HTTP 502"),
        at(2): node(None, labels=("project",), title="the project"),
        at(3): node(three, title="a blocker\nwith a newline"),
        at(5): node(member, state="IN_PROGRESS", labels=("bug", "p1"), title="a sub-issue"),
        ROOT: node(root_take, state="BLOCKED", title="the root"),
        at(8): node(None, kind=Kind.PULL, state="NEEDS_DECISION", holder=Holder.MAINTAINER, title="its pull"),
        at(9): node(None, state="BLOCKED", title="a waiter"),
        at(77): node(None, labels=("shipmill-hold",), holder=Holder.MAINTAINER, title="the hold"),
    }
    edges = (
        Edge(at(3), ROOT, EdgeType.WAITS_ON, cycle=True),
        Edge(at(3), at(77), EdgeType.WAITS_ON),
        Edge(ROOT, LIB, EdgeType.WAITS_ON),
        Edge(ROOT, at(3), EdgeType.WAITS_ON),
        Edge(at(9), ROOT, EdgeType.WAITS_ON),
        Edge(ROOT, at(77), EdgeType.HOLD),
        Edge(at(5), ROOT, EdgeType.PART_OF),
        Edge(ROOT, at(2), EdgeType.PART_OF),
        Edge(at(8), ROOT, EdgeType.CLOSES),
    )
    nodes[ROOT] = node(root_take, state="BLOCKED", title="the root", url=f"https://github.com/{REPO}/issues/7")
    return ItemGraph(ROOT, T0, nodes, edges, Detail(step="run it", goals=("G-2",)))


# proves: S-162-18 (amended by #4046)
# proves: S-162-32
def test_s162_18_graph_text_prints_every_part_of_a_graph_that_has_them() -> None:
    assert graph_text(sample()) == (
        f"{REPO}#7 issue BLOCKED agent ready=no the root\n"
        f"link: https://github.com/{REPO}/issues/7\n"
        f"  {REPO}#3 closing; on #3; who agent\n"
        "  acme/lib#4 closing; on acme/lib#4; who elsewhere\n"
        "  #77 closing; on #77; who maintainer\n"
        "serves: G-2\n"
        "waits on:\n"
        "  waits_on acme/lib#4 none none ready=- (truncated) (unread: HTTP 502)\n"
        "  waits_on #3 TRIAGED agent ready=no a blocker\\nwith a newline\n"
        "    waits_on #7 BLOCKED agent ready=no (cycle) (seen) the root\n"
        "    waits_on #77 TRIAGED maintainer ready=- [shipmill-hold] (truncated) the hold\n"
        "  hold #77 TRIAGED maintainer ready=- [shipmill-hold] (truncated) (seen) the hold\n"
        "members:\n"
        "  part_of #5 IN_PROGRESS agent ready=no [bug, p1] a sub-issue\n"
        "waited by:\n"
        "  waits_on #3 TRIAGED agent ready=no (cycle) a blocker\\nwith a newline\n"
        "    waits_on #7 BLOCKED agent ready=no (seen) the root\n"
        "  waits_on #9 BLOCKED agent ready=- (truncated) a waiter\n"
        "part of: #2\n"
        "closed by: #8\n"
    )


# proves: S-162-32
def test_s162_32_a_pull_request_root_prints_its_pull_line_and_a_closed_root_its_closed_line() -> None:
    review = Take(Answer.YES, Action.REVIEW, None, ())
    url = f"https://github.com/{REPO}/pull/8"
    pull_node = node(review, kind=Kind.PULL, state=None, title="the pull", url=url)
    shown = PullShown("FAILURE", True, False, None)
    pull = ItemGraph(at(8), T0, {at(8): pull_node}, (), Detail(pull=shown, goals=()))
    assert graph_text(pull) == (
        f"{REPO}#8 pull agent ready=yes the pull\n"
        f"link: {url}\n"
        "pull: checks=FAILURE conflicts=yes draft=no review_missing=unknown\n"
        "serves: none\n"
    )
    none_yet = ItemGraph(at(8), T0, {at(8): pull_node}, (), Detail(pull=PullShown(None, None, True, True)))
    assert "pull: checks=none conflicts=unknown draft=yes review_missing=yes\n" in graph_text(none_yet)
    closed = Take(Answer.NO, Action.NONE, None, (Because("state", None, "closed", "nothing", Holder.NOBODY),))
    done = ClosedShown(Outcome.COMPLETED, T0, at(9))
    issue = node(closed, open=False, state=None, holder=None, title="done")
    text = graph_text(ItemGraph(at(7), T0, {at(7): issue}, (), Detail(closed=done)))
    assert text == (f"{REPO}#7 issue closed ready=no done\nclosed: completed {T0.isoformat()} by #9\nserves: unknown\n")
    assert "take=" not in text and "needs=" not in graph_text(sample())


def test_s162_18_a_goal_whose_only_plan_is_closed_prints_the_plan_and_its_open_project() -> None:
    goal = ItemRef(REPO, goal="G-1")
    goal_take = Take(Answer.NO, Action.NONE, None, (Because("goal", None, "project #6 open", "x", Holder.AGENT),))
    closed = Take(Answer.NO, Action.NONE, None, (Because("state", None, "closed", "nothing", Holder.NOBODY),))
    open_take = Take(Answer.YES, Action.BUILD, None, ())
    nodes = {
        at(5): node(closed, open=False, state=None, holder=None, labels=("goal-plan",), title="the plan"),
        at(6): node(open_take, labels=("project",), title="the project"),
        goal: node(goal_take, kind=Kind.GOAL, state="GOAL_PLANNED", title="Releases go out"),
    }
    edges = (Edge(at(5), goal, EdgeType.PART_OF), Edge(at(6), at(5), EdgeType.PART_OF))
    graph = ItemGraph(goal, T0, nodes, edges, Detail(by="2027-06-30"))
    text = graph_text(graph)
    assert (
        "members:\n"
        "  part_of #5 closed ready=no [goal-plan] the plan\n"
        "    part_of #6 TRIAGED agent ready=yes [project] the project\n"
    ) in text
    assert "serves:" not in text and "link:" not in text  # a goal has no page and serves none
    assert text.endswith("by: 2027-06-30\n")


def test_s162_18_an_issue_with_one_closing_pull_request_prints_its_closed_by_line() -> None:
    take = Take(Answer.YES, Action.BUILD, None, ())
    nodes = {at(7): node(take), at(8): node(None, kind=Kind.PULL)}
    graph = ItemGraph(at(7), T0, nodes, (Edge(at(8), at(7), EdgeType.CLOSES),), Detail())
    assert graph_text(graph) == (f"{REPO}#7 issue TRIAGED agent ready=yes an issue\nserves: unknown\nclosed by: #8\n")
    pull = ItemGraph(at(8), T0, {at(7): node(None), at(8): node(take, kind=Kind.PULL)}, graph.edges, Detail())
    assert "closes: #7\n" in graph_text(pull)


# proves: S-161-16 (amended by S-162-18)
def test_s162_18_present_imports_nothing_that_reads() -> None:
    trees = [ast.parse(path.read_text(encoding="utf-8")) for path in sorted((SRC / "present").glob("*.py"))]
    imported = {
        *(a.name for tree in trees for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names),
        *(n.module or "" for tree in trees for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)),
    }
    # spec 166 build 11 (P-2): the package `present` imports only its own `Result` and `views.View`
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


# proves: S-161-19 (amended by S-162-16)
def test_s162_16_json_of_the_graph_names_its_fields_as_the_model_names_them() -> None:
    shown = ItemsShown.of(sample())
    record = present.json_of(shown)
    assert list(record) == ["ok", "command", "root", "as_of", "nodes", "edges", "detail"]
    assert json.loads(present.render(shown, present.Format.JSON)) == record
    nodes = record["nodes"]
    assert isinstance(nodes, dict) and list(nodes) == [str(r) for r in sample().nodes]
    root = nodes[f"{REPO}#7"]
    assert list(root) == [
        "kind",
        "title",
        "url",
        "labels",
        "open",
        "state",
        "holder",
        "ready",
        "conditions",
        "truncated",
        "unread",
    ]
    assert root["conditions"][2] == {"missing": "#77 closing", "on": f"{REPO}#77", "who": "maintainer"}
    assert root["ready"] is False and root["url"] == f"https://github.com/{REPO}/issues/7"
    assert list(record["edges"][0]) == ["src", "dst", "type", "cycle"]  # type: ignore[index]
    detail = record["detail"]
    assert isinstance(detail, dict) and list(detail) == [
        "own",
        "step",
        "verdict",
        "verdict_error",
        "unknown",
        "by",
        "facts",
        "goals",
        "pull",
        "closed",
    ]
    assert present.render(shown, present.Format.TEXT) == graph_text(sample())


# proves: S-161-20, S-161-21, S-161-31 (amended by S-162-20 and S-162-18)
def test_s162_20_the_old_answer_its_views_and_its_text_are_gone() -> None:
    for name in (
        "conditions_of",
        "children_of",
        "line_of",
        "start_answer",
        "held_items",
        "due_of",
        "goal_answer",
    ):
        assert not hasattr(item_answer, name), name
    for name in ("text_of", "lines_of"):
        assert not hasattr(present, name), name
    assert list(inspect.signature(present.render).parameters) == [
        "answer",
        "how",
        "asked",
        "view",
    ]  # its view given, spec 169
    assert callable(item_answer.goal_root)  # the goal's own reads stay (S-161-28's tests run them)


SPECS = Path(__file__).resolve().parents[1] / "docs" / "specs"
AMENDED = (3, 4, 5, 7, 16, 18, 19, 20, 21, 23, 24, 25, 29, 30, 31)


def test_s162_22_each_amended_criterion_of_spec_161_says_so_and_keeps_its_text() -> None:
    text = (SPECS / "161-status-from-cache.md").read_text(encoding="utf-8")
    criteria = text.split("## Acceptance criteria", 1)[1].split("\n## ", 1)[0]
    entries = {
        int(block.split(":", 1)[0]): block
        for block in criteria.split("\n- S-161-")[1:]
        if block.split(":", 1)[0].isdigit()
    }
    for number in AMENDED:
        said = " ".join(entries[number].split())
        assert "Amended by spec 162 (D-213)" in said, number
        before, after = said.split("Amended by spec 162 (D-213)", 1)
        assert len(before) > 40 and "S-162-" in after, number  # the old text kept, the new criterion named
    assert not [n for n in entries if n not in AMENDED and "Amended by spec 162" in entries[n]]


def test_s162_23_the_measurement_is_written_into_the_specs_verification() -> None:
    text = (SPECS / "162-item-graph.md").read_text(encoding="utf-8")
    # an amendment sets the spec back to approved until its build lands (S-053-5); the measurement stays
    assert text.splitlines()[2] in ("status: approved", "status: built")
    verification = " ".join(text.split("## Verification", 1)[1].split())
    assert "- S-162-23: on shipmill/shipmill" in verification
    for row in ("| #3122 |", "| #3121 |", "| #2889 |", "| #3147 |", "| G-23 |"):
        assert row in verification, row
    seconds = [float(t) for t in re.findall(r"\| (\d+\.\d+) s \|", verification)]
    assert len(seconds) == 5 and max(seconds) < 5


# proves: S-162-18 (amended in #3177, D-216)
def test_3177_a_closed_node_reads_closed_and_a_pulls_null_state_is_left_out() -> None:
    """#3177: a closed node's state and holder read `closed` in place of `none none`, on the root's
    line and on a tree line; an open pull request's null state prints no `none`"""
    closed = Take(Answer.NO, Action.NONE, None, (Because("state", None, "closed", "nothing", Holder.NOBODY),))
    review = Take(Answer.YES, Action.REVIEW, None, ())
    nodes = {
        at(7): node(closed, open=False, state=None, holder=None),
        at(8): node(review, kind=Kind.PULL, state=None, holder=Holder.AGENT, title="the pull"),
    }
    graph = ItemGraph(at(7), T0, nodes, (Edge(at(8), at(7), EdgeType.CLOSES),), Detail())
    assert graph_text(graph).splitlines()[0] == f"{REPO}#7 issue closed ready=no an issue"
    pull = ItemGraph(at(8), T0, nodes, graph.edges, Detail())
    assert graph_text(pull).splitlines()[0] == f"{REPO}#8 pull agent ready=yes the pull"
    nodes[at(9)] = node(Take(Answer.YES, Action.BUILD, None, ()))
    parent = ItemGraph(at(9), T0, nodes, (Edge(at(7), at(9), EdgeType.PART_OF), *graph.edges), Detail())
    members = graph_text(parent)
    assert "  part_of #7 closed ready=no an issue\n" in members
    assert "    closes #8 agent ready=yes the pull\n" in members
    assert "none none" not in members
