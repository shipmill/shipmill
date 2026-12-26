"""#3496: the reads that stopped short of what GitHub has read to the end, or fail: an error is no
deletion, an issue keeps its blockers past the first 20, a held plan sees a release behind newer tags, and
a page without a cursor is never asked for again"""

import datetime as dt
import re
from collections.abc import Mapping, Sequence
from typing import Any

import pytest

from shipmill.domain.errors import ShipmillError
from shipmill.domain.items.plan_answers import Hold
from shipmill.domain.items.project_rows import Product
from shipmill.forge import item_list, plan_reads, product_counts
from shipmill.forge.change_check import check
from shipmill.forge.graphql_pages import Variables

from .test_list_read_line_waits import GitHub, node, page, records, relation, state

REPO = "romamo/demo"
HELD_AT = dt.datetime(2026, 11, 1, tzinfo=dt.UTC)
NOW = dt.datetime(2026, 12, 1, tzinfo=dt.UTC)
STUCK = {"pageInfo": {"hasNextPage": True, "endCursor": None}, "nodes": []}


# -- an error is no deletion


class Failing(GitHub):
    """The list read's GitHub, whose read of some items by URL answers null with an error of a kind"""

    def __init__(self, asked: str, kind: str) -> None:
        waits = {f"{REPO}#4": records("#2")}
        super().__init__([page([node(4, "text-wait")])], waits, {f"{REPO}#2": state("OPEN")})
        self.asked, self.kind = asked, kind

    def __call__(self, query: str, variables: Mapping[str, str]) -> dict[str, Any]:
        answer = super().__call__(query, variables)
        if "resource(" not in query or ("comments" in query) is not (self.asked == "records"):
            return answer
        return {"data": {"r0": None}, "errors": [{"type": self.kind, "path": ["r0"], "message": "No."}]}


@pytest.mark.parametrize(
    ("asked", "kind"),
    [("records", "SERVICE_UNAVAILABLE"), ("records", "FORBIDDEN"), ("states", "SERVICE_UNAVAILABLE")],
)
def test_3496_an_error_on_an_item_fails_the_list(asked: str, kind: str) -> None:
    with pytest.raises(ShipmillError, match=kind):
        item_list.read(REPO, Failing(asked, kind))


@pytest.mark.parametrize("kind", ["NOT_FOUND", "FORBIDDEN"])
def test_3496_a_wait_on_an_item_the_token_cant_read_stands(kind: str) -> None:
    (found,) = item_list.read(REPO, Failing("states", kind)).items[4].blockers
    assert (found.number, found.closed) == (2, False)


def test_3496_a_deleted_issues_records_are_none() -> None:
    assert item_list.read(REPO, Failing("records", "NOT_FOUND")).items[4].blockers == ()


# -- blockers past the first page


class Blocked:
    """GitHub over one open issue blocked by those items, its relations read as each query asks"""

    def __init__(self, blockers: Sequence[dict[str, Any]], cursor: str | None = None) -> None:
        self.blockers, self.cursor = blockers, cursor
        self.queries: list[str] = []

    def __call__(self, query: str, variables: Mapping[str, str]) -> dict[str, Any]:
        self.queries.append(query)
        asked = re.search(r'blockedBy\(first: (\d+)(?:, after: "(\d+)")?\)', query)
        assert asked is not None
        start = int(asked[2] or 0)
        end = start + int(asked[1])
        info = {"hasNextPage": end < len(self.blockers), "endCursor": self.cursor or str(end)}
        relations = {"pageInfo": info, "nodes": list(self.blockers[start:end])}
        if " issue(number: 4)" in query:
            return {"data": {"repository": {"issue": {"blockedBy": relations}}}}
        return page([{**node(4), "blockedBy": relations}])


def closed(count: int) -> list[dict[str, Any]]:
    return [relation(100 + n, closed="2026-10-01T00:00:00Z") for n in range(count)]


@pytest.mark.parametrize("before", [20, 140])
def test_3496_an_open_blocker_past_the_first_page_holds_its_issue(before: int) -> None:
    found = item_list.read(REPO, Blocked([*closed(before), relation(7)])).items[4]
    assert len(found.blockers) == before + 1
    assert [b.number for b in found.waits_on] == [7]


