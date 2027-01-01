"""Spec 126, S-173-34: the list read gives an issue the waits the item cache recorded from its marks, and
reads no label for them (S-126-10 to S-126-12)"""

import datetime as dt
import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

import pytest

from shipmill.domain.errors import ShipmillError
from shipmill.domain.items.kind import Kind
from shipmill.domain.items.label import Labels
from shipmill.domain.items.listing import Blocker, Listed, RecordedWaits, Source
from shipmill.domain.reference import ItemRef
from shipmill.forge import item_list

REPO = "romamo/demo"
UPDATED = "2026-10-27T10:00:00Z"
CLOSED_AT = "2026-10-27T09:00:00Z"
T0 = dt.datetime(2026, 10, 27, 8, 0, tzinfo=dt.UTC)
RESOURCE = re.compile(r'(r\d+): resource\(url: "https://github\.com/([\w.-]+/[\w.-]+)/issues/(\d+)"\)')


def node(number: int, *labels: str, relations: tuple[dict[str, Any], ...] = ()) -> dict[str, Any]:
    return {
        "number": number,
        "title": f"item {number}",
        "updatedAt": UPDATED,
        "labels": {"nodes": [{"name": n} for n in labels]},
        "blockedBy": {"pageInfo": {"hasNextPage": False, "endCursor": None}, "nodes": list(relations)},
        "headRefOid": "a" * 40,  # S-158-27: read for a pull request, ignored for an issue
        "headRefName": f"branch-{number}",  # S-161-4: likewise
        "isCrossRepository": False,
        "createdAt": "2026-10-27T09:00:00Z",  # #3992: likewise
        "mergeable": "MERGEABLE",
        "author": {"__typename": "User", "login": "amy"},  # #4016
        "authorAssociation": "MEMBER",
        "commits": {"nodes": []},
    }


def relation(number: int, repo: str = REPO, closed: str | None = None) -> dict[str, Any]:
    state = "OPEN" if closed is None else "CLOSED"
    return {"number": number, "state": state, "closedAt": closed, "repository": {"nameWithOwner": repo}}


