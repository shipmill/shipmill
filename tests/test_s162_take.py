"""Spec 162 part 2 (#3121), section 3: the gate's take per node, built by `start.take` alone
(S-162-9), for an issue (S-162-10), a pull request (S-162-11) and a goal (S-162-15); #3119's
`clears` (S-162-12); `when` (S-162-14); and section 4's one source for `needs` and `clears`
(S-162-13), on `start.take`'s fixtures and on the graphs `items_show.answer` builds"""

import ast
import datetime as dt
from pathlib import Path

import pytest

import shipmill
from shipmill.domain.gate import start
from shipmill.domain.gate.gate_session import GateSession
from shipmill.domain.gate.start import Candidate, Facts, Room
from shipmill.domain.gate.start_record import Hold, Start
from shipmill.domain.items import graph as items_graph
from shipmill.domain.items import graph_build, label
from shipmill.domain.items import verdict as items_verdict
from shipmill.domain.items.clause import Clause, HoldState, Kind
from shipmill.domain.items.graph import EdgeType, ItemGraph
from shipmill.domain.items.holder import Holder
from shipmill.domain.items.listing import Blocker, Source
from shipmill.domain.reference import ItemRef
from shipmill.ops import item_answer
from shipmill.store.cache import Cache

from . import source_tree
from .test_s158_item_cache import REPO as REPO_W  # the item cache fixtures' repo
from .test_s158_item_cache import Forge, issue
from .test_s158_items_show import BLOCKER, ISSUE, PULL
from .test_s158_items_show import cache as cache  # noqa: F401  (a fixture)
from .test_s158_items_show import clock as clock  # noqa: F401  (a fixture)
from .test_s158_items_show import forge as forge  # noqa: F401  (a fixture)
from .test_s161_items_show import WIP, answer, candidate
from .test_s161_items_show import lone as lone  # noqa: F401  (a fixture)

SRC = Path(start.__file__).parent
MODEL = Path(shipmill.__file__).parent / "domain" / "items" / "graph.py"
REPO = "shipmill/shipmill"
NOW = dt.datetime(2026, 12, 19, 13, 40, tzinfo=dt.UTC)
HOUR = dt.timedelta(hours=1)
N = ItemRef(REPO, 3114)
BLOCKED_ON = ItemRef(REPO, 3113)


def at(number: int) -> ItemRef:
    return ItemRef(REPO, number)


def hold(kind: Kind, number: int, **fields: object) -> Hold:
    return Hold(kind, f"{REPO}#{number}", fields.pop("state", HoldState.OPEN), **fields)  # type: ignore[arg-type]


def subject(*holds: Hold, facts: Facts | None = None, **fields: object) -> start.IssueTake:
    """An open candidate for build work: its start record holds the holds given"""
    found: dict[str, object] = {
        "state": "NEEDS_PR",
        "own": Holder.AGENT,
        "candidate": Candidate(N.number, Start("NEEDS_PR", holds)),
        "facts": facts or Facts(REPO),
    }
    return start.IssueTake(N, True, **(found | fields))  # type: ignore[arg-type]


def entries(take: items_graph.Take) -> list[tuple[str, ItemRef | None, str, str]]:
    return [(b.clause, b.on, b.clears, b.who.value) for b in take.because]


def row(take: items_graph.Take) -> tuple[str, str]:
    return take.answer.value, take.action.value


# -- S-162-9: start.py alone builds a take, and each clause says what its hold is on


def test_s162_9_no_module_but_start_builds_a_take_or_a_because() -> None:
    builders = []
    for path in source_tree.files():
        if path in (SRC / "start.py", MODEL):  # graph.py declares them, start.py builds them
            continue
        for node in source_tree.nodes(path):
            if not isinstance(node, ast.Call):
                continue
            name = node.func.attr if isinstance(node.func, ast.Attribute) else getattr(node.func, "id", "")
            if name in ("Take", "Because"):
                builders.append(f"{path.name}:{node.lineno}")
    assert builders == []
    model_tree = ast.parse(MODEL.read_text(encoding="utf-8"))
    assert not [
        n for n in ast.walk(model_tree) if isinstance(n, ast.Call) and getattr(n.func, "id", "") in ("Take", "Because")
    ]


