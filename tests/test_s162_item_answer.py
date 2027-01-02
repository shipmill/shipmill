"""Spec 162 section 9 (#4046, D-268): `items show N` answers about the item alone. No field comes
from the gate's tick, hand or walk records (S-162-25, S-162-26); each expanded node carries `ready`
and `conditions`, each condition said once (S-162-27, S-162-29); `detail` gains `goals`, `pull` and
`closed` (S-162-30, S-162-31); no skill or doc names a field or view that went (S-162-33); and a
node's holder is the `who` of its first condition in S-094-5's order (S-162-35)"""

import ast
import dataclasses
import datetime as dt
import itertools
import json
import re
from collections.abc import Iterator, Mapping
from pathlib import Path

import pytest

from shipmill.commands import items_show
from shipmill.domain import author as domain_author
from shipmill.domain.gate import start
from shipmill.domain.gate.gate_session import GateSession
from shipmill.domain.gate.start import Candidate, Facts, Room
from shipmill.domain.gate.start_record import Start
from shipmill.domain.items import graph as items_graph
from shipmill.domain.items import graph_build, item
from shipmill.domain.items.graph import Action, Answer, Because, ItemCondition, ItemGraph, Node, Take
from shipmill.domain.items.holder import PRECEDENCE, Holder
from shipmill.domain.items.item import Closed, CloseEvent, ItemFacts, MergeState, PullFacts, Rollup
from shipmill.domain.items.kind import Kind
from shipmill.domain.items.listing import Blocker, Source
from shipmill.domain.items.state import Triaged
from shipmill.domain.items.triage_states import states
from shipmill.domain.marks import codec
from shipmill.domain.reference import ItemRef
from shipmill.host.origin_head import state_folder
from shipmill.ops import item_answer
from shipmill.store.cache import Cache
from shipmill.store.gate_records import gate_record

from . import items, verdicts
from .test_s158_item_cache import HEAD_A, REPO, T0, Forge, Runner, github_reads, iso, issue, open_node, pull, ref
from .test_s158_items_show import ISSUE, PULL, S149_3, Rules, run
from .test_s158_items_show import cache as cache  # noqa: F401  (a fixture)
from .test_s158_items_show import checkout as checkout  # noqa: F401  (a fixture)
from .test_s158_items_show import clock as clock  # noqa: F401  (a fixture)
from .test_s158_items_show import forge as forge  # noqa: F401  (a fixture)
from .test_s161_goal_show import Direction, plan
from .test_s161_goal_show import body as own_body
from .test_s161_goal_show import direction as direction  # noqa: F401  (a fixture)
from .test_s161_goal_show import run as run_goal
from .test_s161_items_show import answer, answered

ROOT = Path(__file__).resolve().parents[1]
SRC = Path(item_answer.__file__).resolve().parents[1]
NOW = dt.datetime(2026, 12, 19, 13, 40, tzinfo=dt.UTC)
AMY = domain_author.Author("amy", domain_author.Association.OWNER)
GONE = ("take", "needs", "walk", "walk_error", "reason", "until", "session", "tier")
VIEWS = ("item", "tree", "waits", "waited-by", "members")


def keys_of(value: object) -> Iterator[tuple[str, object]]:
    """Every key of a JSON value at any depth, with the mapping it is in"""
    if isinstance(value, dict):
        for key, found in value.items():
            yield key, value
            yield from keys_of(found)
    elif isinstance(value, list):
        for found in value:
            yield from keys_of(found)


# -- S-162-25: no field from the gate's tick, hand or walk records