def page(issues: list[dict[str, Any]], pulls: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    info = {"hasNextPage": False, "endCursor": None}
    return {
        "data": {
            "repository": {
                "issues": {"pageInfo": info, "nodes": issues},
                "pulls": {"pageInfo": info, "nodes": pulls or []},
            }
        }
    }


def recorded(*waits: str, at: str = UPDATED) -> RecordedWaits:
    """What the item cache keeps of an issue's marks, read at its updatedAt"""
    return RecordedWaits(dt.datetime.fromisoformat(at), tuple(ItemRef.parse(w) for w in waits))


@dataclass
class GitHub:
    """The list read's GraphQL: the pages in order, then each resource() by its URL from items
    (an item's state and closedAt); a URL not in it answers null"""

    pages: list[dict[str, Any]]
    items: Mapping[str, object] = field(default_factory=dict)
    queries: list[str] = field(default_factory=list)

    def __call__(self, query: str, variables: Mapping[str, str]) -> dict[str, Any]:
        self.queries.append(query)
        if "repository(owner: $owner" in query:
            assert variables == {"owner": "romamo", "name": "demo"}
            return self.pages.pop(0)
        assert variables == {}
        data: dict[str, Any] = {}
        for alias, repo, number in RESOURCE.findall(query):
            data[alias] = self.items.get(f"{repo}#{number}")
        return {"data": data}


def state(state: str, closed: str | None = None) -> dict[str, Any]:
    return {"state": state, "closedAt": closed}


def test_s126_10_the_page_carries_no_body_and_with_no_recorded_wait_one_query_per_page() -> None:
    github = GitHub([page([node(4, "text-wait", relations=(relation(2),)), node(5)], [node(6)])])
    found = item_list.read(REPO, github)
    assert len(github.queries) == 1  # proves: S-173-34
    assert "body" not in github.queries[0]
    assert found.items[4].blockers == (Blocker(REPO, 2, False, None),)
    assert all(b.source is Source.RELATION for i in found.items.values() for b in i.blockers)


def test_s126_11_an_issue_gets_a_line_blocker_for_each_recorded_wait_no_relation_holds() -> None:
    github = GitHub(
        [page([node(4, relations=(relation(2),)), node(5, relations=(relation(7),))])],
        items={"acme/web#9": state("CLOSED", CLOSED_AT), "acme/web#11": state("MERGED", CLOSED_AT)},
    )
    found = item_list.read(REPO, github, {4: recorded(f"{REPO}#2", "acme/web#9", "acme/web#11")})
    at = dt.datetime(2026, 10, 27, 9, 0, tzinfo=dt.UTC)
    assert found.items[4].blockers == (
        Blocker(REPO, 2, False, None),
        Blocker("acme/web", 9, True, at, Source.LINE),
        Blocker("acme/web", 11, True, at, Source.LINE),
    )
    assert found.items[4].recorded and not found.items[5].recorded
    assert found.items[5].blockers == (Blocker(REPO, 7, False, None),)
    assert len(github.queries) == 2  # the page, then the named items
    assert "acme/web/issues/9" in github.queries[1] and "acme/web/issues/11" in github.queries[1]
    assert f"{REPO}/issues/2" not in github.queries[1]  # the relation holds it


def test_s126_11_an_item_open_on_the_list_is_asked_for_no_more() -> None:
    github = GitHub([page([node(4)], [node(6)])])
    four = item_list.read(REPO, github, {4: recorded("Romamo/Demo#6")}).items[4]
    assert four.blockers == (Blocker("Romamo/Demo", 6, False, None, Source.LINE),)
    assert len(github.queries) == 1


@pytest.mark.parametrize("number", [4, 6, 8], ids=["written on since", "a pull request", "no longer open"])
def test_s126_11_waits_recorded_of_another_version_or_item_say_nothing(number: int) -> None:
    github = GitHub([page([node(4)], [node(6)])])
    at = "2026-10-27T09:59:59Z" if number == 4 else UPDATED
    found = item_list.read(REPO, github, {number: recorded("acme/web#9", at=at)})
    assert set(found.items) == {4, 6} and all(i.blockers == () for i in found.items.values())
    assert len(github.queries) == 1


def test_s126_11_an_open_item_waits_and_one_github_cant_resolve_never_reads_closed() -> None:
    github = GitHub([page([node(4)])], items={f"{REPO}#3": state("OPEN")})
    four = item_list.read(REPO, github, {4: recorded(f"{REPO}#3", "other/gone#8")}).items[4]
    assert four.blockers == (
        Blocker(REPO, 3, False, None, Source.LINE),
        Blocker("other/gone", 8, False, None, Source.LINE),
    )
    assert four.waits_on == four.blockers and not four.freed(T0)


def test_s126_11_items_are_read_one_query_per_100() -> None:
    numbers = range(1, 151)
    github = GitHub([page([node(n) for n in numbers])], items={f"acme/web#{n}": state("OPEN") for n in numbers})
    found = item_list.read(REPO, github, {n: recorded(f"acme/web#{n}") for n in numbers})
    assert [len(RESOURCE.findall(q)) for q in github.queries] == [0, 100, 50]
    assert found.items[150].blockers == (Blocker("acme/web", 150, False, None, Source.LINE),)


def test_s126_11_an_item_named_by_two_issues_is_read_once() -> None:
    github = GitHub([page([node(4), node(5)])], items={"acme/web#9": state("OPEN")})
    item_list.read(REPO, github, {4: recorded("acme/web#9"), 5: recorded("Acme/Web#9")})
    assert len(RESOURCE.findall(github.queries[1])) == 1


@pytest.mark.parametrize(
    "answer",
    [
        state("DONE"),
        state("CLOSED"),  # closed with no closedAt
        state("CLOSED", "yesterday"),
        "a string",
    ],
)
def test_s126_11_an_item_of_another_shape_is_refused(answer: object) -> None:
    github = GitHub([page([node(4)])], items={f"{REPO}#3": answer})
    with pytest.raises(ShipmillError, match="the open items' list can't be read"):
        item_list.read(REPO, github, {4: recorded(f"{REPO}#3")})


def test_s126_12_a_line_blocker_closed_since_the_last_walk_frees_the_issue() -> None:
    after = T0 + dt.timedelta(minutes=30)
    freed = Listed(4, Kind.ISSUE, "t", T0, Labels(), (Blocker("acme/web", 9, True, after, Source.LINE),))
    assert freed.freed(T0) and not freed.freed(after + dt.timedelta(seconds=1))
    assert freed.waits_on == ()
    open_line = Listed(4, Kind.ISSUE, "t", T0, Labels(), (Blocker(REPO, 3, False, None, Source.LINE),))
    assert not open_line.freed(T0) and open_line.waits_on == open_line.blockers
