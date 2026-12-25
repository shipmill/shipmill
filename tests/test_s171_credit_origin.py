"""Spec 171 (S-171-11): the credit reads a pull request's body by `body_closes`, the fourth reading of
`domain.items.closing`, and the origin's two lines are written byte for byte as before. The texts the
old readers took differently are the `changed` tests, listed in docs/v2-cases/credit-origin.md"""

import itertools
import re

import pytest

from shipmill.domain.author import permissions
from shipmill.domain.items.closing import body_closes
from shipmill.domain.items.credit import Actor, FiledIssue, closed_by, issue_authors
from shipmill.domain.items.label import Labels
from shipmill.domain.items.origin import (
    Origin,
    OriginLines,
    SessionId,
    carries_origin,
    edited_origin,
    read_origin,
    sent_origin,
    with_origin,
    with_origin_trailers,
)

HOME = "home/repo"
UUID = "8c1f0e2a-3b4d-4e5f-9a6b-7c8d9e0f1a2b"
MARKER = "Written by shipmill.\n<!-- shipmill:agent -->"

# `credit.closed_by` before slice 3 of phase 4.2, whole
OLD_CLOSING = re.compile(
    r"^\s*(?:[-*]\s*)?(?:close[sd]?|fix(?:e[sd])?|resolve[sd]?):?[ \t]+"
    r"(?:#|(?P<repo>[A-Za-z0-9-]+/[A-Za-z0-9._-]+)#|https://github\.com/(?P<url>[A-Za-z0-9-]+/[A-Za-z0-9._-]+)/issues/)"
    r"(?P<number>[1-9][0-9]*)\b",
    re.IGNORECASE,
)


def old_closed_by(body: str, repo: str) -> list[int]:
    found: list[int] = []
    fenced = False
    for line in body.splitlines():
        if re.match(r"^[ \t]*(?:```|~~~)", line):
            fenced = not fenced
            continue
        match = None if fenced else OLD_CLOSING.match(re.sub(r"`+[^`]*`+", "", line))
        if match is None:
            continue
        named = match["repo"] or match["url"]
        number = int(match["number"])
        if (named is None or named.lower() == repo.lower()) and number not in found:
            found.append(number)
    return found


LEADS = ("", "- ", "* ", "  *  ", "-", "+ ", "1. ", "> ", "It ", "\t", "\u00a0", "``", "`x` ")
WORDS = ("Fixes", "closes:", "RESOLVED", "fix", "fixe", "prefixes", "Clo\u017fes", "Fixes :")
GAPS = (" ", "\t", "  ", "", "\u00a0")
REFERENCES = (
    "#9", "#0", "#09", "#9x", "#9.", "#\u0669", "# 9", "GH-9", "home/repo#9", "HOME/Repo#9", "other/repo#9", "o_o/r#9",
    "https://github.com/home/repo/issues/9", "https://github.com/home/repo/issues/9#issuecomment-1",
    "https://github.com/home/repo/pull/9", "http://github.com/home/repo/issues/9", "`#9`",
)  # fmt: skip


def test_s171_11_the_fourth_reading_is_the_credits_own_of_before() -> None:
    lines = ["".join(parts) for parts in itertools.product(LEADS, WORDS, GAPS, REFERENCES)]
    assert len(lines) == 8840
    for line in lines:
        assert closed_by(line, HOME) == old_closed_by(line, HOME), line
    assert {n for line in lines for n in closed_by(line, HOME)} == {9}


@pytest.mark.parametrize(
    ("body", "numbers"),
    [
        ("Fixes #9\n- closes home/repo#10\r\nResolves https://github.com/home/repo/issues/11\n* fixes #9", [9, 10, 11]),
        ("Fixes other/repo#12\nFixes #13", [13]),
        ("```\nFixes #9\n```\nFixes #10", [10]),
        ("  ~~~md\nFixes #9\n```\nFixes #10", [10]),  # any fence line ends any fence
        ("```\nFixes #9", []),  # a fence left open
        ("`Fixes #9`\n`a` Fixes #10\nFixes `#11`", [10]),
        ("Fixes #9, fixes #10", [9]),  # one a line
        ("Fixes\n#9", []),
        ("Fixes #9\x0cFixes #10\u2028Fixes #11", [9, 10, 11]),  # each a line to splitlines
        ("", []),
        ("\x00`\ud800Fixes #9", []),
    ],
)
def test_s171_11_a_body_closes_what_it_closed_before(body: str, numbers: list[int]) -> None:
    assert closed_by(body, HOME) == old_closed_by(body, HOME) == numbers