def gate_files(checkout: Path) -> None:
    """The gate's files of the checkout's repo: a tick that walked #4 and #9 HANDED to a session,
    with a reason and an until, and a hand of each within the retry"""
    folder = state_folder(checkout)
    assert folder is not None
    folder.mkdir(parents=True, exist_ok=True)
    later = (T0 + dt.timedelta(hours=9)).isoformat()
    walked = [
        {
            "number": n,
            "walk": "handed",
            "reason": f"handed to s-{n}",
            "until": later,
            "own": "agent",
            "session": f"s-{n}",
        }
        for n in (ISSUE, PULL)
    ]
    tick: dict[str, object] = {"at": T0.isoformat(), "action": "LAUNCHED", "reason": "handed", "fix": None}
    tick |= {"failing": None, "running": None, "in_flight": None, "items": walked}
    (folder / "tick.json").write_text(json.dumps(tick), encoding="utf-8")
    hands: dict[str, dict[str, str | None]] = {f"NEEDS_PR #{ISSUE}": {"session": f"s-{ISSUE}", "at": T0.isoformat()}}
    hands[f"PRS_PARKED #{PULL}"] = {"session": f"s-{PULL}", "at": T0.isoformat(), "head": HEAD_A, "rollup": None}
    (folder / "handed.json").write_text(json.dumps(hands), encoding="utf-8")
    kept = gate_record(folder, REPO, own_repo=True)  # the files the gate reads, as it reads them
    assert set(kept.walked) == {ref(ISSUE), ref(PULL)} and set(kept.handed) == {ref(ISSUE), ref(PULL)}


def test_s162_25_the_answer_is_the_same_with_and_without_the_gates_files(
    checkout: Path, forge: Forge, capsys: pytest.CaptureFixture[str]
) -> None:
    before = {}
    for number in (ISSUE, PULL):  # an open issue and an open pull request
        assert run(checkout, forge, str(number), "--view", "tree", "--json") == 0
        before[number] = capsys.readouterr().out
    gate_files(checkout)
    for number in (ISSUE, PULL):
        assert run(checkout, forge, str(number), "--view", "tree", "--json") == 0
        after = capsys.readouterr().out
        assert after == before[number], number
        for said in (f"s-{number}", "handed", (T0 + dt.timedelta(hours=9)).isoformat()[:16]):
            assert said not in after, (number, said)  # no session, no hand and no retry time
    issue_answer = json.loads(before[ISSUE])
    assert issue_answer["detail"]["own"] == "postponed"  # the holder S-149-3's state names, not the walk's agent


def test_s162_25_items_show_reads_no_gate_record() -> None:
    tree = ast.parse(Path(items_show.__file__).read_text(encoding="utf-8"))
    names = {a.name for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) for a in n.names}
    modules = {n.module for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)}
    assert "gate_record" not in names and "shipmill.store.gate_records" not in modules


# -- S-162-26: no key of the gate's queue at any depth, and the keys section 9 adds


def assert_section_9_keys(record: Mapping[str, object]) -> None:
    found = list(keys_of(record))
    assert not [k for k, _ in found if k in GONE]
    edges = record["edges"]
    assert isinstance(edges, list) and all("clears" not in e for e in edges)
    nodes = record["nodes"]
    assert isinstance(nodes, dict) and nodes
    assert all({"url", "ready", "conditions"} <= set(n) for n in nodes.values())
    detail = record["detail"]
    assert isinstance(detail, dict) and {"goals", "pull", "closed"} <= set(detail)
    facts = detail["facts"]
    assert not isinstance(facts, dict) or "goal" not in facts


def test_s162_26_no_view_of_an_item_or_a_goal_names_a_key_that_went(
    checkout: Path, forge: Forge, direction: Direction, capsys: pytest.CaptureFixture[str]
) -> None:
    for number in (ISSUE, PULL):
        for view in VIEWS:
            assert run(checkout, forge, str(number), "--view", view, "--json") == 0
            assert_section_9_keys(json.loads(capsys.readouterr().out))
    forge.put(plan(40))
    for view in VIEWS:
        assert run_goal(checkout, forge, direction, "G-1", "--view", view, "--json") == 0
        assert_section_9_keys(json.loads(capsys.readouterr().out))


