"""Spec 123: a tick reads the open items from one list query of labels, updatedAt and blocked-by
relations, and skips tiers 4 and 6 when none is due; no state label is reconciled (spec 131)"""

import datetime as dt
import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pytest

from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.change_check import Changes
from shipmill.domain.gate.gate_records import End, Hand, Handed, WaitedItem
from shipmill.domain.gate.gate_session import GateSession
from shipmill.domain.gate.walk_records import ListedMark, Swept
from shipmill.domain.gate.walked import Live, Pick, due_items
from shipmill.domain.items.kind import Kind
from shipmill.domain.items.label import Labels
from shipmill.domain.items.listing import Blocker, Listed, Listing
from shipmill.domain.reference import ItemRef
from shipmill.forge import item_list
from shipmill.reconcile.walking import hands_after
from shipmill.store.walk_records import LISTED, load_listed

from .test_gate_walk import INCIDENT, NEEDS_PR, NOW, PLANS, Source
from .test_gate_walk import checkout as checkout
from .tick_parts import walk

T0 = NOW - dt.timedelta(hours=2)  # listed.json's at in the walk tests
BEFORE = T0 - dt.timedelta(hours=1)
AFTER = T0 + dt.timedelta(minutes=30)
RETRY = dt.timedelta(hours=24)
REPO = "romamo/demo"


def item(
    number: int,
    *labels: str,
    updated: dt.datetime = BEFORE,
    pull: bool = False,
    blockers: tuple[Blocker, ...] = (),
) -> Listed:
    return Listed(number, Kind.PULL if pull else Kind.ISSUE, f"item {number}", updated, Labels.of(labels), blockers)


def listing(*items: Listed) -> Listing:
    return Listing({i.number: i for i in items})


@dataclass
class Listed4(Source):
    """A state read that can list the open items, as WatchState does (spec 123)"""

    listed: Listing = field(default_factory=lambda: Listing({}))

    def listing(self) -> Listing:
        self.reads.append("list")
        return self.listed


# -- the list read


def node(
    number: int, updated: str = "2026-10-27T10:00:00Z", labels: tuple[str, ...] = (), **extra: Any
) -> dict[str, Any]:
    found: dict[str, Any] = {
        "number": number,
        "title": f"item {number}",
        "updatedAt": updated,
        "labels": {"nodes": [{"name": n} for n in labels]},
        "headRefOid": "a" * 40,  # S-158-27: read for a pull request, ignored for an issue
        "headRefName": f"branch-{number}",  # S-161-4: likewise
        "isCrossRepository": False,
        "createdAt": "2026-10-27T09:00:00Z",  # #3992: likewise
        "mergeable": "MERGEABLE",
        "author": {"__typename": "User", "login": "amy"},  # #4016
        "authorAssociation": "MEMBER",
        "commits": {"nodes": []},
    }
    return found | extra


def blocked(*nodes: dict[str, Any]) -> dict[str, Any]:
    return {"blockedBy": {"pageInfo": {"hasNextPage": False, "endCursor": None}, "nodes": list(nodes)}}


def blocker_node(number: int, state: str = "OPEN", closed: str | None = None, repo: str = REPO) -> dict[str, Any]:
    return {"number": number, "state": state, "closedAt": closed, "repository": {"nameWithOwner": repo}}


def page(
    issues: list[dict[str, Any]] | None, pulls: list[dict[str, Any]] | None, more: frozenset[str] = frozenset()
) -> dict[str, Any]:
    repo: dict[str, Any] = {}
    for name, nodes in (("issues", issues), ("pulls", pulls)):
        if nodes is not None:
            info = {"hasNextPage": name in more, "endCursor": f"c-{name}" if name in more else None}
            repo[name] = {"pageInfo": info, "nodes": nodes}
    return {"data": {"repository": repo}}


@dataclass
class Pages:
    answers: list[dict[str, Any]]
    queries: list[str] = field(default_factory=list)

    def __call__(self, query: str, variables: Mapping[str, str]) -> dict[str, Any]:
        assert variables == {"owner": "romamo", "name": "demo"}
        self.queries.append(query)
        return self.answers.pop(0)


