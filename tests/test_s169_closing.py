"""Spec 169 (S-169-11): `domain.items.closing`, the one reader of closing keywords, in D-79's three
readings, each held to the reader it replaces on the same texts. The texts the two read
differently are the `changed` tests, listed in docs/v2-cases/text-readers.md. Each comparison goes
with the old reader it names"""

import itertools
import re

import pytest

from shipmill.domain.items import closed_rules
from shipmill.domain.items.closing import commit_closes, line_closes, title_closes
from shipmill.domain.reference import ItemRef

E18 = "9" * 18
HOME = "home/repo"


# `script shipped`'s trailer before spec 169's slice 9
OLD_TRAILER = re.compile(
    r"^\s*(?:[-*]\s*)?(?:close[sd]?|fix(?:e[sd])?|resolve[sd]?):?\s+#(\d+)\b", re.IGNORECASE | re.MULTILINE
)
# the triage read's title reading before spec 169, which `state/triage.py` kept until #3585
OLD_TITLE = re.compile(r"\b(?:close[sd]?|fix(?:e[sd])?|resolve[sd]?):?\s+#(\d+)\b", re.IGNORECASE)
OLD_CODE_SPAN = re.compile(r"`+[^`]*`+")


def old_line(text: str) -> set[int]:
    return {int(n) for n in OLD_TRAILER.findall(text)}


def old_title(text: str) -> set[int]:
    return {int(n) for n in OLD_TITLE.findall(OLD_CODE_SPAN.sub("", text))}


def new_commit(text: str) -> list[tuple[str | None, int]]:
    """The references as the old reader gives them: no repo for a plain `#N`"""
    return [(None if ref.repo == HOME else ref.repo, ref.number) for ref in commit_closes(text, HOME)]


@pytest.mark.parametrize(
    ("text", "commit", "line", "title"),
    [
        ("Fixes #9", [(None, 9)], {9}, {9}),
        ("- closes: #9", [(None, 9)], {9}, {9}),
        ("A parser fix\n\nResolved #9\n* fixed #12", [(None, 9), (None, 12)], {9, 12}, {9, 12}),
        # mid-line: what GitHub closes by, and no fix to state triage or script shipped
        ("Trim the parser and fixes #9", [(None, 9)], set(), {9}),
        # quoted in backticks: GitHub closes by it all the same (D-79)
        ("Quote `fixes #9` in the docs", [(None, 9)], set(), set()),
        ("`fixes #9`", [(None, 9)], set(), set()),
        ("```\nfixes #9\n```", [(None, 9)], {9}, set()),
        # the three reference forms, which the commit reading alone takes
        ("Fixes o/r.x#9", [("o/r.x", 9)], set(), set()),
        ("Fixes https://github.com/o/r/issues/9", [("o/r", 9)], set(), set()),
        ("Fixes https://github.com/o/r/pull/9", [], set(), set()),
        # no keyword, no whole word, no whole number
        ("Part of #9", [], set(), set()),
        ("prefix #9", [], set(), set()),
        ("Fixes #9x", [], set(), set()),
        ("Fixes#9", [], set(), set()),
        # a number
        ("Fixes #0", [], set(), set()),
        ("Fixes o/r#0 and fixes https://github.com/o/r/issues/0", [], set(), set()),
        ("Fixes #000", [], set(), set()),
        ("Fixes #09", [(None, 9)], {9}, {9}),
        (f"Fixes #{E18}", [(None, int(E18))], {int(E18)}, {int(E18)}),
        (f"Fixes #{E18}9", [], set(), set()),
        ("", [], set(), set()),
    ],
)
def test_s169_11_each_reading_of_a_text(
    text: str, commit: list[tuple[str | None, int]], line: set[int], title: set[int]
) -> None:
    """S-169-11: a commit message as GitHub closes by it, the same by a line's start with `#N`
    alone, and a title outside code with `#N` alone; none takes `#0`"""
    assert new_commit(text) == commit
    assert line_closes(text) == line
    assert title_closes(text) == title


