"""Spec 104 (#1982): a waiter's title as the walk's waiters carry it, cut and cleaned, and a
triage_state.py row's title of another type fails the read. `status --item`'s `blocks:` and
`queue --json`, which printed it, were dropped in #3048 (see D-205)"""

import json

import pytest

from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.item_status import parse_issues
from shipmill.domain.items.item_links import TITLE_LIMIT, title_of

LONG = "Deploy the ledger reader " + "and its migration " * 6  # past TITLE_LIMIT


def test_s104_7_a_title_is_cut_at_80_characters_with_its_control_characters_dropped() -> None:
    assert title_of("Ship the \x1b[31mreader\x9b0m\x07 now") == "Ship the [31mreader 0m now"
    assert TITLE_LIMIT == 80 and title_of("x" * 81) == "x" * 79 + "…"
    assert title_of(LONG) == LONG[: TITLE_LIMIT - 1].rstrip() + "…"  # no space before the ellipsis
    assert title_of("x" * 80) == "x" * 80  # 80 characters, not bytes: kept whole
    assert title_of("é" * 80) == "é" * 80
    assert title_of(None) is None and title_of(" \x1b\n ") is None


def test_s104_7_a_title_of_another_type_fails_the_read() -> None:
    line = {"number": 4, "state": "NEW", "title": ["t"], "note": ""}
    with pytest.raises(ShipmillError, match="title"):
        parse_issues(json.dumps(line))
    assert parse_issues(json.dumps(line | {"title": "t"}))[0].title == "t"
