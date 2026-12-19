"""Spec 161 section 8, part 2b-2: `shipmill items show G-n` answers a goal of the direction from
the item cache, its rows kept while the direction's blob SHAs match (S-161-28), printed as
`model.GoalAnswer` through `views.GOAL` (S-161-30)"""

import datetime as dt
import json
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import pytest

from shipmill import cli, item_cache, items_show, marker_text, model, plan_marks, present, views
from shipmill.item_cache import ANSWER_AGE, Cache
from shipmill.model import Holder, ItemFacts, ItemRef, Kind, Triaged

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
AMY = model.Author("amy", model.Association.OWNER)
APP = model.Author("shipmill-demo[bot]", model.Association.NONE, True)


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

    def tree(self, repo: str) -> model.DirectionTree:
        self.trees += 1
        return model.DirectionTree(self.commit, {p: f"sha-{hash(t) & 0xFFFF:x}" for p, t in self.files.items()})

    def text(self, repo: str, commit: str, path: str) -> str | None:
        assert commit == self.commit
        self.texts.append(path)
        return self.files.get(path)


def body(text: str, author: model.Author = APP) -> model.TextFacts:
    """An issue's body as the cache keeps it: shipmill's own text keeps its markers"""
    visible, line = marker_text.render(model.Marker.of(model.AGENT_KIND, REPO))
    text = f"{text}\n\n{visible}\n{line}"  # shipmill's own text (D-62), its agent pair no legacy one
    parsed = marker_text.parse(text, author, T0, REPO)
    marks = tuple(m for m in parsed if isinstance(m, model.Marker))
    return model.TextFacts(model.CommentRef(None), author, T0, None, True, marks)


def plan(
    number: int, goal: str = "G-1", *, labelled: bool = True, opened: bool = True, author: model.Author = AMY
) -> ItemFacts:
    """A goal plan, the maintainer's by default: trusted to write shipmill's own text without an
    App (D-62)"""
    pair = plan_marks.pair(plan_marks.PLAN, REPO, goal=goal, rev=1, work=["W-1"])
    labels = model.Labels.of(["goal-plan"] if labelled else [])
    found = issue(number, labels=labels, body=body(f"{pair}\n\n## Work\n\n- W-1 new: the page", author))
    return (
        found if opened else issue(number, labels=labels, body=found.body, open=False, closed_at="2026-12-10T00:00:00Z")
    )


def project(number: int, parent: int) -> ItemFacts:
    return issue(number, labels=model.Labels.of(["project"]), parent=ref(parent))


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
    asked: items_show.Reviewed | None = None,
    **more: Any,  # the --bot-login, as `bot_login=`
) -> model.GoalAnswer:
    return items_show.goal_answer(
        cache,
        cache,
        direction,
        ItemRef(REPO, goal=goal),
        model.GateRecord(),
        RULES,
        NOW,
        max_age,
        listed=cache.refresh,
        later=ANSWER_AGE,
        tagged=lambda repo, release: tagged,
        reviewed=asked or (lambda repo, goal, horizon: reviewed),
        **more,
    )


@pytest.fixture
def direction() -> Direction:
    return Direction({"docs/product.md": DIRECTION})


# -- S-161-28: the goal rows kept while the direction's blob SHAs match


def test_s161_28_unchanged_shas_make_one_tree_read_and_read_no_direction_file(
    cache: Cache, direction: Direction
) -> None:
    first = show(cache, direction)
    assert first.state == "GOAL_WRITTEN" and direction.trees == 1 and direction.texts == ["docs/product.md"]
    again = show(cache, direction)
    assert direction.trees == 2 and direction.texts == ["docs/product.md"]  # one tree read, no file read
    assert again.facts == first.facts and again.cache.read_at == NOW


def test_s161_28_a_push_reads_the_direction_again_and_drops_a_goal_it_no_longer_has(
    cache: Cache, direction: Direction
) -> None:
    show(cache, direction, "G-4")
    direction.push("docs/product.md", DIRECTION.replace("- G-4: Plans page ships", "- G-6: Plans page ships"))
    with pytest.raises(items_show.NoGoal, match="no goal of kind goal"):
        show(cache, direction, "G-4")
    assert direction.texts.count("docs/product.md") == 2
    kept = cache.direction(REPO)
    assert kept is not None and ItemRef(REPO, goal="G-4") not in {g.ref for g in kept.goals}
    assert show(cache, direction, "G-6").title.startswith("Plans page ships")  # answered from the new text


def test_s161_28_as_it_is_the_kept_goal_rows_answer_with_no_tree_read(cache: Cache, direction: Direction) -> None:
    """Amended in #3116 (D-211): by default the kept goal rows answer as they are, so no tree
    read; a goal they don't hold reads the tree to tell a measure from no goal"""
    first = show(cache, direction)
    again = show(cache, direction, max_age=model.AS_IS)
    assert direction.trees == 1 and direction.texts == ["docs/product.md"] and again.facts == first.facts
    with pytest.raises(items_show.NoGoal, match="is a measure"):
        show(cache, direction, "G-3", max_age=model.AS_IS)
    assert direction.trees == 2