def test_s162_9_each_clause_sets_on_from_the_hold_it_read() -> None:
    blockers = {N.number: (Blocker(REPO, 3113, False, None, Source.RELATION),)}
    facts = Facts(REPO, blockers, wip=Room(1, (5,)), held=(77, 78))
    found = start.holds(
        Candidate(
            N.number,
            Start(
                "NEEDS_PR",
                (
                    hold(Kind.BLOCKER, 3120),
                    hold(Kind.SPEC, 3200),
                    hold(Kind.REVERT, 3201),
                    hold(Kind.VETO, 3202, until=NOW + HOUR),
                ),
            ),
        ),
        facts,
        NOW,
    )
    assert [(h.clause, h.on) for h in found] == [
        (Clause.BLOCKER, BLOCKED_ON),
        (Clause.BLOCKER, at(3120)),
        (Clause.SPEC, at(3200)),
        (Clause.REVERT, at(3201)),
        (Clause.VETO, at(3202)),
        (Clause.WIP, None),
        (Clause.HOLD, at(77)),
        (Clause.HOLD, at(78)),
    ]
    assert [h.clears for h in found if h.clause is Clause.HOLD] == ["#77 closing", "#78 closing"]


def test_s162_9_a_stack_hold_is_on_its_base_pull_request() -> None:
    facts = start.Facts(REPO, opened=frozenset({3210}), asked_items=frozenset({3210}))
    found = start.holds(Candidate(N.number, Start("NEEDS_PR", (hold(Kind.BLOCKER, 3113, pr=3210),))), facts, NOW)
    assert [(h.clause, h.on) for h in found] == [(Clause.STACK, at(3210))]


# -- S-162-10: an issue's take, the first row of section 3's table that matches


def test_s162_10_a_closed_issue_is_not_taken() -> None:
    take = start.take(start.IssueTake(N, False), NOW)
    assert row(take) == ("no", "none") and entries(take) == [("state", None, start.CLOSED_CLEARS, "nobody")]


def test_s162_10_an_unread_relation_makes_the_take_unknown() -> None:
    take = start.take(start.IssueTake(N, True, unread=((BLOCKED_ON, "HTTP 502"),)), NOW)
    assert row(take) == ("unknown", "none")
    assert [(b.clause, b.on, b.reason, b.who) for b in take.because] == [
        ("unread", BLOCKED_ON, "HTTP 502", Holder.NOBODY)
    ]


def test_s162_10_an_open_issue_with_no_start_record_reads_its_state() -> None:
    found = start.IssueTake(N, True, "NEEDS_DECISION", Holder.MAINTAINER, why="the maintainer answers")
    take = start.take(found, NOW)
    assert row(take) == ("no", "none")
    assert [(b.clause, b.reason, b.clears, b.who) for b in take.because] == [
        ("state", "reads NEEDS_DECISION", "the maintainer answers", Holder.MAINTAINER)
    ]
    reasoned = start.take(start.IssueTake(N, True, "BLOCKED", Holder.NOBODY, reason="waits on #3", why="w"), NOW)
    assert reasoned.because[0].clears == "waits on #3"  # the walk reading's reason first


def test_s162_10_a_handed_candidate_waits_on_its_session() -> None:
    take = start.take(subject(hand=start.Hand(GateSession("abc"), NOW + HOUR)), NOW)
    assert row(take) == ("no", "build") and take.when == NOW + HOUR
    assert entries(take) == [("hand", None, "the session abc's end", "agent")]