def test_s169_11_a_commit_names_each_issue_in_order_and_as_often_as_written() -> None:
    found = commit_closes("Fixes #9, fixes o/r#8, and fixes #9", HOME)
    assert found == (ItemRef(HOME, 9), ItemRef("o/r", 8), ItemRef(HOME, 9))


PARTS = ("Fixes", "closed:", "prefix", " ", "\n", "- ", "`", "#9", "#09", "#12x", "o/r#9", "\r", "and ")


def test_s169_11_the_readings_are_todays_on_the_same_texts() -> None:
    """S-169-11, D-79: over every text of up to four of these parts, and each after a keyword, the
    line and the title reading are `script shipped`'s trailer and `title_closes`. The merge gate's own
    commit reading was held to `commit_closes` here until spec 171's slice 5 deleted it"""
    for size in range(1, 5):
        for parts in itertools.product(PARTS, repeat=size):
            for text in ("".join(parts), "Fixes" + "".join(parts)):
                assert line_closes(text) == old_line(text), text
                assert title_closes(text) == old_title(text), text


@pytest.mark.parametrize("text", ["Fixes #0", "Fixes #00"])
def test_s169_11_changed_zero_names_nothing(text: str) -> None:
    """A changed case: today's three read issue 0, which no repo has"""
    assert (old_line(text), old_title(text)) == ({0}, {0})
    assert (new_commit(text), line_closes(text), title_closes(text)) == ([], frozenset(), frozenset())


@pytest.mark.parametrize("digits", [f"{E18}9", "0" * 18 + "9", "\u0663"])
def test_s169_11_changed_a_number_off_the_grammar_names_nothing(digits: str) -> None:
    """A changed case: the line and the title reading take a number past 18 digits, or one in
    another script's digits, which the gate's never did"""
    text = f"Fixes #{digits}"
    assert new_commit(text) == []
    assert old_line(text) == old_title(text) == {int(digits)}
    assert line_closes(text) == title_closes(text) == frozenset()


def test_s169_11_changed_a_number_int_refuses_no_longer_raises() -> None:
    """A changed case: past Python's 4,300 digits today's title and line readings raise"""
    text = f"Fixes #{'9' * 5000}"
    with pytest.raises(ValueError, match="4300 digits"):
        old_title(text)
    with pytest.raises(ValueError, match="4300 digits"):
        old_line(text)
    assert (new_commit(text), line_closes(text), title_closes(text)) == ([], frozenset(), frozenset())


def suspect(message: str) -> bool:
    """Whether `state triage` reads issue 9, closed by a commit with this message and no pull
    request, as a suspect close"""
    closer = {"__typename": "Commit", "message": message, "abbreviatedOid": "abc1234"}
    events = [{"createdAt": "2026-12-01T00:00:00Z", "closer": closer}]
    issue = {
        "number": 9,
        "body": "",
        "author": {"__typename": "User", "login": "amy"},
        "authorAssociation": "NONE",
        "stateReason": "COMPLETED",
        "labels": {"nodes": []},
        "comments": {"nodes": []},
        "timelineItems": {"nodes": events},
        "refs": {"nodes": []},
    }
    found = closed_rules.classify_closed(issue, "shipmill-hold")
    return found is not None and found[0] == "SUSPECT_CLOSE"


@pytest.mark.parametrize(
    "message",
    ["Fixes #9", "x\n\n- closes: #9", "A fix, fixes #9", "`fixes #9`", "Fixes o/r#9", "Fixes #90", "Fixes #0"],
)
def test_s169_11_state_triage_takes_the_line_reading(message: str) -> None:
    """S-169-11: an issue its closing commit names by the line reading is no suspect close, as today"""
    assert suspect(message) is (9 not in line_closes(message))


def test_s169_11_changed_a_leading_zero_for_state_triage() -> None:
    """A changed case: `state triage` looked for `#9` as written, so `Fixes #09` was no closer to it"""
    assert not suspect("Fixes #09")
    assert old_line("Fixes #09") == line_closes("Fixes #09") == {9}
