"""Spec 161 section 8, part 2b-2: `shipmill items show G-n` answers a goal of the direction from
the item cache, its rows kept while the direction's blob SHAs match (S-161-28). Spec 162 (D-213):
it answers the goal's `model.ItemGraph`, its plans and projects its members (S-161-30's tests
moved onto S-162-15, S-162-17 and S-162-19)"""

import datetime as dt
import json
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

import pytest

from shipmill.commands.item_read import GoalReads
from shipmill.domain import author as domain_author
from shipmill.domain.items import goal as items_goal
from shipmill.domain.items import item, label, source, state, walk
from shipmill.domain.items.graph import EdgeType, ItemGraph, Node
from shipmill.domain.items.holder import Holder
from shipmill.domain.items.item import ItemFacts
from shipmill.domain.items.state import Triaged
from shipmill.domain.marks import codec, plan_marks
from shipmill.domain.reference import ItemRef
from shipmill.forge.reads import GitHubDirection
from shipmill.ops import item_answer
from shipmill.store.answers import ANSWER_AGE
from shipmill.store.cache import Cache

from . import item_commands, pairs
from .test_s158_item_cache import LOCAL, REPO, T0, Clock, Forge, issue, ref
from .test_s158_items_show import DAY, NOW, Rules
from .test_s158_items_show import cache as cache  # noqa: F401  (a fixture)
from .test_s158_items_show import checkout as checkout  # noqa: F401  (a fixture)
from .test_s158_items_show import clock as clock  # noqa: F401  (a fixture)
from .test_s158_items_show import forge as forge  # noqa: F401  (a fixture)

DIRECTION = """# Example

## Mission

Ship it.

## Users

- U-1: A maintainer

## Goals

- G-1: Releases go out on their own. Check: a release a week. By: 2027-06-30
- G-2: Agents triage. Check: no issue untriaged. By: 2026-09-30. Met: 2026-10-01
- G-3: Held: the gate is green. Threshold: 95% of ticks. Source: the gate's log
- G-4: Plans page ships. Check: the page is live. By: 2026-12-01
- G-5: Version two ships. Check: it is tagged. By: v2.0.0

## Non-goals

- N-1: A hosted service

## Quality bar

- Q-1: Every change has a test
"""
G1 = ItemRef(REPO, goal="G-1")
AMY = domain_author.Author("amy", domain_author.Association.OWNER)
APP = domain_author.Author("shipmill-demo[bot]", domain_author.Association.NONE, True)


class Direction:
    """A fake of the direction's reads: the default branch's files by path, each with a blob SHA,
    counting the tree reads and each file read"""

    def __init__(self, files: dict[str, str]) -> None:
        self.files = dict(files)
        self.commit = "c1"
        self.trees = 0
        self.texts: list[str] = []

    def push(self, path: str, text: str) -> None:
        self.files[path] = text
        self.commit = f"c{int(self.commit[1:]) + 1}"

    def tree(self, repo: str) -> items_goal.DirectionTree:
        self.trees += 1
        return items_goal.DirectionTree(self.commit, {p: f"sha-{hash(t) & 0xFFFF:x}" for p, t in self.files.items()})

    def text(self, repo: str, commit: str, path: str) -> str | None:
        assert commit == self.commit
        self.texts.append(path)
        return self.files.get(path)


def body(text: str, author: domain_author.Author = APP) -> item.TextFacts:
    """An issue's body as the cache keeps it: shipmill's own text keeps its markers"""
    visible, line = codec.render(codec.Marker.of(codec.AGENT_KIND, REPO))
    text = f"{text}\n\n{visible}\n{line}"  # shipmill's own text (D-62), its agent pair no legacy one
    parsed = codec.parse(text, author, T0, REPO)
    marks = tuple(m for m in parsed if isinstance(m, codec.Marker))
    return item.TextFacts(codec.CommentRef(None), author, T0, None, True, marks)