def test_s123_1_the_list_read_is_one_paged_query_of_issues_and_pulls_with_labels_and_blockers() -> None:
    first = page(
        [node(4, labels=("holder:agent",), **blocked(blocker_node(2, "CLOSED", "2026-10-27T09:00:00Z")))],
        [node(3, labels=("holder:maintainer",))],
        more=frozenset({"issues"}),
    )
    second = page([node(5, **blocked())], None)
    pages = Pages([first, second])
    found = item_list.read(REPO, pages)
    assert sorted(found.items) == [3, 4, 5]
    assert len(pages.queries) == 2
    for wanted in (
        "issues(states: OPEN, first: 100)",
        "pullRequests(states: OPEN, first: 100)",
        "updatedAt",
        "labels(first: 50)",
        "blockedBy(first: 20)",
        "closedAt",
        "nameWithOwner",
        "author { __typename login } authorAssociation",  # #4016
    ):
        assert wanted in pages.queries[0]
    # the next page asks only for the connection that has more, from its cursor
    assert 'issues(states: OPEN, first: 100, after: "c-issues")' in pages.queries[1]
    assert "pullRequests" not in pages.queries[1]
    four = found.items[4]
    assert four.blockers == (Blocker(REPO, 2, True, dt.datetime(2026, 10, 27, 9, 0, tzinfo=dt.UTC)),)
    assert found.items[3].kind is Kind.PULL and four.kind is Kind.ISSUE and four.title == "item 4"
    assert four.updated == dt.datetime(2026, 10, 27, 10, 0, tzinfo=dt.UTC)


@pytest.mark.parametrize(
    "bad",
    [
        node(4, updated="yesterday", **blocked()),
        node(4, updated="2026-10-27T10:00:00", **blocked()),
        {**node(4, **blocked()), "number": True},
        {**node(4, **blocked()), "labels": {"nodes": [{"name": 1}]}},
        node(4),  # an issue without its blockedBy
        node(4, **blocked(blocker_node(2, "MERGED"))),
        node(4, **blocked(blocker_node(2, "CLOSED"))),  # closed with no closedAt
        node(4, **blocked(blocker_node(2, repo="demo"))),
    ],
)
def test_s123_1_a_page_of_another_shape_is_refused(bad: dict[str, Any]) -> None:
    with pytest.raises(ShipmillError, match="the open items' list can't be read"):
        item_list.read(REPO, Pages([page([bad], [])]))


def test_s123_1_an_answer_with_no_repository_or_no_page_info_is_refused() -> None:
    with pytest.raises(ShipmillError, match="no repository"):
        item_list.read(REPO, Pages([{"data": None}]))
    with pytest.raises(ShipmillError, match="nodes and pageInfo"):
        item_list.read(REPO, Pages([{"data": {"repository": {"issues": {"nodes": []}, "pulls": {"nodes": []}}}}]))


def test_s123_2_an_items_blockers_are_read_from_its_relations() -> None:
    closed = Blocker(REPO, 2, True, T0)
    opened = Blocker("other/repo", 9, False, None)
    waiting = item(7, blockers=(closed, opened))
    assert waiting.waits_on == (opened,) and opened.named == "other/repo#9"
    assert waiting.freed(T0) and not waiting.freed(AFTER)


# -- the walk


def walked(source: Listed4, pick: Pick | None, handed: Handed | None = None, questions: int | None = None) -> Any:
    hands = Handed() if handed is None else handed
    return walk(source, Changes("sig"), Swept(NOW, (), None), hands, NOW, RETRY, True, questions=questions, pick=pick)


def mark_of(source: Listed4, at: dt.datetime | None = T0) -> ListedMark | None:
    """listed.json as the last list read left it, every item open then still open"""
    return None if at is None else ListedMark(at, frozenset(source.listed.items))


def pick_of(source: Listed4, at: dt.datetime | None = T0, **keys: Any) -> Pick:
    return Pick(source.listing, mark_of(source, at), **keys)


def test_s123_3_with_no_item_due_the_walk_reads_neither_tier_4_nor_6() -> None:
    source = Listed4({4: [NEEDS_PR], 6: [NEEDS_PR]}, listed=listing(item(7, "holder:agent")))
    found = walked(source, pick_of(source))
    assert source.reads == ["tier 1", "tier 2", "tier 3", "list"]
    assert found.tiers == (1, 2, 3, 5, 7) and found.item is None