# -- S-162-27: each condition once, in the answer's JSON too


def test_s162_27_each_conditions_text_occurs_once_in_the_answers_json(cache: Cache) -> None:
    for number in (ISSUE, PULL, 11):
        found = answer(cache, number)
        text = json.dumps(items_graph_json(found))
        for ref_, node in found.nodes.items():
            assert len(set(node.conditions)) == len(node.conditions), ref_
        said = [c.missing for n in found.nodes.values() for c in n.conditions]
        for missing in said:
            value = json.dumps(missing)
            assert text.count(value) == said.count(missing), (number, missing)  # as that condition's value alone


def items_graph_json(found: ItemGraph) -> object:
    from shipmill import present

    return present.json_of(found)


def test_s162_27_on_the_3114_fixture_the_blocker_is_said_once() -> None:
    """S-162-5's project family, #3114 waiting on #3113, each expanded take read off its blocking edges"""
    three113, three114, project = ref(3113), ref(3114), ref(2889)
    facts = {
        project: issue(2889, children=(three113, three114)),
        three113: issue(3113, parent=project),
        three114: issue(3114, parent=project, waits_on=(three113,), blocked_by=(three113,)),
    }
    edges = graph_build.edges_of(facts, {}, {}, T0)

    def take_of(found: ItemRef, holders: graph_build.Holders) -> Take:
        on = [e.dst for e in edges if e.src == found and e.type.blocking]
        if not on:
            return Take(Answer.YES, Action.BUILD, None, ())
        why = tuple(Because("blocker", o, f"waits on {o}", f"{o} closing", holders.get(o) or Holder.NOBODY) for o in on)
        return Take(Answer.NO, Action.BUILD, None, why)

    placed = {r: ("NEEDS_PR", Holder.AGENT) for r in facts}
    for root in (three113, three114, project):
        found = graph_build.graph(facts, edges, root, take_of, as_of=T0, placed=placed)
        text = json.dumps(items_graph_json(found))
        assert text.count(json.dumps(f"{three113} closing")) == 1
        assert found.nodes[three114].conditions == (ItemCondition(f"{three113} closing", three113, Holder.AGENT),)


# -- S-162-29: ready, a property of the item


def take(subject: start.Subject, holders: Mapping[ItemRef, Holder | None] | None = None) -> Take:
    return start.take(subject, NOW, holders)


def ready(subject: start.Subject, opened: bool = True) -> tuple[bool, tuple[ItemCondition, ...]]:
    found = take(subject)
    conditions = items_graph.conditions_of(found, opened, start.missing)
    return items_graph.ready_of(found, opened, conditions), conditions


def candidate(*, facts: Facts | None = None, **fields: object) -> start.IssueTake:
    n = ItemRef(REPO, 4014)
    found: dict[str, object] = {
        "state": "NEEDS_PR",
        "own": Holder.AGENT,
        "candidate": Candidate(4014, Start("NEEDS_PR", ())),
    }
    return start.IssueTake(n, True, **(found | {"facts": facts or Facts(REPO)} | fields))  # type: ignore[arg-type]


def test_s162_29_ready_is_true_exactly_for_an_open_item_with_no_condition() -> None:
    handed = candidate(hand=start.Hand(GateSession("abc"), NOW + dt.timedelta(hours=3)))  # the #4014 case
    assert take(handed).answer is Answer.NO and ready(handed) == (True, ())
    assert ready(candidate(facts=Facts(REPO, wip=Room(1, (5,))))) == (True, ())  # held by [agents] wip alone
    windowed = start.Verdict("QUEUED", queued=("outside the land window",), opens=NOW + dt.timedelta(hours=1))
    queued = start.PullTake(ItemRef(REPO, 9), True, head="abc1234", verdict=windowed)  # READY, held by the window
    assert ready(queued) == (True, ())
    blocked = candidate(facts=Facts(REPO, {4014: (Blocker(REPO, 3113, False, None, Source.RELATION),)}))
    assert ready(blocked)[0] is False and ready(blocked)[1]
    assert ready(start.IssueTake(ItemRef(REPO, 4014), False), opened=False) == (False, ())  # closed: no condition
    unread = start.IssueTake(ItemRef(REPO, 4014), True, unread=((ref(3113), "HTTP 502"),))
    assert ready(unread)[0] is False