@pytest.mark.parametrize(
    ("holds", "facts", "found"),
    [
        (
            (hold(Kind.BLOCKER, 3113),),
            Facts(REPO),
            [("blocker", BLOCKED_ON, f"{REPO}#3113 closing", "maintainer")],
        ),
        (
            (hold(Kind.BLOCKER, 3113, pr=3210),),
            Facts(REPO, opened=frozenset({3210}), asked_items=frozenset({3210})),
            [("stack", at(3210), "the answer on #3210", "maintainer")],
        ),
        (
            (hold(Kind.SPEC, 3200),),
            Facts(REPO),
            [("spec", at(3200), f"{REPO}#3200 merging (closing it unmerged refuses the spec)", "agent")],
        ),
        (
            (hold(Kind.REVERT, 3201),),
            Facts(REPO),
            [("revert", at(3201), f"{REPO}#3201 merging or closing", "agent")],
        ),
        (
            (hold(Kind.VETO, 3202, until=NOW + HOUR),),
            Facts(REPO),
            [("veto", at(3202), "2026-12-19T14:40:00Z passing with no veto", "agent")],
        ),
        (
            (),
            Facts(REPO, wip=Room(1, (5,))),
            [("wip", None, "an in-progress pull request merging or closing", "agent")],
        ),
        (
            (),
            Facts(REPO, asked=start.Asked(1, (5,))),
            [("questions", None, "1 answer(s)", "maintainer")],
        ),
        (
            (),
            Facts(REPO, held=(77, 78)),
            [("hold", at(77), "#77 closing", "maintainer"), ("hold", at(78), "#78 closing", "maintainer")],
        ),
    ],
)
def test_s162_10_a_held_candidate_names_each_clause_that_holds_it(
    holds: tuple[Hold, ...], facts: Facts, found: list[tuple[str, ItemRef | None, str, str]]
) -> None:
    """`who`: an entry on an item of the node's own repo is that node's holder (here #3113 the
    maintainer's, #3200 to #3202 the agent's); with no node placed, the clause's own holder"""
    holders = {BLOCKED_ON: Holder.MAINTAINER, at(3200): Holder.AGENT, at(3201): Holder.AGENT, at(3202): Holder.AGENT}
    take = start.take(subject(*holds, facts=facts), NOW, holders)
    assert row(take) == ("no", "build") and entries(take) == found


def test_s162_10_the_3114_fixture_waits_on_3113_by_its_relation() -> None:
    blockers = {N.number: (Blocker(REPO, 3113, False, None, Source.RELATION),)}
    take = start.take(subject(facts=Facts(REPO, blockers)), NOW, {BLOCKED_ON: Holder.AGENT})
    assert row(take) == ("no", "build")
    assert [(b.clause, b.on, b.reason, b.clears, b.who) for b in take.because] == [
        ("blocker", BLOCKED_ON, f"waits on {REPO}#3113 (relation)", f"{REPO}#3113 closing", Holder.AGENT)
    ]


def test_s162_10_another_repos_item_is_held_elsewhere() -> None:
    take = start.take(subject(Hold(Kind.BLOCKER, "acme/lib#4", HoldState.OPEN)), NOW)
    assert entries(take) == [("blocker", ItemRef("acme/lib", 4), "acme/lib#4 closing", "elsewhere")]


def test_s162_10_a_candidate_held_by_nothing_is_taken() -> None:
    take = start.take(subject(hold(Kind.BLOCKER, 3113, state=HoldState.CLOSED)), NOW)
    assert row(take) == ("yes", "build") and take.because == ()


# -- S-162-11: a pull request's take, from its stored verdict with the land window applied

HEAD = "abc1234"


def pulled(**fields: object) -> start.PullTake:
    return start.PullTake(at(3107), **({"open": True, "head": HEAD} | fields))  # type: ignore[arg-type]


def verdict(word: str, *nexts: str) -> start.Verdict:
    return start.Verdict(word, tuple((f"C{n}", f"refused {n}", f"fix {n}", nxt) for n, nxt in enumerate(nexts)))


def test_s162_11_a_merged_pull_request_is_not_taken() -> None:
    take = start.take(pulled(open=False, merged=True), NOW)
    assert row(take) == ("no", "none") and [b.reason for b in take.because] == ["merged"]


def test_s162_11_a_question_waits_on_the_maintainer() -> None:
    take = start.take(pulled(asked=True, verdict=verdict("READY")), NOW)
    assert row(take) == ("no", "none") and entries(take) == [
        ("question", None, f"the answer on {REPO}#3107", "maintainer")
    ]