def test_s123_3_the_walk_still_hands_an_item_of_a_later_tier() -> None:
    source = Listed4({}, listed=listing(item(7, "holder:agent")))
    swept = Swept(NOW, (PLANS,), None)
    found = walk(source, Changes("sig"), swept, Handed(), NOW, RETRY, True, pick=pick_of(source))
    assert found.item == PLANS and found.tier == 7
    assert "tier 4" not in source.reads and "tier 6" not in source.reads


def test_s123_3_the_list_is_read_once_and_only_by_a_walk_that_reaches_tier_4() -> None:
    source = Listed4({1: [INCIDENT]}, listed=listing(item(7)))
    found = walked(source, pick_of(source))
    assert found.item == INCIDENT and "list" not in source.reads
    source = Listed4({}, listed=listing(item(7, updated=AFTER)))
    walked(source, pick_of(source))
    assert source.reads.count("list") == 1 and "tier 4" in source.reads and "tier 6" in source.reads


@pytest.mark.parametrize(
    ("why", "pick", "items", "hands"),
    [
        ("no listed.json", {"at": None}, [item(7)], {}),
        ("always", {"always": True}, [item(7)], {}),
        ("written on since", {}, [item(7, updated=T0)], {}),
        ("a new pull request", {}, [item(3, pull=True, updated=AFTER)], {}),
        ("a blocker closed since", {}, [item(7, blockers=(Blocker(REPO, 2, True, AFTER),))], {}),
        (
            "a hand past retry",
            {},
            [item(7)],
            {"ISSUES NEEDS_PR #7": Hand(GateSession("s"), NOW - RETRY - dt.timedelta(minutes=1))},
        ),
        (
            "an error end past its hold",
            {},
            [item(7)],
            {"VETOED #7": Hand(GateSession("s"), T0, ended=End.ERROR, errors=1, until=AFTER)},
        ),
        (
            "an idle hand due",
            {},
            [item(7)],
            {"ISSUES NEEDS_PR #7": Hand(GateSession("s"), NOW - dt.timedelta(days=4), idle=True)},
        ),
        (
            "an idle hand on an unread item",
            {},
            [item(7)],
            {"ISSUES DECIDED #7": Hand(GateSession("s"), T0, idle=True, waits=ItemRef(REPO, 99))},
        ),
        (
            "an idle hand on an updated item",
            {},
            [item(7)],
            {"ISSUES DECIDED #7": Hand(GateSession("s"), T0, idle=True, waits=ItemRef(REPO, 98))},
        ),
    ],
)
def test_s123_4_an_item_is_due(why: str, pick: dict[str, Any], items: list[Listed], hands: dict[str, Hand]) -> None:
    source = Listed4({}, listed=listing(*items))
    chosen = Pick(source.listing, mark_of(source, pick.get("at", T0)), always=pick.get("always", False))
    waited = {ItemRef(REPO, 98): WaitedItem(AFTER, False)}
    assert due_items(source.listed, chosen, Handed(hands), NOW, RETRY, 3, waited) == (items[0].number,), why
    swept = Swept(NOW, (), None)
    read = walk(
        source, Changes("sig"), swept, Handed(hands), NOW, RETRY, True, idle_days=3, waited_read=waited, pick=chosen
    )
    assert "tier 4" in source.reads and "tier 6" in source.reads and 4 in read.tiers and 6 in read.tiers


@pytest.mark.parametrize(
    ("why", "items", "hands"),
    [
        ("written on before", [item(7, updated=T0 - dt.timedelta(seconds=1))], {}),
        (
            "a blocker closed before",
            [item(7, blockers=(Blocker(REPO, 2, True, BEFORE), Blocker(REPO, 3, False, None)))],
            {},
        ),
        ("a hand within retry", [item(7)], {"ISSUES NEEDS_PR #7": Hand(GateSession("s"), NOW - dt.timedelta(hours=1))}),
        (
            "an idle hand not due",
            [item(7)],
            {"ISSUES NEEDS_PR #7": Hand(GateSession("s"), NOW - dt.timedelta(days=1), idle=True)},
        ),
        ("a tier 3 hand", [item(7)], {"PRS_OPEN #7": Hand(GateSession("s"), NOW - RETRY * 2)}),
        ("a closed item's hand", [item(7)], {"ISSUES NEEDS_PR #8": Hand(GateSession("s"), NOW - RETRY * 2)}),
    ],
)
def test_s123_4_an_item_is_not_due(why: str, items: list[Listed], hands: dict[str, Hand]) -> None:
    source = Listed4({}, listed=listing(*items))
    found = due_items(source.listed, Pick(source.listing, mark_of(source)), Handed(hands), NOW, RETRY, 3, {})
    assert found == (), why