def test_s162_29_a_truncated_node_has_no_ready_and_no_condition(cache: Cache) -> None:
    found = answer(cache, ISSUE)
    truncated = [n for n in found.nodes.values() if n.truncated]
    assert truncated and all(n.ready is None and n.conditions == () for n in truncated)
    assert all(n.ready is not None for n in found.nodes.values() if not n.truncated)


# -- S-162-30: a pull request's checks, conflicts, draft and review


def pulled(
    merge: MergeState = MergeState.CLEAN, rollup: Rollup | None = Rollup.SUCCESS, draft: bool = False
) -> ItemFacts:
    facts = PullFacts(HEAD_A, "main", draft, merge, rollup)
    return ItemFacts(ref(9), Kind.PULL, title="pull 9", updated_at=iso(T0), pull=facts)


def stored(word: str) -> item_answer.ShownVerdict:
    return item_answer.ShownVerdict(word, (f"#9 {word} state=x",), (), T0, stored=word)


def test_s162_30_a_pull_requests_checks_conflicts_draft_and_review() -> None:
    for rollup in (Rollup.SUCCESS, Rollup.FAILURE, Rollup.PENDING):
        shown = item_answer.pull_shown(pulled(rollup=rollup), None)
        assert shown is not None and shown.checks == rollup.value
    assert item_answer.pull_shown(pulled(rollup=None), None) == items_graph.PullShown(None, False, False, None)
    conflicts = {}
    for merge in MergeState:
        shown = item_answer.pull_shown(pulled(merge=merge), None)
        assert shown is not None
        conflicts[merge] = shown.conflicts
    assert conflicts[MergeState.DIRTY] is True and conflicts[MergeState.UNKNOWN] is None
    assert conflicts[MergeState.CLEAN] is False and conflicts[MergeState.BLOCKED] is False
    assert item_answer.pull_shown(pulled(draft=True), None) == items_graph.PullShown("SUCCESS", False, True, None)
    review = {
        w: item_answer.pull_shown(pulled(), stored(w))
        for w in ("UNREVIEWED", "READY", "FAILED", "PENDING", "NEEDS_DECISION")
    }
    assert {w: None if s is None else s.review_missing for w, s in review.items()} == {
        "UNREVIEWED": True,
        "READY": False,
        "FAILED": None,
        "PENDING": None,
        "NEEDS_DECISION": None,
    }
    assert item_answer.pull_shown(pulled(), None) == items_graph.PullShown("SUCCESS", False, False, None)  # none stored
    assert item_answer.pull_shown(issue(4), None) is None


def test_s162_30_the_held_ready_verdict_still_says_the_review_is_there() -> None:
    """A stored READY the land window holds reads QUEUED: its review is still there"""
    held = item_answer.ShownVerdict("QUEUED", ("#9 QUEUED state=x",), (), T0, stored="READY")
    assert item_answer.pull_shown(pulled(), held) == items_graph.PullShown("SUCCESS", False, False, False)


def test_s162_30_an_issues_and_a_goals_detail_has_no_pull(cache: Cache, direction: Direction) -> None:
    assert answer(cache, ISSUE).detail.pull is None
    found = answer(cache, PULL).detail.pull  # the fixture's pull request: checks pending, merge state BLOCKED
    assert found == items_graph.PullShown("PENDING", False, False, None)
    from .test_s161_goal_show import show

    assert show(cache, direction).detail.pull is None


# -- S-162-31: how a closed item ended, and the goals an item serves


