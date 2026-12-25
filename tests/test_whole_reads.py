"""`forge.whole_reads`: the one pager and the one rule for an answer with errors (#3496)"""

import re
from typing import Any

import pytest

from shipmill.domain.errors import ShipmillError
from shipmill.forge.whole_reads import NO_ACCESS, gone_only, settled, to_end

ALIAS = re.compile(r"r[0-9]+").fullmatch


def forward(nodes: list[int], cursor: str | None) -> dict[str, Any]:
    return {"nodes": nodes, "pageInfo": {"hasNextPage": cursor is not None, "endCursor": cursor}}


def backward(nodes: list[int], cursor: str | None) -> dict[str, Any]:
    return {"nodes": nodes, "pageInfo": {"hasPreviousPage": cursor is not None, "startCursor": cursor}}


def test_3496_a_connection_is_read_to_its_end_in_its_order() -> None:
    pages = {"a": forward([3, 4], "b"), "b": forward([5], None)}
    assert to_end(forward([1, 2], "a"), pages.__getitem__, "items") == [1, 2, 3, 4, 5]
    older = {"a": backward([2, 3], "b"), "b": backward([1], None)}
    assert to_end(backward([4, 5], "a"), older.__getitem__, "items", back=True) == [1, 2, 3, 4, 5]


def test_3496_a_caller_that_has_enough_leaves_the_rest_unread() -> None:
    pages = {"a": backward([2, 3], "b")}
    found = to_end(backward([4, 5], "a"), pages.__getitem__, "items", back=True, enough=lambda page: 3 in page)
    assert found == [2, 3, 4, 5]


@pytest.mark.parametrize("cursor", [None, "", "a"], ids=["none", "empty", "the same again"])
def test_3496_a_cursor_that_doesnt_move_on_fails_the_read(cursor: str | None) -> None:
    stuck = {"nodes": [], "pageInfo": {"hasNextPage": True, "endCursor": cursor}}
    with pytest.raises(ShipmillError, match="more items, but the page cursor did not advance"):
        to_end(forward([1], "a"), lambda _cursor: stuck, "items")


@pytest.mark.parametrize("page", [None, {"nodes": []}, {"nodes": None, "pageInfo": {"hasNextPage": False}}])
def test_3496_a_page_of_another_shape_fails_the_read(page: object) -> None:
    with pytest.raises(ShipmillError, match="no page of items"):
        to_end(forward([1], "a"), lambda _cursor: page, "items")


def error(kind: str, *path: str) -> dict[str, Any]:
    return {"type": kind, "path": list(path), "message": "No."}


def test_3496_an_item_github_cant_find_is_gone_and_any_other_error_fails() -> None:
    data = {"r0": None, "r1": {"state": "OPEN"}}
    assert settled({"data": data, "errors": [error("NOT_FOUND", "r0")]}, ALIAS, "the items") == data
    for found in (error("SERVICE_UNAVAILABLE", "r0"), error("NOT_FOUND", "r0", "author"), error("NOT_FOUND"), "No."):
        with pytest.raises(ShipmillError, match="the items can't be read"):
            settled({"data": data, "errors": [error("NOT_FOUND", "r0"), found]}, ALIAS, "the items")
    with pytest.raises(ShipmillError, match="GitHub answered no data"):
        settled({"data": None}, ALIAS, "the items")


def test_3496_no_access_is_gone_only_where_the_caller_says_so() -> None:
    answer = {"data": {"r0": None}, "errors": [error("FORBIDDEN", "r0")]}
    assert settled(answer, ALIAS, "the items", NO_ACCESS) == {"r0": None}
    with pytest.raises(ShipmillError, match="FORBIDDEN"):
        settled(answer, ALIAS, "the items")


def test_3496_an_answer_with_no_errors_has_none_gone() -> None:
    assert gone_only({"errors": [error("NOT_FOUND", "repository", "r9")]}, ALIAS, ("repository",))
    assert not gone_only({"errors": [error("NOT_FOUND", "r9")]}, ALIAS, ("repository",))
    assert not gone_only({"data": {}}, ALIAS) and not gone_only({"errors": []}, ALIAS) and not gone_only(None, ALIAS)