def test_s162_11_a_shipmill_wait_holds_it_whatever_its_verdict() -> None:
    take = start.take(pulled(waits=(at(50),), verdict=verdict("READY")), NOW, {at(50): Holder.AGENT})
    assert row(take) == ("no", "none") and entries(take) == [("blocker", at(50), f"{REPO}#50 closing", "agent")]


def test_s162_11_no_stored_verdict_at_its_head_is_unknown_and_the_gate_reviews_it() -> None:
    take = start.take(pulled(), NOW)
    assert row(take) == ("unknown", "review")
    assert [(b.clause, b.reason, b.clears, b.who) for b in take.because] == [
        ("verdict", f"not judged at {HEAD}", f"the gate's run of pr_gate.py at {HEAD}", Holder.AGENT)
    ]


def test_s162_11_an_unreadable_verdict_is_unknown_with_why() -> None:
    take = start.take(pulled(error="unread at abc1234: HTTP 502"), NOW)
    assert row(take) == ("unknown", "review") and take.because[0].reason == "unread at abc1234: HTTP 502"


def test_s162_11_ready_queued_and_pending() -> None:
    assert row(start.take(pulled(verdict=verdict("READY")), NOW)) == ("yes", "land")
    queued = start.Verdict("QUEUED", queued=("outside the land window",), opens=NOW + HOUR)
    take = start.take(pulled(verdict=queued), NOW)
    assert row(take) == ("no", "land") and take.when == NOW + HOUR
    assert [(b.clause, b.reason, b.who) for b in take.because] == [("window", "outside the land window", Holder.NOBODY)]
    pending = start.take(pulled(verdict=verdict("PENDING")), NOW)
    assert row(pending) == ("no", "land") and [(b.clause, b.who) for b in pending.because] == [("ci", Holder.NOBODY)]


@pytest.mark.parametrize("word", sorted(items_verdict.VERDICT_WORDS - {"READY", "PENDING"}))
def test_s162_11_another_word_is_the_maintainers_or_the_gates(word: str) -> None:
    mine = start.take(pulled(verdict=verdict(word, "maintainer", "gate")), NOW)
    assert row(mine) == ("no", "none")
    assert [(b.clause, b.reason, b.clears, b.who) for b in mine.because] == [
        ("C0", "refused 0", "fix 0", Holder.MAINTAINER),
        ("C1", "refused 1", "fix 1", Holder.AGENT),
    ]
    assert row(start.take(pulled(verdict=verdict(word, "gate", "you")), NOW)) == ("yes", "review")


def test_s162_11_the_take_runs_no_pr_gate() -> None:
    """start.py reads the stored verdict it is given: it imports nothing that runs a process"""
    tree = ast.parse((SRC / "start.py").read_text(encoding="utf-8"))
    imported = {
        *(a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names),
        *(n.module or "" for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)),
    }
    assert not imported & {"subprocess", "shipmill.pr_gate", "shipmill.scripts", "os"}
    assert "pr_gate" not in {n.id for n in ast.walk(tree) if isinstance(n, ast.Name)}


# -- S-162-12: #3119, a note that lists linked pull requests is never what clears an issue


def test_s162_12_an_issue_in_progress_clears_by_its_open_pull_request_merging() -> None:
    found = start.IssueTake(N, True, "IN_PROGRESS", Holder.AGENT, note="#3107:open", closes=(at(3107),))
    assert entries(start.take(found, NOW, {at(3107): Holder.AGENT})) == [
        ("state", at(3107), f"{REPO}#3107 merging", "agent")
    ]


def test_s162_12_a_merged_part_pull_request_never_clears_a_non_candidate() -> None:
    found = start.IssueTake(N, True, "NEEDS_PR", Holder.AGENT, note="#3104:merged(part)", why="a pull request")
    take = start.take(found, NOW)
    assert not [b for b in take.because if "3104" in b.clears]
    assert [b.clears for b in take.because] == ["a pull request"]


# -- S-162-14: when, the earliest moment the take changes on its own