def test_3496_blockers_that_fit_the_first_page_cost_no_query_more() -> None:
    github = Blocked(closed(20))
    assert len(item_list.read(REPO, github).items[4].blockers) == 20
    assert len(github.queries) == 1


def test_3496_blockers_whose_cursor_stands_still_fail_the_list() -> None:
    with pytest.raises(ShipmillError, match="did not advance"):
        item_list.read(REPO, Blocked(closed(300), cursor="40"))


# -- a release behind newer tags


class Tags:
    """GitHub's tags in their order, read back a page at a time"""

    def __init__(self, *tags: tuple[str, dt.datetime]) -> None:
        self.tags = tags
        self.queries = 0

    def __call__(self, query: str, variables: Variables) -> dict[str, Any]:
        self.queries += 1
        last = re.search(r"last: (\d+)", query)
        size = int(variables["size"]) if last is None else int(last[1])
        end = int(variables.get("cursor", len(self.tags)))
        start = max(end - size, 0)
        nodes = [{"name": name, "target": {"committedDate": at.isoformat()}} for name, at in self.tags[start:end]]
        info = {"hasPreviousPage": start > 0, "startCursor": str(start)}
        return {"data": {"repository": {"tags": {"pageInfo": info, "nodes": nodes}}}}


def dev(count: int, start: dt.datetime) -> list[tuple[str, dt.datetime]]:
    return [(f"v1.1.0.dev{n}", start + dt.timedelta(minutes=n)) for n in range(count)]


RELEASED = ("v1.0.0", HELD_AT + dt.timedelta(days=1))
OLD = dev(400, HELD_AT - dt.timedelta(days=9))
LATER = HELD_AT + dt.timedelta(days=2)


@pytest.mark.parametrize("newer", [10, 60, 160])
def test_3496_a_held_plan_sees_the_release_behind_newer_tags(newer: int) -> None:
    tags = Tags(*OLD, RELEASED, *dev(newer, LATER))
    met = plan_reads.gh_holds(REPO, tags, NOW)(Hold("release", HELD_AT))
    assert (met.at, met.what) == (RELEASED[1], "v1.0.0")


def test_3496_the_tags_before_the_hold_are_left_unread() -> None:
    """Of 461 tags, the page after the one the hold falls in is the last, and a second plan reads none again"""
    tags = Tags(*OLD, RELEASED, *dev(60, LATER))
    holds = plan_reads.gh_holds(REPO, tags, NOW)
    holds(Hold("release", HELD_AT))
    assert tags.queries == 3
    holds(Hold("release", HELD_AT))
    assert tags.queries == 3


def test_3496_with_no_tag_since_the_hold_one_query_is_enough() -> None:
    tags = Tags(*OLD)
    assert plan_reads.gh_holds(REPO, tags, NOW)(Hold("release", HELD_AT)).at is None
    assert tags.queries == 1


# -- a page with no cursor


class Stuck:
    """GitHub answering that there is more, and no cursor to read it from"""

    def __init__(self) -> None:
        self.asked = 0

    def answer(self) -> None:
        self.asked += 1
        assert self.asked < 5, "the same page is asked for again and again"

    def graphql(self, via: str, query: str, variables: dict[str, str], step: str) -> dict[str, Any]:
        self.answer()
        return {"repository": {"issues": STUCK}}


def test_3496_plan_issues_with_no_cursor_fail_the_read() -> None:
    with pytest.raises(ShipmillError, match="did not advance"):
        product_counts.product_plan_issues(Product("o/home", ("o/home", "o/part"), 1), [], Stuck())


def test_3496_a_change_check_with_no_cursor_fails() -> None:
    stuck = Stuck()

    def graphql(query: str, variables: Mapping[str, str]) -> dict[str, Any]:
        stuck.answer()
        names = ("updated", "pulls", "incidents", "closed")
        return {"data": {"repository": dict.fromkeys(names, STUCK)}}

    with pytest.raises(ShipmillError, match="did not advance"):
        check(REPO, HELD_AT, "incident", (), graphql, lambda path: pytest.fail(path), NOW)