def test_s161_28_as_it_is_a_goal_added_since_the_rows_were_kept_is_read(cache: Cache, direction: Direction) -> None:
    """The review of #3118: kept rows that don't hold G-n are no row of it, so the direction is
    read and kept, never an answer of no goal"""
    show(cache, direction)
    direction.push("docs/product.md", DIRECTION.replace("- G-4: Plans page ships", "- G-6: Plans page ships"))
    assert show(cache, direction, "G-6", max_age=model.AS_IS).title.startswith("Plans page ships")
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
    assert "is a measure, no item: `" in (err := capsys.readouterr().err) and " goals report` reads it" in err
    assert run(checkout, forge, direction, "G-3") == 2  # from the kept rows: the direction tells it again
    assert run(checkout, forge, direction, "G-9") == 2
    assert "no goal of kind goal" in capsys.readouterr().err


def test_s161_28_a_repo_without_a_direction_has_no_goal(cache: Cache) -> None:
    with pytest.raises(items_show.NoGoal, match="has no docs/product.md"):
        show(cache, Direction({}))


# -- S-161-30: items show G-n prints model.GoalAnswer through views.GOAL


def test_s161_30_plans_and_projects_are_lines_from_their_own_readings(
    cache: Cache, forge: Forge, direction: Direction
) -> None:
    forge.put(plan(40))  # an open plan, the maintainer's
    forge.put(plan(41))  # the newest open plan, an agent's
    forge.put(plan(50, opened=False))  # a closed plan
    forge.put(project(60, 50))  # an open project under the closed plan
    forge.put(plan(42, goal="G-4"))  # another goal's plan
    found = show(cache, direction)
    assert [(p.ref, p.state, p.holder) for p in found.plans] == [
        (ref(40), "NEEDS_DECISION", Holder.MAINTAINER),
        (ref(41), "IN_PROGRESS", Holder.AGENT),
    ]
    assert [(p.ref, p.state, p.holder) for p in found.projects] == [(ref(60), "IN_PROGRESS", Holder.AGENT)]
    assert (found.state, found.holder, found.needs) == ("GOAL_PLANNED", Holder.AGENT, "project #60 open")


def test_s161_30_an_unlabelled_pair_and_an_accept_relay_link_nothing(
    cache: Cache, forge: Forge, direction: Direction
) -> None:
    forge.put(plan(40, labelled=False))  # opens `plan goal=G-1` with no goal-plan label
    relay = model.Marker.of(
        model.READ_KIND, REPO, of="body", edited="2026-12-14T00:00:00Z", v=1, answer="accept", goal="G-1"
    )
    visible, line = marker_text.render(relay)
    forge.put(issue(43, labels=model.Labels.of(["goal-plan"]), body=body(f"{visible}\n{line}")))
    found = show(cache, direction)
    assert found.plans == () and found.projects == ()
    assert (found.state, found.holder, found.needs) == ("GOAL_WRITTEN", None, "no open plan")


def test_s161_30_the_state_holder_and_needs_are_goal_states(cache: Cache, forge: Forge, direction: Direction) -> None:
    forge.put(plan(40))
    assert (show(cache, direction).state, show(cache, direction).needs) == (
        "GOAL_WRITTEN",
        "plan #40 reads NEEDS_DECISION",
    )
    met = show(cache, direction, "G-2")
    assert (met.state, met.holder, met.open) == ("GOAL_MET", None, False)
    past = show(cache, direction, "G-4")  # By: 2026-12-01, before NOW
    assert (past.state, past.holder, past.needs) == ("GOAL_OVERDUE", Holder.AGENT, "past 2026-12-01; no open plan")
    assert show(cache, direction, "G-4", reviewed=True).state == "GOAL_WRITTEN"
    assert show(cache, direction, "G-5").state == "GOAL_WRITTEN"  # v2.0.0 not tagged
    assert show(cache, direction, "G-5", tagged=True).needs == "release v2.0.0 tagged; no open plan"


def test_s161_30_items_show_g_n_prints_the_goal_answer_as_json_and_text(
    checkout: Path, forge: Forge, direction: Direction, capsys: pytest.CaptureFixture[str]
) -> None:
    forge.put(plan(40))
    assert run(checkout, forge, direction, "G-1", "--json") == 0
    record = json.loads(capsys.readouterr().out)
    assert tuple(record) == tuple(views.fields_of(model.GoalAnswer))
    assert record["ref"] == f"{REPO} G-1" and record["state"] == "GOAL_WRITTEN" and record["holder"] == "maintainer"
    assert record["plans"] == [
        {
            "ref": f"{REPO}#40",
            "kind": "issue",
            "title": "issue 40",
            "state": "NEEDS_DECISION",
            "holder": "maintainer",
            "clears": None,
        }
    ]
    assert run(checkout, forge, direction, "G-1", "--text") == 0
    text = capsys.readouterr().out
    assert text.startswith(f"ref: {REPO} G-1\ntitle: Releases go out on their own")
    assert f"plans:\n  {REPO}#40 NEEDS_DECISION maintainer none issue 40\n" in text
    assert "projects: none\n" in text