def test_s162_14_when_is_the_earliest_of_each_source_and_null_with_none() -> None:
    assert start.take(subject(), NOW).when is None
    assert start.take(subject(answer_by=NOW + 3 * HOUR), NOW).when == NOW + 3 * HOUR
    veto = hold(Kind.VETO, 3202, until=NOW + 2 * HOUR)
    assert start.take(subject(veto), NOW).when == NOW + 2 * HOUR
    assert start.take(subject(hand=start.Hand(None, NOW + 4 * HOUR)), NOW).when == NOW + 4 * HOUR
    assert start.take(subject(until=NOW + 5 * HOUR), NOW).when == NOW + 5 * HOUR
    queued = start.Verdict("QUEUED", queued=("outside the window",), opens=NOW + 6 * HOUR)
    assert start.take(pulled(verdict=queued), NOW).when == NOW + 6 * HOUR
    both = subject(veto, answer_by=NOW + 3 * HOUR, until=NOW + HOUR)
    assert start.take(both, NOW).when == NOW + HOUR


# -- S-162-13: needs, an edge's clears and the take's because are one fact


def invariants(graph: ItemGraph) -> None:
    """Section 4 on a whole graph: each node's needs are its because's clears in order; each
    entry with `on` names a node joined to it by exactly one edge carrying its clears, of the
    clause's type; and no other edge carries a clears"""
    named: set[tuple[object, ...]] = set()
    for ref, node in graph.nodes.items():
        take = node.take
        if take is None:
            assert node.needs == ()
            continue
        assert node.needs == tuple(b.clears for b in take.because)
        for b in take.because:
            if b.on is None or b.on not in graph.nodes:
                continue
            between = [e for e in graph.edges if {e.src, e.dst} == {ref, b.on} and e.clears == b.clears]
            assert len(between) == 1, (ref, b)
            edge = between[0]
            if edge.src == ref:
                assert edge.type in graph_build.CLAUSE_TYPES[b.clause], (ref, b, edge)
            else:
                assert edge.type in (EdgeType.PART_OF, EdgeType.CLOSES), (ref, b, edge)
            named.add(edge.key)
    assert all(e.clears is None for e in graph.edges if e.key not in named)


def test_s162_13_needs_and_clears_read_off_the_take_on_items_shows_graphs(cache: Cache, lone: Forge) -> None:
    lone.put(issue(40))
    lone.put(issue(77, labels=label.Labels.of(["shipmill-hold"])))
    base = {"kind": "blocker", "on": f"{REPO_W}#40", "state": "open", "until": None, "vetoed": None, "pr": None}
    record = {"unheld": "NEEDS_PR", "holds": [base]}
    graphs = [
        answer(cache, ISSUE, WIP, start_of=lambda derivation: lambda facts: record if facts.number == ISSUE else None),
        answer(cache, ISSUE, WIP, start_of=candidate, limits=item_answer.Limits(wip=1, questions=1)),
        answer(cache, PULL, WIP),
        answer(cache, 40, WIP),
    ]
    for graph in graphs:
        invariants(graph)
    held = graphs[0].nodes[graphs[0].root]
    assert held.needs and [e.clears for e in graphs[0].edges if e.clears] != []


def test_s162_13_an_issue_in_progress_clears_over_its_closes_edge(cache: Cache, forge: Forge) -> None:
    """#11 is IN_PROGRESS with `#9:open` as its note, #9 closing it: its state entry is on #9, and
    the `closes` edge from #9 carries its clears"""
    graph = answer(cache, BLOCKER, WIP)
    invariants(graph)
    node = graph.nodes[graph.root]
    assert node.needs == (f"{REPO_W}#{PULL} merging",)
    (edge,) = [e for e in graph.edges if e.clears is not None and e.dst == graph.root]
    assert (edge.src.number, edge.type) == (PULL, EdgeType.CLOSES)


def test_s162_13_the_unit_takes_name_a_clause_with_a_type_or_a_membership() -> None:
    """Every clause start.take names with an item maps to the edge that holds it (section 4)"""
    for clause in Clause:
        if clause in (Clause.CLAIM, Clause.WIP, Clause.QUESTIONS, Clause.FOUND):  # spec 165: found names no item
            continue
        assert graph_build.CLAUSE_TYPES[clause.value]