def closed_issue(how: Closed, by: int | None = None) -> ItemFacts:
    close = CloseEvent(T0, "amy", pull=by)
    return issue(7, open=False, closed_at=iso(T0), closed_as=how, close=close)


def test_s162_31_a_closed_items_outcome_time_and_closing_pull_request() -> None:
    merged = dataclasses.replace(pull(9), open=False, closed_at=iso(T0), closed_as=Closed.MERGED)
    assert item_answer.closed_shown(merged) == items_graph.ClosedShown(items_graph.Outcome.MERGED, T0, None)
    by = item_answer.closed_shown(closed_issue(Closed.COMPLETED, 29))
    assert by == items_graph.ClosedShown(items_graph.Outcome.COMPLETED, T0, ref(29))  # the #4027 case, by #4029
    assert by is not None and str(by.by) == f"{REPO}#29"
    hand = item_answer.closed_shown(closed_issue(Closed.COMPLETED))
    assert hand == items_graph.ClosedShown(items_graph.Outcome.COMPLETED, T0, None)
    for how in (Closed.NOT_PLANNED, Closed.DUPLICATE):
        assert item_answer.closed_shown(closed_issue(how)) == items_graph.ClosedShown(
            items_graph.Outcome.DECLINED, T0, None
        )
    unmerged = dataclasses.replace(pull(9), open=False, closed_at=iso(T0), closed_as=Closed.UNMERGED)
    assert item_answer.closed_shown(unmerged) == items_graph.ClosedShown(items_graph.Outcome.DECLINED, T0, None)
    no_reason = issue(7, open=False, closed_at=iso(T0))
    assert item_answer.closed_shown(no_reason) == items_graph.ClosedShown(None, T0, None)
    assert item_answer.closed_shown(issue(7)) is None


def read_closed(state: str, closer: dict[str, object] | None) -> tuple[ItemFacts, str]:
    """#4076: issue 7 as the item cache's read of it answers (the read `items show` builds its root
    from), its last close event's closer given, and the query that read sent"""
    node = {**open_node(7), "state": state, "stateReason": None if state == "OPEN" else "COMPLETED"}
    node["closedAt"] = None if state == "OPEN" else iso(T0)
    event = {"createdAt": iso(T0), "actor": {"__typename": "User", "login": "amy"}, "closer": closer}
    node["closeEvent"] = {"nodes": [event]}
    runner = Runner({(REPO, 7): node})
    facts = github_reads(runner).item(ref(7))
    return facts, runner.queries[0][1]


def test_s162_31_the_item_caches_read_names_the_pull_request_that_closed_an_issue() -> None:
    """proves: S-162-31 (#4076): the read of a closed issue asks for its last close event and its
    closer, a native field (D-198), so `by` is the pull request GitHub says closed it"""
    facts, query = read_closed("CLOSED", {"__typename": "PullRequest", "number": 4075})
    assert "closeEvent: timelineItems(itemTypes: [CLOSED_EVENT], last: 1)" in query
    assert facts.close == CloseEvent(T0, "amy", pull=4075)
    shown = item_answer.closed_shown(facts)
    assert shown == items_graph.ClosedShown(items_graph.Outcome.COMPLETED, T0, ref(4075))
    by_commit, _ = read_closed("CLOSED", {"__typename": "Commit", "abbreviatedOid": "abc1234"})
    assert by_commit.close == CloseEvent(T0, "amy", commit="abc1234")
    assert item_answer.closed_shown(by_commit) == items_graph.ClosedShown(items_graph.Outcome.COMPLETED, T0, None)
    reopened, _ = read_closed("OPEN", {"__typename": "PullRequest", "number": 4075})
    assert reopened.close is None and item_answer.closed_shown(reopened) is None


