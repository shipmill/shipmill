"""#3041 (spec 160 part 3e-4 follow-ups): a bulk read that leaves an item's older comments out pages
them back with triage.complete_thread, so a verdict or a wait that sits only in the older page is
still read: the pool's full read, the gate's change check and its waits-on read, the list read's
`with_lines` and chains.py's reads. complete_thread itself fails as a ReleaseError naming the item"""

from __future__ import annotations

import datetime as dt
import json
import re
from collections.abc import Mapping
from types import ModuleType
from typing import Any

import pytest

from shipmill import item_list, walk
from shipmill.domain.items import pool_findings
from shipmill.domain.items.pool_findings import Serves
from shipmill.errors import ReleaseError
from shipmill.forge import pool_reads
from shipmill.item_list import Blocker, Listed, Source
from shipmill.model import ItemRef, Kind, Labels
from shipmill.state import triage

from . import chains_out, threads
from . import test_gate_walk as gate
from . import test_pool as pools
from . import test_s160_issue_depends as waits
from .test_chains import Forge
from .test_chains import ch as ch  # noqa: F401  (the fixture)
from .test_s160_slim_model import noise, older_answer

OLDER = re.compile(r'issueOrPullRequest\(number: (\d+)\) .*before: "([^"]+)"')


def windowed(nodes: list[dict[str, Any]]) -> tuple[dict[str, Any], dict[str, Any]]:
    """A thread whose own comments THREAD_WINDOW+1 newer ones bury, as a bulk read gives it (its
    newest window, with where older ones start), and the older page complete_thread reads back"""
    newest = {"pageInfo": {"hasPreviousPage": True, "startCursor": "c2"}, "nodes": noise(triage.THREAD_WINDOW + 1)}
    older = {"pageInfo": {"hasPreviousPage": False, "startCursor": "c1"}, "nodes": nodes}
    return newest, older


def own_comment(body: str, login: str = "shipmill-o") -> dict[str, Any]:
    """A comment of the App's, as the older page's COMMENT fields read it"""
    return {
        "databaseId": 501,
        "body": body,
        "createdAt": "2026-01-02T00:00:00Z",
        "lastEditedAt": None,
        "author": {"__typename": "Bot", "login": login},
        "authorAssociation": "NONE",
    }


# -- complete_thread fails as a read does, naming the item


def test_3041_a_cursor_that_does_not_advance_fails_naming_the_item() -> None:
    item = {"number": 7, "comments": windowed([])[0]}
    stuck = {"pageInfo": {"hasPreviousPage": True, "startCursor": "c2"}, "nodes": []}
    with pytest.raises(ReleaseError, match=r"o/r#7: .*page cursor did not advance"):
        triage.complete_thread(item, ("o", "r"), lambda query, variables: older_answer(stuck))
    unnamed = {"number": 7, "comments": {"pageInfo": {"hasPreviousPage": True, "startCursor": None}, "nodes": []}}
    with pytest.raises(ReleaseError, match=r"o/r#7: .*did not advance \(None\)"):
        triage.complete_thread(unnamed, ("o", "r"), lambda query, variables: older_answer(stuck))


def test_3041_an_older_page_without_its_page_info_fails_naming_the_item() -> None:
    item = {"number": 7, "comments": windowed([])[0]}
    with pytest.raises(ReleaseError, match=r"o/r#7's older comments can't be read: .*no pageInfo"):
        triage.complete_thread(item, ("o", "r"), lambda query, variables: older_answer({"nodes": []}))


# -- the pool's full read (S-145-14): the verdict whose goals an issue serves


def test_3041_pool_reads_a_long_thread_back() -> None:
    said = pools.verdict("G-1").node()
    newest, older = windowed([{**said, "author": {"__typename": "Bot", "login": "app"}}])
    issue = {**pools.gnode(4), "comments": newest}
    queries: list[str] = []

    def graphql(query: str, variables: Mapping[str, str]) -> dict[str, Any]:
        queries.append(query)
        if 'before: "c2"' in query:
            assert "number: 4)" in query and variables == {"owner": "o", "name": "r"}
            return older_answer(older)
        name = "issues" if "issues(" in query else "pullRequests"
        nodes = [issue] if name == "issues" else []
        page = {"pageInfo": {"hasNextPage": False, "endCursor": None}, "nodes": nodes}
        return {"data": {"repository": {name: page}}}

    assert triage.WINDOW_INFO in pool_reads.ISSUE_FIELDS
    found, cut = pool_reads.read_full(pools.REPO, graphql)
    assert not cut and [i.ref.number for i in found] == [4]
    assert len(found[0].comments) == triage.THREAD_WINDOW + 2
    assert pool_findings.verdict_serves(found[0], pools.BOT) == Serves(("G-1",))
    assert len(queries) == 3  # the issues, the pull requests, #4's older page


# -- the gate's change check (S-160-23) and its waits-on read (S-089-12)


def test_3041_s160_23_the_change_checks_pull_request_read_pages_a_long_thread_back() -> None:
    newest, older = windowed([own_comment(threads.waits_on(f"{gate.REPO}#12", "the schema", repo=gate.REPO))])
    gh = gate.Gh([gate.graphql_answer(pulls=[{**gate.pull(3), "comments": newest}]), older_answer(older)], gate.runs())
    found = walk.check(gate.REPO, gate.NOW, "incident", (), gh.graphql, gh.read, gate.NOW, "shipmill-o[bot]")
    prs = found.known["prs"]
    assert isinstance(prs, list) and [p["depends"] for p in prs] == [[f"{gate.REPO}#12"]]
    assert len(gh.queries) == 2 and 'before: "c2"' in gh.queries[1] and "number: 3)" in gh.queries[1]


