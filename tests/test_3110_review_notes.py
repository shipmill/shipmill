"""#3110: #3094's review notes. F-1 and F-2, on `shipmill link`, are held in `test_s171_link.py`.
F-3: waits_on stops paging once the newest window holds the bot's waits-on pair. F-4: the pool
reads a small first page of an issue's comments and pages back only a longer thread"""

from __future__ import annotations

import re
from collections.abc import Mapping
from typing import Any

from shipmill.domain.reference import ItemRef
from shipmill.forge import pool_reads
from shipmill.forge.change_check import waits_on

from . import pool_world as pools
from . import threads
from .test_s160_long_threads import own_comment
from .test_s160_slim_model import noise, older_answer

# -- F-3: waits_on reads older comments only when the newest window has no pair


def test_3110_f3_waits_on_stops_at_the_newest_window_when_it_holds_the_pair() -> None:
    queries: list[str] = []
    newest = {
        "pageInfo": {"hasPreviousPage": True, "startCursor": "c2"},
        "nodes": [*noise(3), own_comment(threads.waits_on("o/r#12", "the schema", repo="o/r")), *noise(2)],
    }
    older = {"pageInfo": {"hasPreviousPage": False, "startCursor": "c1"}, "nodes": []}

    def graphql(query: str, variables: Mapping[str, str]) -> dict[str, Any]:
        queries.append(query)
        if 'before: "c2"' in query:
            return older_answer(older)
        return {"data": {"repository": {"i7": {"comments": newest}}}}

    assert waits_on("o/r", [7], "shipmill-o[bot]", graphql) == {7: ItemRef("o/r", 12)}
    assert len(queries) == 1  # the pair in the newest window: no older page read


def test_3110_f3_the_newest_pair_wins_over_an_older_pages() -> None:
    queries: list[str] = []
    newest = {
        "pageInfo": {"hasPreviousPage": True, "startCursor": "c2"},
        "nodes": [own_comment(threads.waits_on("o/r#12", "the schema", repo="o/r")), *noise(2)],
    }
    older = {
        "pageInfo": {"hasPreviousPage": False, "startCursor": "c1"},
        "nodes": [own_comment(threads.waits_on("o/r#9", "the old one", repo="o/r"))],
    }

    def graphql(query: str, variables: Mapping[str, str]) -> dict[str, Any]:
        queries.append(query)
        if 'before: "c2"' in query:
            return older_answer(older)
        return {"data": {"repository": {"i7": {"comments": newest}}}}

    assert waits_on("o/r", [7], "shipmill-o[bot]", graphql) == {7: ItemRef("o/r", 12)}
    assert len(queries) == 1


def test_3110_f3_waits_on_pages_back_when_the_newest_window_has_no_pair() -> None:
    queries: list[str] = []
    newest = {"pageInfo": {"hasPreviousPage": True, "startCursor": "c2"}, "nodes": noise(5)}
    older = {
        "pageInfo": {"hasPreviousPage": False, "startCursor": "c1"},
        "nodes": [own_comment(threads.waits_on("o/r#9", "the old one", repo="o/r"))],
    }

    def graphql(query: str, variables: Mapping[str, str]) -> dict[str, Any]:
        queries.append(query)
        if 'before: "c2"' in query:
            return older_answer(older)
        return {"data": {"repository": {"i7": {"comments": newest}}}}

    assert waits_on("o/r", [7], "shipmill-o[bot]", graphql) == {7: ItemRef("o/r", 9)}
    assert len(queries) == 2


# -- F-4: the pool's first comment page is small, a longer thread paged back whole

LAST = re.compile(r"comments\(last: (\d+)\)")
BEFORE = re.compile(r'issueOrPullRequest\(number: (\d+)\) .*comments\(last: (\d+), before: "c(\d+)-(\d+)"\)')


def test_3110_f4_the_pool_reads_a_small_first_page_and_pages_a_long_thread_back() -> None:
    threads = {4: noise(25), 5: noise(4)}  # #4 longer than the first page, #5 within it
    queries: list[str] = []

    def window(number: int, end: int, size: int) -> dict[str, Any]:
        start = max(0, end - size)
        info = {"hasPreviousPage": start > 0, "startCursor": f"c{number}-{start}"}
        return {"pageInfo": info, "nodes": threads[number][start:end]}

    def graphql(query: str, variables: Mapping[str, str]) -> dict[str, Any]:
        queries.append(query)
        older = BEFORE.search(query)
        if older is not None:
            number, size, end = int(older[1]), int(older[2]), int(older[4])
            return older_answer(window(number, end, size))
        if "issues(" in query:
            size = int(LAST.findall(query)[0])
            nodes = [{**pools.gnode(n), "comments": window(n, len(threads[n]), size)} for n in sorted(threads)]
            page = {"pageInfo": {"hasNextPage": False, "endCursor": None}, "nodes": nodes}
            return {"data": {"repository": {"issues": page}}}
        page = {"pageInfo": {"hasNextPage": False, "endCursor": None}, "nodes": []}
        return {"data": {"repository": {"pullRequests": page}}}

    assert "comments(last: 10)" in pool_reads.ISSUE_FIELDS
    found, cut = pool_reads.read_full(pools.REPO, graphql)
    assert not cut
    read = {i.ref.number: [c.body for c in i.comments] for i in found}
    assert read == {n: [c["body"] for c in thread] for n, thread in threads.items()}  # no comment lost
    older = [q for q in queries if BEFORE.search(q)]
    assert len(older) == 1 and "number: 4)" in older[0]  # #4 alone paged back, in one page
    assert len(queries) == 3  # the issues, the pull requests, #4's older page