def test_s161_30_views_goal_names_goal_answer_fields() -> None:
    assert views.GOAL.text == ("ref", "title", "state", "holder", "needs", "by", "plans", "projects", "cache")
    assert set(views.GOAL.text) <= set(views.fields_of(model.GoalAnswer))
    assert present.lines_of((model.ItemLine(ref(1), Kind.ISSUE, None, None, None, None),)) is views.LINE


def run(checkout: Path, forge: Forge, direction: Direction, *words: str) -> int:
    return cli.main(
        ["items", "show", *words, "--repo", str(checkout)],
        item_reads=lambda top, bot_login: forge,
        item_rules=lambda top, repo, cache, fresh: RULES,
        goal_reads=lambda top: cli._GoalRead(direction),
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

    reads = item_cache.GitHubDirection(graphql)
    tree = reads.tree(REPO)
    assert tree == model.DirectionTree(
        "c9", {"docs/product.md": "b1", "docs/product/goals.md": "b2", "docs/product/more/users.md": "b3"}
    )
    assert len(asked) == 1
    assert reads.text(REPO, "c9", "docs/product.md") == "# Example\n"
    assert asked[1][1] == {"owner": "acme", "name": "widget", "at": "c9:docs/product.md"}


# -- #3074: the review findings on items show G-n

EVE = model.Author("eve", model.Association.NONE)  # an outsider, who may not write shipmill's own text


def test_s161_30_without_an_app_a_plan_pair_counts_only_from_an_author_trusted_to_write_it(
    cache: Cache, forge: Forge, direction: Direction
) -> None:
    """F-1, D-62: as intake reads a plan pair since #3067 (`intake.own_body`), the agent line an
    outsider pasted into an issue the maintainer labelled goal-plan makes no plan of it"""
    forge.put(plan(40, author=EVE))
    forge.put(plan(41))  # the maintainer's, trusted where no App is set
    assert [p.ref for p in show(cache, direction).plans] == [ref(41)]


def test_s161_30_where_the_app_is_set_its_own_plan_counts_and_another_authors_doesnt(
    cache: Cache, forge: Forge, direction: Direction
) -> None:
    forge.put(plan(40, author=APP))
    forge.put(plan(41, author=EVE))
    assert [p.ref for p in show(cache, direction, bot_login=APP.login).plans] == [ref(40)]


def test_the_goal_review_is_asked_only_of_a_passed_date_or_a_tagged_release(cache: Cache, direction: Direction) -> None:
    """F-2: a goal whose horizon hasn't come reads no overdue, so its goal review can't change the
    answer and is never read"""
    asked: list[str] = []

    def reviewed(repo: str, goal: str, horizon: str) -> bool:
        asked.append(goal)
        return False

    assert show(cache, direction, "G-5", asked=reviewed).state == "GOAL_WRITTEN"  # v2.0.0 not tagged
    assert show(cache, direction, "G-1", asked=reviewed).state == "GOAL_WRITTEN"  # 2027-06-30 to come
    assert asked == []
    assert show(cache, direction, "G-5", tagged=True, asked=reviewed).state == "GOAL_OVERDUE"
    assert show(cache, direction, "G-4", asked=reviewed).state == "GOAL_OVERDUE"  # 2026-12-01 passed
    assert asked == ["G-5", "G-4"]


def test_s161_28_a_direction_gone_entirely_clears_its_kept_rows(cache: Cache, direction: Direction) -> None:
    """F-3: no docs/product.md and no docs/product/ left: G-n is no goal, and no goal row stays"""
    assert show(cache, direction).state == "GOAL_WRITTEN"
    with pytest.raises(items_show.NoGoal, match="has no docs/product.md"):
        show(cache, Direction({}))
    assert cache.direction(REPO) is None
    with pytest.raises(items_show.NoGoal, match="has no docs/product.md"):
        show(cache, Direction({}))  # again, with nothing kept


def test_s161_28_the_kept_direction_is_read_in_one_snapshot(
    tmp_path: Path, forge: Forge, clock: Clock, cache: Cache
) -> None:
    """F-4: a keep_direction by another process between the read of the direction rows and the
    goal rows leaves the answer as one keep wrote it, never the old SHAs with the new goals"""
    old = (model.GoalFacts(G1, "old"),)
    new = (model.GoalFacts(ItemRef(REPO, goal="G-2"), "new"),)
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