def test_s162_31_an_issue_a_project_closed_reads_with_no_closing_pull_request() -> None:
    """proves: S-162-31 (#4077 review): GitHub's Closer union holds ProjectV2 too (a project's
    workflow closes an issue), so the item cache's read of such an issue still reads, its close
    naming neither a pull request nor a commit, and `by` is null; before the close event was asked
    such an issue read, and asking it doesn't make the item unreadable"""
    facts, _ = read_closed("CLOSED", {"__typename": "ProjectV2"})
    assert facts.close == CloseEvent(T0, "amy")
    assert item_answer.closed_shown(facts) == items_graph.ClosedShown(items_graph.Outcome.COMPLETED, T0, None)


def triaged(text: str, minute: int = 0) -> item.Remark:
    """A trusted author's triage verdict comment, as the cache keeps it"""
    at = T0 + dt.timedelta(minutes=minute)
    marks = tuple(m for m in codec.parse(text, AMY, at, REPO) if isinstance(m, codec.Marker))
    return item.Remark(AMY, at, agent=True, id=100 + minute, marks=marks)


def test_s162_31_the_goals_an_item_serves() -> None:
    serves_g2 = triaged(verdicts.verdict("feature", serves=("G-2",), repo=REPO))
    assert item_answer.goals_of(issue(2088, comments=(serves_g2,)), None) == ("G-2",)  # the #2088 case
    body = own_body(items.pair(serves=("G-1",), repo=REPO))
    assert item_answer.goals_of(issue(2088, body=body, comments=(serves_g2,)), None) == ("G-1", "G-2")
    bug = triaged(verdicts.verdict("implement", repo=REPO))
    assert item_answer.goals_of(issue(2088, comments=(bug,)), None) == ()  # a verdict naming no goal
    assert item_answer.goals_of(issue(2088), None) is None  # no serves pair or reading, no verdict
    facts = PullFacts(HEAD_A, "main", False, MergeState.CLEAN, None, serves=("G-15", "G-23"))
    served = ItemFacts(ref(9), Kind.PULL, title="pull", updated_at=iso(T0), pull=facts)
    assert item_answer.goals_of(served, None) == ("G-15", "G-23")
    newest = triaged(verdicts.verdict("feature", serves=("G-3",), repo=REPO), minute=5)
    assert item_answer.goals_of(issue(2088, comments=(serves_g2, newest)), None) == ("G-3",)  # the newest verdict's


def test_s162_31_a_closed_roots_detail_in_the_answer(cache: Cache, forge: Forge) -> None:
    forge.put(closed_issue(Closed.COMPLETED, PULL))
    found = answer(cache, 7)
    assert found.detail.closed == items_graph.ClosedShown(items_graph.Outcome.COMPLETED, T0, ref(PULL))
    assert answer(cache, ISSUE).detail.closed is None and answer(cache, ISSUE).detail.goals is None


# -- S-162-33: no skill or doc names a field or view that went

DOCS = [ROOT / "docs" / f"{n}.md" for n in ("flow", "foundation", "gate-walk", "state-model", "domain-inventory")]
GONE_FIELD = re.compile(
    r"`(?:take|take\.because|take\.when|needs|detail\.walk|detail\.reason|detail\.until|detail\.session"
    r"|detail\.walk_error|detail\.tier)`"
)


def skill_texts() -> list[Path]:
    found = sorted(p for p in (ROOT / "skills").rglob("*") if p.is_file() and "__pycache__" not in p.parts)
    return [p for p in found if p.suffix in (".md", ".py", ".json", ".toml", ".sh", ".txt", ".yml", ".yaml")]


def gone_fields(path: Path) -> list[str]:
    """Each sentence of path that names `--view take`, or names `items show` and a field of its
    answer that went; a sentence naming `claim N --build`'s take is none"""
    found = []
    for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if "--view take" in line:
            found.append(f"{path.relative_to(ROOT)}:{n}: --view take")
        for sentence in re.split(r"(?<=[.;])\s", line):
            if "items show" in sentence and "--build" not in sentence and GONE_FIELD.search(sentence):
                found.append(f"{path.relative_to(ROOT)}:{n}: {sentence[:120]}")
    return found