def plan(
    number: int, goal: str = "G-1", *, labelled: bool = True, opened: bool = True, author: domain_author.Author = AMY
) -> ItemFacts:
    """A goal plan, the maintainer's by default: trusted to write shipmill's own text without an
    App (D-62)"""
    pair = pairs.pair(plan_marks.PLAN, REPO, goal=goal, rev=1, work=["W-1"])
    labels = label.Labels.of(["goal-plan"] if labelled else [])
    found = issue(number, labels=labels, body=body(f"{pair}\n\n## Work\n\n- W-1 new: the page", author))
    return (
        found if opened else issue(number, labels=labels, body=found.body, open=False, closed_at="2026-12-10T00:00:00Z")
    )


def project(number: int, parent: int) -> ItemFacts:
    return issue(number, labels=label.Labels.of(["project"]), parent=ref(parent))


RULES = Rules(
    {
        40: Triaged("NEEDS_DECISION", None, Holder.MAINTAINER),
        41: Triaged("IN_PROGRESS", None, Holder.AGENT),
        60: Triaged("IN_PROGRESS", None, Holder.AGENT),
    }
)


def show(
    cache: Cache,
    direction: Direction,
    goal: str = "G-1",
    *,
    max_age: dt.timedelta = DAY,
    tagged: bool = False,
    reviewed: bool = False,
    asked: item_answer.Reviewed | None = None,
    **more: Any,  # the --bot-login, as `bot_login=`
) -> ItemGraph:
    return item_answer.goal_graph(
        cache,
        cache,
        direction,
        ItemRef(REPO, goal=goal),
        walk.GateRecord(),
        RULES,
        NOW,
        max_age,
        listed=cache.refresh,
        later=ANSWER_AGE,
        open_age=max_age,
        tagged=lambda repo, release: tagged,
        reviewed=asked or (lambda repo, goal, horizon: reviewed),
        **more,
    )


def top(found: ItemGraph) -> Node:
    """The goal's own node"""
    return found.nodes[found.root]


def said(found: ItemGraph) -> tuple[str | None, Holder | None, str]:
    """The goal's state, holder and needs, its take's one `goal` entry shown as its one condition
    (spec 162 section 9), its holder that condition's `who`"""
    node = top(found)
    (condition,) = node.conditions
    assert condition.on is None and condition.who is node.holder and node.ready is False
    return node.state, node.holder, condition.missing


def plans(found: ItemGraph) -> list[ItemRef]:
    """A goal's plans: its open direct members over `part_of` (spec 162 section 1's table)"""
    return [
        e.src
        for e in found.edges
        if e.type is EdgeType.PART_OF and e.dst == found.root and found.nodes[e.src].open is True
    ]


def projects(found: ItemGraph) -> list[ItemRef]:
    """A goal's projects: its plans' open members over `part_of` labelled project, a closed plan's
    included"""
    every = {e.src for e in found.edges if e.type is EdgeType.PART_OF and e.dst == found.root}
    return [
        e.src
        for e in found.edges
        if e.type is EdgeType.PART_OF
        and e.dst in every
        and found.nodes[e.src].open is True
        and "project" in found.nodes[e.src].labels
    ]


@pytest.fixture
def direction() -> Direction:
    return Direction({"docs/product.md": DIRECTION})


# -- S-161-28: the goal rows kept while the direction's blob SHAs match


def test_s161_28_unchanged_shas_make_one_tree_read_and_read_no_direction_file(
    cache: Cache, direction: Direction
) -> None:
    first = show(cache, direction)
    assert top(first).state == "GOAL_WRITTEN" and direction.trees == 1 and direction.texts == ["docs/product.md"]
    again = show(cache, direction)
    assert direction.trees == 2 and direction.texts == ["docs/product.md"]  # one tree read, no file read
    assert again.detail.facts == first.detail.facts