def test_s171_11_the_reading_names_each_repos_issue_once() -> None:
    found = body_closes("Fixes #9\nFixes other/repo#9\nFixes HOME/repo#9\nFixes #0", HOME)
    assert [str(ref) for ref in found] == ["home/repo#9", "other/repo#9"]


def test_s171_11_changed_a_number_past_18_digits_names_nothing() -> None:
    long = "9" * 19
    assert (closed_by(f"Fixes #{long}", HOME), old_closed_by(f"Fixes #{long}", HOME)) == ([], [int(long)])
    assert closed_by(f"Fixes #{long[1:]}", HOME) == [int(long[1:])]
    with pytest.raises(ValueError, match="4300 digits"):
        old_closed_by("Fixes #" + "9" * 4301, HOME)
    assert closed_by("Fixes #" + "9" * 4301, HOME) == []


@pytest.mark.parametrize(
    ("session", "origin", "text"),
    [
        (UUID, Origin.GATE, f"Shipmill-Session: {UUID}\nShipmill-Origin: gate"),
        (None, Origin.GATE, "Shipmill-Session: none\nShipmill-Origin: gate"),
        (UUID, Origin.STEERED, f"Shipmill-Session: {UUID}\nShipmill-Origin: steered"),
        (None, Origin.HAND, "Shipmill-Session: none\nShipmill-Origin: hand"),
        (None, Origin.UNKNOWN, "Shipmill-Session: none\nShipmill-Origin: unknown"),
    ],
)
def test_s171_11_the_origin_lines_are_written_byte_for_byte(session: str | None, origin: Origin, text: str) -> None:
    lines = OriginLines(SessionId(session), origin)
    assert with_origin("", lines) == text
    assert with_origin("Body.\n\n", lines) == f"Body.\n\n{text}"
    assert with_origin(f"Body.\n\n{MARKER}", lines) == f"Body.\n\n{text}\n\n{MARKER}"  # a body's, above the marker
    assert with_origin_trailers("", lines) == text
    assert with_origin_trailers("Body.\n", lines) == f"Body.\n\n{text}"
    credited = "Body.\n\nCo-authored-by: A <a@x>"
    assert with_origin_trailers(f"{credited}\nshipmill-origin: hand", lines) == f"{credited}\n{text}"  # a merge's
    assert read_origin(text)[0] == (None if origin is Origin.UNKNOWN else lines)


def test_s171_11_a_gates_create_gets_the_lines_and_an_edit_keeps_them() -> None:
    gate = {"SHIPMILL_GATE": "1", "SHIPMILL_SESSION": UUID}
    text = f"Shipmill-Session: {UUID}\nShipmill-Origin: gate"
    opened = f"Body.\n\n{text}\n\n{MARKER}"
    assert sent_origin("gh pr create", f"Body.\n\n{MARKER}", gate) == opened
    assert sent_origin("gh pr create", opened, gate) is None  # sent as given
    kept = edited_origin("gh pr edit", opened, "New body.")
    assert kept is not None and kept.text == text
    assert edited_origin("gh pr edit", opened, opened) is None
    assert edited_origin("gh pr edit", "Opened before spec 119", "New body.") is None


def test_s171_11_changed_a_key_with_a_folded_letter_is_no_origin_line() -> None:
    """The old reader matched the long s as an s, then raised KeyError looking its key up"""
    body = f"\u017fhipmill-Session: {UUID}"
    assert re.fullmatch(r"(Shipmill-Session):(.*)", body, re.IGNORECASE) is not None
    assert not carries_origin(body)
    assert read_origin(body)[1] == ["Shipmill-Session: missing", "Shipmill-Origin: missing"]


def test_3299_the_credit_trusts_an_author_by_write_access() -> None:
    issues = [FiledIssue(n, Actor(who, False), "NONE", Labels(), None, False) for n, who in ((1, "amy"), (2, "rita"))]
    with permissions({"amy": "write", "rita": "read"}.__getitem__):
        assert [(named.person.login, named.trusted) for named in issue_authors(issues)] == [
            ("amy", True),
            ("rita", False),
        ]
    assert not any(named.trusted for named in issue_authors(issues))  # outside a run the association alone decides