def test_s123_4_an_item_closed_since_the_last_read_is_due() -> None:
    source = Listed4({}, listed=listing(item(7)))
    closed = Pick(source.listing, ListedMark(T0, frozenset({7, 8})))  # #8 was open then
    assert due_items(source.listed, closed, Handed(), NOW, RETRY, 3, {}) == (8,)
    walked(source, closed)
    assert "tier 4" in source.reads and "tier 6" in source.reads


def test_s123_4_a_hand_by_fingerprint_past_retry_makes_the_walk_read_both_tiers() -> None:
    source = Listed4({}, listed=listing(item(7)))
    walked(source, pick_of(source), Handed({"f" * 16: Hand(GateSession("s"), NOW - RETRY * 2)}))
    assert "tier 4" in source.reads and "tier 6" in source.reads
    within = Listed4({}, listed=listing(item(7)))
    walked(within, pick_of(within), Handed({"f" * 16: Hand(GateSession("s"), NOW - dt.timedelta(hours=1))}))
    assert "tier 6" not in within.reads


def test_s123_5_a_skip_keeps_the_hands_of_open_items_and_their_idle_marks() -> None:
    idle = Hand(GateSession("s"), NOW - dt.timedelta(days=1), idle=True)
    hands = Handed(
        {"ISSUES NEEDS_PR #7": idle, "ISSUES NEW #8": Hand(GateSession("s"), NOW - dt.timedelta(hours=1), idle=True)}
    )
    source = Listed4({}, listed=listing(item(7)))  # #8 is no longer open
    found = walked(source, pick_of(source), hands)
    assert found.kept == frozenset({"ISSUES NEEDS_PR #7"})
    assert set(found.handed.hands) == {"ISSUES NEEDS_PR #7"}  # #8's idle hand went with its item
    assert found.handed.hands["ISSUES NEEDS_PR #7"].idle
    assert found.listed == frozenset({7})


def test_s123_5_a_skip_keeps_a_hand_by_fingerprint() -> None:
    """Dropped, its item would go to a second session at the next walk that reads the tiers"""
    printed = {"f" * 16: Hand(GateSession("s"), NOW - dt.timedelta(hours=1))}
    source = Listed4({}, listed=listing(item(7)))
    found = walked(source, pick_of(source), Handed(printed))
    assert "tier 6" not in source.reads and hands_after(found, Live(), NOW, RETRY).hands == printed


def test_s123_5_at_the_questions_limit_a_skip_counts_the_labelled_items_and_holds_no_build_row() -> None:
    source = Listed4({6: [NEEDS_PR]}, listed=listing(item(8, "needs-decision"), item(9, "needs-decision"), item(7)))
    found = walked(source, pick_of(source), questions=2)
    assert found.questions is not None and found.questions.waiting == (8, 9) and found.questions.held == ()
    below = Listed4({}, listed=listing(item(8, "needs-decision")))
    assert walked(below, pick_of(below), questions=2).questions is None


# -- listed.json


def test_s123_6_a_malformed_listed_json_fails_naming_its_path(tmp_path: Path) -> None:
    path = tmp_path / LISTED
    assert load_listed(path) is None
    for text in (
        "{",
        "[]",
        '{"at": "2026-10-27T10:00:00Z"}',
        '{"at": "2026-10-27T10:00:00", "open": []}',
        '{"at": "2026-10-27T10:00:00Z", "open": [true]}',
        '{"at": "2026-10-27T10:00:00Z", "open": [0]}',
        '{"at": "2026-10-27T10:00:00Z", "open": [], "more": 1}',
    ):
        path.write_text(text, encoding="utf-8")
        with pytest.raises(ShipmillError, match=re.escape(str(path))):
            load_listed(path)


# -- a source with no list


def test_s123_7_from_a_source_with_no_list_the_walk_reads_the_tiers() -> None:
    plain = Source({})  # a source with no list read
    walk(plain, Changes("sig"), Swept(NOW, (), None), Handed(), NOW, RETRY, True)
    assert "tier 4" in plain.reads and "tier 6" in plain.reads