def test_s162_33_no_skill_or_doc_names_a_field_or_view_that_went() -> None:
    assert [hit for path in [*skill_texts(), *DOCS] for hit in gone_fields(path)] == []
    assert GONE_FIELD.search("`items show N` prints its `take`") and not GONE_FIELD.search("`detail.step`")
    status = " ".join((ROOT / "skills" / "github-ship-watch" / "references" / "item-status.md").read_text().split())
    assert (
        "| Will the gate take it, and if not, why | `status <owner/name>` and `gate <owner/name> --dry-run --walk` |"
        in status
    )
    assert "`shipmill status`" in status and "`items show N --view tree` (the whole graph)" in status
    comments = (ROOT / "skills" / "github-issue-triage" / "references" / "comments.md").read_text(encoding="utf-8")
    assert "`detail.step`" in comments


# -- S-162-35: whose move it is, worked out from the conditions


def node_of(graph: ItemGraph, number: int) -> Node:
    return graph.nodes[ref(number)]


def conditioned(*whos: Holder) -> graph_build.TakeOf:
    """Each node's take holds one entry per who given, in that order, on no item"""

    def take_of(found: ItemRef, holders: graph_build.Holders) -> Take:
        entries = tuple(Because(f"c{i}", None, "r", f"fact {i} of {w.value}", w) for i, w in enumerate(whos))
        return Take(Answer.NO if whos else Answer.YES, Action.BUILD, None, entries)

    return take_of


@pytest.mark.parametrize("whos", list(itertools.permutations([Holder.NOBODY, Holder.AGENT, Holder.MAINTAINER])))
def test_s162_35_the_holder_is_the_first_who_in_s_094_5s_order(whos: tuple[Holder, ...]) -> None:
    facts = {ref(1): issue(1)}
    found = graph_build.graph(
        facts, (), ref(1), conditioned(*whos), as_of=T0, placed={ref(1): ("BLOCKED", Holder.PEOPLE)}
    )
    assert node_of(found, 1).holder is Holder.MAINTAINER  # not the list order of because


@pytest.mark.parametrize("who", list(PRECEDENCE))
def test_s162_35_each_who_ranks_by_s_094_5(who: Holder) -> None:
    facts = {ref(1): issue(1)}
    for other in PRECEDENCE:
        found = graph_build.graph(facts, (), ref(1), conditioned(other, who), as_of=T0, placed={ref(1): ("X", None)})
        assert node_of(found, 1).holder is min(who, other, key=PRECEDENCE.index)


def test_s162_35_no_condition_is_the_state_holder_and_closed_is_null() -> None:
    facts = {ref(1): issue(1, waits_on=(ref(2),)), ref(2): issue(2, open=False, closed_at=iso(T0))}
    edges = graph_build.edges_of(facts, {}, {}, T0)
    placed = {ref(1): ("NEEDS_PR", Holder.AGENT)}
    found = graph_build.graph(facts, edges, ref(1), conditioned(), as_of=T0, placed=placed)
    assert node_of(found, 1).holder is Holder.AGENT and node_of(found, 2).holder is None


def blocking(end: Holder) -> graph_build.TakeOf:
    """A take held by each open blocking edge out of the node, each entry's who its other end's
    holder as `start.who_of` reads it; a node with none waits on a question whose who is end"""

    def take_of(found: ItemRef, holders: graph_build.Holders) -> Take:
        return Take(Answer.NO, Action.BUILD, None, (Because("question", None, "asked", "the answer", end),))

    return take_of