def test_s161_28_a_push_reads_the_direction_again_and_drops_a_goal_it_no_longer_has(
    cache: Cache, direction: Direction
) -> None:
    show(cache, direction, "G-4")
    direction.push("docs/product.md", DIRECTION.replace("- G-4: Plans page ships", "- G-6: Plans page ships"))
    with pytest.raises(item_answer.NoGoal, match="no goal of kind goal"):
        show(cache, direction, "G-4")
    assert direction.texts.count("docs/product.md") == 2
    kept = cache.direction(REPO)
    assert kept is not None and ItemRef(REPO, goal="G-4") not in {g.ref for g in kept.goals}
    assert str(top(show(cache, direction, "G-6")).title).startswith("Plans page ships")  # from the new text


def test_s161_28_as_it_is_the_kept_goal_rows_answer_with_no_tree_read(cache: Cache, direction: Direction) -> None:
    """Amended in #3116 (D-211): by default the kept goal rows answer as they are, so no tree
    read; a goal they don't hold reads the tree to tell a measure from no goal"""
    first = show(cache, direction)
    again = show(cache, direction, max_age=source.AS_IS)
    assert direction.trees == 1 and direction.texts == ["docs/product.md"] and again.detail == first.detail
    with pytest.raises(item_answer.NoGoal, match="is a measure"):
        show(cache, direction, "G-3", max_age=source.AS_IS)
    assert direction.trees == 2


def test_s161_28_as_it_is_a_goal_added_since_the_rows_were_kept_is_read(cache: Cache, direction: Direction) -> None:
    """The review of #3118: kept rows that don't hold G-n are no row of it, so the direction is
    read and kept, never an answer of no goal"""
    show(cache, direction)
    direction.push("docs/product.md", DIRECTION.replace("- G-4: Plans page ships", "- G-6: Plans page ships"))
    assert str(top(show(cache, direction, "G-6", max_age=source.AS_IS)).title).startswith("Plans page ships")
    kept = cache.direction(REPO)
    assert kept is not None and ItemRef(REPO, goal="G-6") in {g.ref for g in kept.goals}


def test_s161_28_a_goal_row_older_than_max_age_reads_the_direction_again(cache: Cache, direction: Direction) -> None:
    show(cache, direction)
    show(cache, direction, max_age=dt.timedelta(0))  # --fresh
    assert direction.texts == ["docs/product.md", "docs/product.md"]