def test_3041_s089_12_waits_on_reads_a_long_thread_back() -> None:
    newest, older = windowed([own_comment(threads.waits_on("o/r#12", "the schema", repo="o/r"))])
    queries: list[str] = []

    def graphql(query: str, variables: Mapping[str, str]) -> dict[str, Any]:
        queries.append(query)
        if 'before: "c2"' in query:
            assert "number: 7)" in query and variables == {"owner": "o", "name": "r"}
            return older_answer(older)
        return {"data": {"repository": {"i7": {"comments": newest}, "i8": {"comments": {"nodes": []}}}}}

    assert triage.WINDOW_INFO in walk.waits_query([7])
    assert walk.waits_on("o/r", [7, 8], "shipmill-o[bot]", graphql) == {7: ItemRef("o/r", 12)}
    assert len(queries) == 2


# -- the list read's line blockers (S-126-11, S-160-23)


def test_3041_s126_11_with_lines_reads_a_long_thread_back() -> None:
    newest, older = windowed([waits.refused_wait("x/y#8")])
    nodes = {
        "o/r#4": {**waits.issue("Needs it."), "comments": newest},
        "o/r#5": waits.issue("Needs that."),
    }
    queries: list[str] = []

    def graphql(query: str, variables: Mapping[str, str]) -> dict[str, Any]:
        queries.append(query)
        if 'before: "c2"' in query:
            assert "number: 4)" in query and variables == {"owner": "o", "name": "r"}
            return older_answer(older)
        found = waits.RESOURCE.findall(query)
        if "comments" in query:  # the records, each with its own number
            return {"data": {a: {**nodes[f"{r}#{n}"], "number": int(n)} for a, r, n in found}}
        return {"data": {a: {"state": "OPEN", "closedAt": None} for a, _, _ in found}}

    at = dt.datetime(2026, 10, 27, 8, tzinfo=dt.UTC)
    labelled = [Listed(n, Kind.ISSUE, "a", at, Labels.of([waits.TEXT_WAIT])) for n in (4, 5)]
    found = item_list.with_lines(waits.REPO, labelled, graphql, waits.BOT)
    assert found[4].blockers == (Blocker("x/y", 8, False, None, Source.LINE),)
    assert found[5].blockers == ()
    assert len(queries) == 3  # the records, #4's older page, the states


# -- chains.py's reads: resolve (link, unlink) and the walk's items (show)


class LongForge(Forge):
    """The forge whose reads give a thread longer than THREAD_WINDOW as its newest window, with
    where older ones start, and answer the older page complete_thread asks for"""

    def pull(self, found: dict[str, str]) -> dict[str, Any]:
        node = super().pull(found)
        nodes = node["comments"]["nodes"]
        more = len(nodes) > triage.THREAD_WINDOW
        info = {"hasPreviousPage": more, "startCursor": f"c-{found['ref']}" if more else None}
        return node | {"comments": {"pageInfo": info, "nodes": nodes[-triage.THREAD_WINDOW :]}}

    def __call__(self, query: str, variables: dict[str, Any]) -> dict[str, Any]:
        asked = OLDER.search(query)
        if asked is None:
            return super().__call__(query, variables)
        self.calls.append((query, variables))
        ref = f"{variables['owner']}/{variables['name']}#{asked[1]}"
        assert asked[2] == f"c-{ref}"
        nodes = self.threads[ref][: -triage.THREAD_WINDOW]
        assert len(nodes) <= triage.THREAD_PAGE
        return older_answer({"pageInfo": {"hasPreviousPage": False, "startCursor": "c0"}, "nodes": nodes})

    def older_reads(self) -> int:
        return sum(1 for query, _ in self.calls if OLDER.search(query))


def long_thread(forge: LongForge) -> None:
    """o/r#5 held on o/r#4 by the App's waits-on comment, buried under THREAD_WINDOW+1 of eve's"""
    forge.add("o/r#5", "Needs the parser.", labels=(waits.TEXT_WAIT,))
    forge.add("o/r#4")
    forge.wait("o/r#5", "o/r#4")
    for n in range(triage.THREAD_WINDOW + 1):
        forge.said("o/r#5", f"+1 ({n})", login="eve", association="OWNER")


def test_3041_s160_23_chains_show_reads_a_long_thread_back(ch: ModuleType, capsys: pytest.CaptureFixture[str]) -> None:
    forge = LongForge(ch)
    long_thread(forge)
    chains_out.main(["show", "o/r#5", "--json", "--bot-login", "shipmill[bot]"], run=forge, contents=lambda _repo: None)
    rows = {row["ref"]: row for row in json.loads(capsys.readouterr().out)["rows"]}
    assert rows["o/r#5"]["holds"] == ["o/r#4"]
    assert forge.older_reads() == 1


def test_3041_s160_23_chains_unlink_reads_a_long_thread_back(ch: ModuleType) -> None:
    forge = LongForge(ch)
    long_thread(forge)
    argv = ["unlink", "o/r#5", "--blocked-by", "o/r#4", "--bot-login", "shipmill[bot]"]
    assert ch.main(argv, **waits.writers(forge)) == 0
    assert forge.writes() == ["delete", "comment", "-text-wait"]  # the buried waits-on comment found
    assert len(forge.threads["o/r#5"]) == triage.THREAD_WINDOW + 1
    assert forge.older_reads() >= 1