def chained(facts: Mapping[ItemRef, graph_build.Facts], end: Holder) -> graph_build.TakeOf:
    rows = {r: f for r, f in facts.items() if isinstance(f, ItemFacts)}
    edges = graph_build.edges_of(rows, {}, {}, T0)

    def take_of(found: ItemRef, holders: graph_build.Holders) -> Take:
        on = [e.dst for e in edges if e.src == found and e.type.blocking]
        if not on:
            return blocking(end)(found, holders)
        why = tuple(
            Because("blocker", o, f"waits on {o}", f"{o} closing", start.who_of(found, o, Holder.NOBODY, holders))
            for o in on
        )
        return Take(Answer.NO, Action.BUILD, None, why)

    return take_of


def test_s162_35_a_waiter_reads_its_blockers_holder_on_a_chain_of_three() -> None:
    facts: dict[ItemRef, graph_build.Facts] = {
        ref(1): issue(1, waits_on=(ref(2),)),
        ref(2): issue(2, waits_on=(ref(3),)),
        ref(3): issue(3),
    }
    edges = graph_build.edges_of(dict(facts), {}, {}, T0)  # type: ignore[arg-type]
    placed = {r: ("BLOCKED", Holder.NOBODY) for r in facts}
    found = graph_build.graph(facts, edges, ref(1), chained(facts, Holder.MAINTAINER), as_of=T0, placed=placed)
    assert [node_of(found, n).holder for n in (1, 2, 3)] == [Holder.MAINTAINER] * 3
    for waiter, blocker in ((1, 2), (2, 3)):
        (condition,) = node_of(found, waiter).conditions
        assert condition.on == ref(blocker) and condition.who is node_of(found, blocker).holder


def test_s162_35_a_cycle_of_two_reads_its_ends_state_holder_over_the_cycle_edge() -> None:
    facts: dict[ItemRef, graph_build.Facts] = {
        ref(1): issue(1, waits_on=(ref(2),)),
        ref(2): issue(2, waits_on=(ref(1),)),
    }
    edges = graph_build.edges_of(dict(facts), {}, {}, T0)  # type: ignore[arg-type]
    placed = {ref(1): ("BLOCKED", Holder.AGENT), ref(2): ("BLOCKED", Holder.PEOPLE)}
    found = graph_build.graph(facts, edges, ref(1), chained(facts, Holder.MAINTAINER), as_of=T0, placed=placed)
    assert [(e.src.number, e.dst.number) for e in found.edges if e.cycle] == [(2, 1)]
    (two,) = node_of(found, 2).conditions
    assert two.who is Holder.AGENT  # over the cycle edge: #1's state holder
    (one,) = node_of(found, 1).conditions
    assert one.who is node_of(found, 2).holder is Holder.AGENT


@pytest.mark.parametrize("name", sorted(states()))
def test_s162_35_each_issue_state_reads_the_holder_its_state_names(name: str, cache: Cache) -> None:
    """An open issue of each state, no start record: its one condition is its state's, whose who is
    the holder the state names (`walk.waiting_holder` through the reading), and so is its holder"""
    row = states()[name]
    rules = Rules({**S149_3.issues, ISSUE: Triaged(name, None, row.holder)}, S149_3.pulls)
    found = answered(cache, ISSUE, rules)
    node = found.graph.nodes[found.graph.root]
    own = found.graph.detail.own
    assert [c.who for c in node.conditions] == [own] and node.holder is own, name


def test_s162_35_a_pull_request_not_judged_yet_reads_agent(cache: Cache) -> None:
    node = answer(cache, PULL).nodes[ref(PULL)]
    assert node.holder is Holder.AGENT and [c.who for c in node.conditions] == [Holder.AGENT]


def test_s162_35_item_answer_calls_no_chain() -> None:
    tree = ast.parse((SRC / "ops" / "item_answer.py").read_text(encoding="utf-8"))
    called = {
        n.func.attr if isinstance(n.func, ast.Attribute) else getattr(n.func, "id", "")
        for n in ast.walk(tree)
        if isinstance(n, ast.Call)
    }
    names = {a.name for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) for a in n.names}
    assert "chain" not in called and "chain" not in names