def test_s161_28_a_measure_exits_2_naming_goals_report(
    checkout: Path, forge: Forge, direction: Direction, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(checkout, forge, direction, "G-3") == 2
    assert "is a measure, no item: `" in (said := capsys.readouterr().out) and " goals report` reads it" in said
    assert run(checkout, forge, direction, "G-3") == 2  # from the kept rows: the direction tells it again
    assert run(checkout, forge, direction, "G-9") == 2
    assert "no goal of kind goal" in capsys.readouterr().out


def test_s161_28_a_repo_without_a_direction_has_no_goal(cache: Cache) -> None:
    with pytest.raises(item_answer.NoGoal, match="has no docs/product.md"):
        show(cache, Direction({}))


# -- S-161-30, amended by spec 162 (D-213): a goal's plans and projects are its graph's members


def test_s162_19_plans_and_projects_are_the_goals_members_with_their_own_readings(
    cache: Cache, forge: Forge, direction: Direction
) -> None:
    """S-161-30's fixture: the goal's plans are its open direct members over `part_of`, its
    projects its plans' open members labelled project, a closed plan's included"""
    forge.put(plan(40))  # an open plan, the maintainer's
    forge.put(plan(41))  # the newest open plan, an agent's
    forge.put(plan(50, opened=False))  # a closed plan
    forge.put(project(60, 50))  # an open project under the closed plan
    forge.put(plan(42, goal="G-4"))  # another goal's plan
    found = show(cache, direction)
    assert [(r, found.nodes[r].state, found.nodes[r].holder) for r in plans(found)] == [
        (ref(40), "NEEDS_DECISION", Holder.MAINTAINER),
        (ref(41), "IN_PROGRESS", Holder.AGENT),
    ]
    assert [(r, found.nodes[r].state, found.nodes[r].holder) for r in projects(found)] == [
        (ref(60), "IN_PROGRESS", Holder.AGENT)
    ]
    assert ref(42) not in found.nodes and found.nodes[ref(50)].open is False
    assert said(found) == ("GOAL_PLANNED", Holder.AGENT, "project #60 open")


def test_s162_15_an_unlabelled_pair_and_an_accept_relay_link_nothing(
    cache: Cache, forge: Forge, direction: Direction
) -> None:
    forge.put(plan(40, labelled=False))  # opens `plan goal=G-1` with no goal-plan label
    relay = codec.Marker.of(
        codec.READ_KIND, REPO, of="body", edited="2026-12-14T00:00:00Z", v=1, answer="accept", goal="G-1"
    )
    visible, line = codec.render(relay)
    forge.put(issue(43, labels=label.Labels.of(["goal-plan"]), body=body(f"{visible}\n{line}")))
    found = show(cache, direction)
    assert plans(found) == [] and projects(found) == []
    # S-162-35 (#4046): the holder is its condition's `who`, nobody's with no open plan
    assert said(found) == ("GOAL_WRITTEN", Holder.NOBODY, "no open plan")


def test_s162_15_the_goals_take_carries_goal_states_state_holder_and_needs(
    cache: Cache, forge: Forge, direction: Direction
) -> None:
    """S-161-29's fixtures give the same state and holder through the graph's nodes; the take is
    no, none and one `goal` entry"""
    forge.put(plan(40))
    found = show(cache, direction)
    assert said(found) == ("GOAL_WRITTEN", Holder.MAINTAINER, "plan #40 reads NEEDS_DECISION")
    met = show(cache, direction, "G-2")
    assert (top(met).state, top(met).holder, top(met).open) == ("GOAL_MET", None, False)
    assert said(show(cache, direction, "G-4")) == ("GOAL_OVERDUE", Holder.AGENT, "past 2026-12-01; no open plan")
    assert top(show(cache, direction, "G-4", reviewed=True)).state == "GOAL_WRITTEN"
    assert top(show(cache, direction, "G-5")).state == "GOAL_WRITTEN"  # v2.0.0 not tagged
    assert said(show(cache, direction, "G-5", tagged=True))[2] == "release v2.0.0 tagged; no open plan"


def test_s162_10_a_goals_member_is_held_by_the_wip_clause_as_items_show_n_holds_it(
    cache: Cache, forge: Forge, direction: Direction
) -> None:
    """A take reads `start.holds` with the repo's [agents] limits whatever the root: a goal's
    member at the wip limit is held by the wip clause, as `items show N` of it says"""
    forge.put(plan(40))
    forge.put(issue(60, labels=label.Labels.of(["project"]), parent=ref(40), children=(ref(70),)))  # in progress
    forge.put(issue(70, parent=ref(60)))  # a build candidate under the project
    record = {"unheld": "NEEDS_PR", "holds": []}

    def start_of(derivation: state.Derivation) -> Callable[[ItemFacts], Mapping[str, object] | None]:
        return lambda facts: record if facts.number == 70 else None

    found = show(cache, direction, start_of=start_of, limits=item_answer.Limits(wip=1))
    # section 9: the wip clause is the gate's queue's, so the member reads ready with no condition, as
    # `items show 70` reads it (S-162-29)
    member = found.nodes[ref(70)]
    assert (member.ready, member.conditions, member.truncated) == (True, (), False)


def test_s162_17_items_show_g_n_prints_the_goals_graph_as_json_and_text(
    checkout: Path, forge: Forge, direction: Direction, capsys: pytest.CaptureFixture[str]
) -> None:
    forge.put(plan(40))
    assert run(checkout, forge, direction, "G-1", "--json") == 0
    record = json.loads(capsys.readouterr().out)
    assert list(record) == ["ok", "command", "root", "as_of", "nodes", "edges", "detail"]
    assert record["root"] == f"{REPO} G-1" and record["detail"]["by"] == "2027-06-30"
    goal = record["nodes"][f"{REPO} G-1"]
    assert (goal["state"], goal["holder"], goal["conditions"], goal["url"]) == (
        "GOAL_WRITTEN",
        "maintainer",
        [{"missing": "plan #40 reads NEEDS_DECISION", "on": None, "who": "maintainer"}],
        None,
    )
    assert {"src": f"{REPO}#40", "dst": f"{REPO} G-1", "type": "part_of", "cycle": False} in record["edges"]
    assert not {"plans", "projects"} & set(json.dumps(record).split('"'))
    assert run(checkout, forge, direction, "G-1", "--text") == 0
    text = capsys.readouterr().out
    assert text.startswith(f"{REPO} G-1 goal GOAL_WRITTEN maintainer ready=no Releases go out on their own")
    assert "members:\n  part_of #40 NEEDS_DECISION maintainer ready=" in text
    assert text.endswith("by: 2027-06-30\n") and "cache" not in text


def test_3174_a_goals_fresh_on_a_warm_cache_reads_each_open_row_again(
    checkout: Path, forge: Forge, direction: Direction, capsys: pytest.CaptureFixture[str]
) -> None:
    """#3174, amended in #3197 (D-217, S-161-40): `items show G-n --fresh` reads the open set as
    `items show N --fresh` does, with max_age 0, so an open row whose listing didn't move is read
    again"""
    forge.put(plan(40))
    forge.put(plan(41))
    forge.put(project(60, 40))
    assert run(checkout, forge, direction, "G-1") == 0
    lists = list(forge.list_reads)
    del forge.item_reads[:]
    assert run(checkout, forge, direction, "G-1", "--fresh") == 0
    assert forge.list_reads == [*lists, REPO]  # the list is read live
    assert {ref(40), ref(41), ref(60)} <= set(forge.item_reads)
    capsys.readouterr()


def run(checkout: Path, forge: Forge, direction: Direction, *words: str) -> int:
    return item_commands.main(
        ["items", "show", *words, "--repo", str(checkout)],
        item_reads=lambda top, bot_login: forge,
        item_rules=lambda settings, top, repo, cache, fresh: RULES,
        goal_reads=lambda top: GoalReads(direction),
        now=NOW,
    )


def test_s161_28_the_github_reads_take_the_tree_in_one_query_and_a_file_at_its_commit() -> None:
    asked: list[tuple[str, dict[str, str]]] = []
    entries = [
        {"path": "docs/product/goals.md", "type": "blob", "oid": "b2", "object": {}},
        {"path": "docs/product/img.png", "type": "blob", "oid": "b9", "object": {}},
        {"path": "docs/product/more", "type": "tree", "oid": "t1", "object": {"entries": [
            {"path": "docs/product/more/users.md", "type": "blob", "oid": "b3"},
        ]}},
    ]  # fmt: skip

    def graphql(query: str, variables: Mapping[str, str]) -> dict[str, Any]:
        asked.append((query, dict(variables)))
        if "$at" in query:
            return {"data": {"repository": {"object": {"text": "# Example\n", "isBinary": False}}}}
        repository = {"commit": {"oid": "c9"}, "direction": {"oid": "b1"}, "sections": {"entries": entries}}
        return {"data": {"repository": repository}}

    reads = GitHubDirection(graphql)
    tree = reads.tree(REPO)
    assert tree == items_goal.DirectionTree(
        "c9", {"docs/product.md": "b1", "docs/product/goals.md": "b2", "docs/product/more/users.md": "b3"}
    )
    assert len(asked) == 1
    assert reads.text(REPO, "c9", "docs/product.md") == "# Example\n"
    assert asked[1][1] == {"owner": "acme", "name": "widget", "at": "c9:docs/product.md"}


# -- #3074: the review findings on items show G-n

EVE = domain_author.Author("eve", domain_author.Association.NONE)  # an outsider, who may not write shipmill's own text


def test_s161_30_without_an_app_a_plan_pair_counts_only_from_an_author_trusted_to_write_it(
    cache: Cache, forge: Forge, direction: Direction
) -> None:
    """F-1, D-62: as intake reads a plan pair since #3067 (`plan_answers.own_body`), the agent line an
    outsider pasted into an issue the maintainer labelled goal-plan makes no plan of it"""
    forge.put(plan(40, author=EVE))
    forge.put(plan(41))  # the maintainer's, trusted where no App is set
    assert plans(show(cache, direction)) == [ref(41)]


def test_s161_30_where_the_app_is_set_its_own_plan_counts_and_another_authors_doesnt(
    cache: Cache, forge: Forge, direction: Direction
) -> None:
    forge.put(plan(40, author=APP))
    forge.put(plan(41, author=EVE))
    assert plans(show(cache, direction, bot_login=APP.login)) == [ref(40)]


def test_the_goal_review_is_asked_only_of_a_passed_date_or_a_tagged_release(cache: Cache, direction: Direction) -> None:
    """F-2: a goal whose horizon hasn't come reads no overdue, so its goal review can't change the
    answer and is never read"""
    asked: list[str] = []

    def reviewed(repo: str, goal: str, horizon: str) -> bool:
        asked.append(goal)
        return False

    assert top(show(cache, direction, "G-5", asked=reviewed)).state == "GOAL_WRITTEN"  # v2.0.0 not tagged
    assert top(show(cache, direction, "G-1", asked=reviewed)).state == "GOAL_WRITTEN"  # 2027-06-30 to come
    assert asked == []
    assert top(show(cache, direction, "G-5", tagged=True, asked=reviewed)).state == "GOAL_OVERDUE"
    assert top(show(cache, direction, "G-4", asked=reviewed)).state == "GOAL_OVERDUE"  # 2026-12-01 passed
    assert asked == ["G-5", "G-4"]


def test_s161_28_a_direction_gone_entirely_clears_its_kept_rows(cache: Cache, direction: Direction) -> None:
    """F-3: no docs/product.md and no docs/product/ left: G-n is no goal, and no goal row stays"""
    assert top(show(cache, direction)).state == "GOAL_WRITTEN"
    with pytest.raises(item_answer.NoGoal, match="has no docs/product.md"):
        show(cache, Direction({}))
    assert cache.direction(REPO) is None
    with pytest.raises(item_answer.NoGoal, match="has no docs/product.md"):
        show(cache, Direction({}))  # again, with nothing kept


def test_s161_28_the_kept_direction_is_read_in_one_snapshot(
    tmp_path: Path, forge: Forge, clock: Clock, cache: Cache
) -> None:
    """F-4: a keep_direction by another process between the read of the direction rows and the
    goal rows leaves the answer as one keep wrote it, never the old SHAs with the new goals"""
    old = (items_goal.GoalFacts(G1, "old"),)
    new = (items_goal.GoalFacts(ItemRef(REPO, goal="G-2"), "new"),)
    cache.keep_direction(REPO, {"docs/product.md": "sha-old"}, old, NOW)
    writer = Cache(tmp_path / "shipmill", forge, clock, listed_mounts=LOCAL)
    wrote: list[str] = []

    def between(statement: str) -> None:
        if statement.startswith("SELECT facts FROM goals") and not wrote:
            writer.keep_direction(REPO, {"docs/product.md": "sha-new"}, new, NOW)
            wrote.append(statement)

    db = cache._opened.db  # the reader's own connection, whose statements the callback sees
    assert db is not None
    db.set_trace_callback(between)
    try:
        kept = cache.direction(REPO)
    finally:
        db.set_trace_callback(None)
        writer.close()
    assert wrote  # the other keep went in between the two reads
    assert kept is not None and (dict(kept.shas), kept.goals) == ({"docs/product.md": "sha-old"}, old)
    again = cache.direction(REPO)
    assert again is not None and (dict(again.shas), again.goals) == ({"docs/product.md": "sha-new"}, new)
