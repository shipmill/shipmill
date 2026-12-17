"""Spec 126: the list read reads the waits of issues labelled text-wait (S-126-10 to S-126-12)"""

import datetime as dt
import importlib.util
import re
import sys
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from shipmill import item_list
from shipmill.errors import ReleaseError
from shipmill.item_list import Blocker, Listed, Source
from shipmill.model import Kind, Labels

from . import items, threads

REPO = "romamo/demo"
CLOSED_AT = "2026-10-27T09:00:00Z"
T0 = dt.datetime(2026, 10, 27, 8, 0, tzinfo=dt.UTC)
RESOURCE = re.compile(r'(r\d+): resource\(url: "https://github\.com/([\w.-]+/[\w.-]+)/issues/(\d+)"\)')


def node(number: int, *labels: str, relations: tuple[dict[str, Any], ...] = ()) -> dict[str, Any]:
    return {
        "number": number,
        "title": f"item {number}",
        "updatedAt": "2026-10-27T10:00:00Z",
        "labels": {"nodes": [{"name": n} for n in labels]},
        "blockedBy": {"nodes": list(relations)},
        "headRefOid": "a" * 40,  # S-158-27: read for a pull request, ignored for an issue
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


def records(*depends: str, waits: tuple[str, ...] = ()) -> dict[str, Any]:
    """An issue as ISSUE_RECORDS reads it (S-160-23): shipmill's own body with its `item depends=`
    pair, and the App's waits-on comments naming waits"""
    author = {"author": {"__typename": "Bot", "login": "shipmill-o"}, "authorAssociation": "NONE"}
    said = [{**comment(threads.waits_on(w, "the forge refused it", repo=REPO)), **author} for w in waits]
    body = items.body("Why.", depends=depends, repo=REPO) if depends else "Why."
    return {"body": body, "createdAt": "2026-10-01T00:00:00Z", "lastEditedAt": None, **author} | {
        "comments": {"nodes": said}
    }


def comment(body: str) -> dict[str, Any]:
    return {"databaseId": 9, "body": body, "createdAt": "2026-10-02T00:00:00Z", "lastEditedAt": None}


@dataclass
class GitHub:
    """The list read's GraphQL: the pages in order, then each resource() by its URL from issues
    (an issue's records, as ISSUE_RECORDS reads them) and items (an item's state and closedAt); a
    URL in neither answers null"""

    pages: list[dict[str, Any]]
    issues: Mapping[str, dict[str, Any]] = field(default_factory=dict)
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
            named = f"{repo}#{number}"
            if "comments" in query:
                found = self.issues.get(named)
                data[alias] = None if found is None else {"number": int(number), **found}
            else:
                data[alias] = self.items.get(named)
        return {"data": data}


def state(state: str, closed: str | None = None) -> dict[str, Any]:
    return {"state": state, "closedAt": closed}


def test_s126_10_the_page_carries_no_body_and_with_no_text_wait_one_query_per_page() -> None:
    github = GitHub([page([node(4, "bug", relations=(relation(2),)), node(5)], [node(6)])])
    found = item_list.read(REPO, github)
    assert len(github.queries) == 1
    assert "body" not in github.queries[0]
    assert found.items[4].blockers == (Blocker(REPO, 2, False, None),)
    assert all(b.source is Source.RELATION for i in found.items.values() for b in i.blockers)


def test_s126_10_a_pull_request_labelled_text_wait_reads_no_body() -> None:
    pull = {k: v for k, v in node(6, "text-wait").items() if k != "blockedBy"}
    github = GitHub([page([node(4)], [pull])])
    item_list.read(REPO, github)
    assert len(github.queries) == 1


def test_s126_11_a_labelled_issue_gets_a_line_blocker_for_each_unrecorded_record() -> None:
    github = GitHub(
        [page([node(4, "text-wait", relations=(relation(2),)), node(5, relations=(relation(7),))])],
        issues={f"{REPO}#4": records("#2", "acme/web#9", waits=("acme/web#11",))},
        items={"acme/web#9": state("CLOSED", CLOSED_AT), "acme/web#11": state("MERGED", CLOSED_AT)},
    )
    found = item_list.read(REPO, github)
    at = dt.datetime(2026, 10, 27, 9, 0, tzinfo=dt.UTC)
    assert found.items[4].blockers == (
        Blocker(REPO, 2, False, None),
        Blocker("acme/web", 9, True, at, Source.LINE),
        Blocker("acme/web", 11, True, at, Source.LINE),
    )
    assert found.items[5].blockers == (Blocker(REPO, 7, False, None),)  # not labelled: no records read
    # the page, then the labelled issues' records, then the named items, each one query
    assert len(github.queries) == 3
    assert f"https://github.com/{REPO}/issues/4" in github.queries[1]
    assert "issues/5" not in github.queries[1]
    assert "acme/web/issues/9" in github.queries[2] and "acme/web/issues/11" in github.queries[2]
    assert f"{REPO}/issues/2" not in github.queries[2]  # the relation records it


def test_s126_11_s160_23_a_depends_on_line_gives_no_line_blocker() -> None:
    person = {**records(), "body": "Depends on #3", "author": {"__typename": "User", "login": "amy"}}
    github = GitHub([page([node(4, "text-wait")])], issues={f"{REPO}#4": person})
    four = item_list.read(REPO, github).items[4]
    assert four.blockers == ()
    assert len(github.queries) == 2  # no item named, so no state query


def test_s126_11_an_open_item_waits_and_one_github_cant_resolve_never_reads_closed() -> None:
    github = GitHub(
        [page([node(4, "text-wait")])],
        issues={f"{REPO}#4": records("#3", "other/gone#8")},
        items={f"{REPO}#3": state("OPEN")},
    )
    four = item_list.read(REPO, github).items[4]
    assert four.blockers == (
        Blocker(REPO, 3, False, None, Source.LINE),
        Blocker("other/gone", 8, False, None, Source.LINE),
    )
    assert four.waits_on == four.blockers and not four.freed(T0)


def test_s126_11_an_issue_github_answers_null_for_keeps_its_relations_alone() -> None:
    github = GitHub([page([node(4, "text-wait", relations=(relation(2),))])])
    four = item_list.read(REPO, github).items[4]
    assert four.blockers == (Blocker(REPO, 2, False, None),)


def test_s126_11_an_issue_without_its_comments_is_refused() -> None:
    bare = {k: v for k, v in records("#3").items() if k != "comments"}
    github = GitHub([page([node(4, "text-wait")])], issues={f"{REPO}#4": bare})
    with pytest.raises(ReleaseError, match="needs its body and its comments"):
        item_list.read(REPO, github)


def test_s126_11_records_and_items_are_read_one_query_per_100() -> None:
    issues = [node(n, "text-wait") for n in range(1, 151)]
    github = GitHub(
        [page(issues)],
        issues={f"{REPO}#{n}": records(f"acme/web#{n}") for n in range(1, 151)},
        items={f"acme/web#{n}": state("OPEN") for n in range(1, 151)},
    )
    found = item_list.read(REPO, github)
    assert len(github.queries) == 5  # the page, 2 of records, 2 of items
    assert [len(RESOURCE.findall(q)) for q in github.queries[1:]] == [100, 50, 100, 50]
    assert found.items[150].blockers == (Blocker("acme/web", 150, False, None, Source.LINE),)


def test_s126_11_an_item_named_by_two_issues_is_read_once() -> None:
    github = GitHub(
        [page([node(4, "text-wait"), node(5, "text-wait")])],
        issues={f"{REPO}#4": records("acme/web#9"), f"{REPO}#5": records("Acme/Web#9")},
        items={"acme/web#9": state("OPEN")},
    )
    item_list.read(REPO, github)
    assert len(RESOURCE.findall(github.queries[2])) == 1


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
    github = GitHub([page([node(4, "text-wait")])], issues={f"{REPO}#4": records("#3")}, items={f"{REPO}#3": answer})
    with pytest.raises(ReleaseError, match="the open items' list can't be read"):
        item_list.read(REPO, github)


def test_s126_12_a_line_blocker_closed_since_the_last_walk_frees_the_issue() -> None:
    after = T0 + dt.timedelta(minutes=30)
    freed = Listed(
        4, Kind.ISSUE, "t", T0, Labels.of(["text-wait"]), (Blocker("acme/web", 9, True, after, Source.LINE),)
    )
    assert freed.freed(T0) and not freed.freed(after + dt.timedelta(seconds=1))
    assert freed.waits_on == ()
    open_line = Listed(4, Kind.ISSUE, "t", T0, Labels.of(["text-wait"]), (Blocker(REPO, 3, False, None, Source.LINE),))
    assert not open_line.freed(T0) and open_line.waits_on == open_line.blockers


def triage_state() -> ModuleType:
    path = Path(__file__).parents[1] / "skills/github-issue-triage/scripts/triage_state.py"
    spec = importlib.util.spec_from_file_location("triage_state_for_list_read", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module  # dataclasses look their module up by name
    spec.loader.exec_module(module)
    return module


def test_s126_11_depends_lines_read_as_triage_state_reads_them() -> None:
    ts = triage_state()
    for name in ("DEPENDS", "STRICT_DEPENDS", "FENCE", "PLACEHOLDER"):
        assert getattr(item_list, name).pattern == getattr(ts, name).pattern, name
        assert getattr(item_list, name).flags == getattr(ts, name).flags, name
    assert item_list.STRICT_REF == ts.STRICT_REF
    assert item_list.REFERENCE.pattern == ts.DEPENDENCY.pattern
