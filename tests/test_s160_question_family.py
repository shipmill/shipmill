"""Spec 160 part 3b-2b: the question family counts only the pairs that open shipmill's own text,
so a comment quoting a question, a decided comment or a withdrawal is none of them"""

import datetime as dt
from collections.abc import Callable

import pytest

from shipmill.domain.marks import question_family
from shipmill.domain.marks.agent_marker import marked

UNTIL = dt.datetime(2027, 1, 1, tzinfo=dt.UTC)
HEAD = "a" * 40
DECIDED = question_family.pair(question_family.DECIDED_KIND, zone="accepted-spec", until=UNTIL, head=HEAD)
QUESTION = question_family.pair(question_family.QUESTION_KIND, zone="accepted-spec", to="amy", head=HEAD)
WITHDRAWN = question_family.pair(question_family.WITHDRAWN_KIND)
REFUSED = question_family.pair(question_family.REFUSED_KIND, reason="format")


def fenced(pair: str) -> str:
    """A review report that quotes a pair in a fence, as shipmill's own comment"""
    return marked(f"## Review report\n\nThe fixture reads:\n\n```\n{pair}\n```")


def quoted(pair: str) -> str:
    """A comment of shipmill's own that quotes a pair past its first line, unfenced"""
    return marked(f"About the comment above:\n{pair}")


def test_s160_8_the_opening_pairs_say_what_a_comment_is() -> None:
    assert question_family.decided(marked(f"{DECIDED}\n@amy Decided without waiting: x")) == question_family.Decided(
        "accepted-spec", UNTIL, HEAD
    )
    asked = marked(f"{QUESTION}\n{REFUSED}\nRelay not counted: format\n@amy Decision needed: x")
    assert (question_family.is_question(asked), question_family.head(asked)) == (True, HEAD)
    assert question_family.withdrawn(marked(f"{WITHDRAWN}\nNo longer needed."))


@pytest.mark.parametrize("wrap", [fenced, quoted], ids=["fenced", "past-the-first-line"])
def test_s160_8_a_quoted_decided_pair_is_no_decided_comment(wrap: Callable[[str], str]) -> None:
    body = wrap(DECIDED)
    assert question_family.decided(body) is None and not question_family.is_decided(body)


@pytest.mark.parametrize("wrap", [fenced, quoted], ids=["fenced", "past-the-first-line"])
def test_s160_8_a_quoted_question_pair_is_no_question(wrap: Callable[[str], str]) -> None:
    body = wrap(QUESTION)
    assert (
        not question_family.is_question(body)
        and question_family.head(body) is None
        and question_family.zone(body) is None
    )


@pytest.mark.parametrize("wrap", [fenced, quoted], ids=["fenced", "past-the-first-line"])
def test_s160_8_a_quoted_withdrawn_pair_takes_nothing_back(wrap: Callable[[str], str]) -> None:
    assert not question_family.withdrawn(wrap(WITHDRAWN))


@pytest.mark.parametrize(
    ("pair", "reads"),
    [
        (QUESTION, lambda body: question_family.is_question(body)),
        (DECIDED, lambda body: question_family.is_decided(body)),
        (WITHDRAWN, lambda body: question_family.withdrawn(body)),
        (question_family.relay_pair("o/r", by="amy", option=1), lambda body: question_family.is_relay(body)),
        (
            question_family.pair(question_family.NOTE_KIND, by="amy", choice="keep it"),
            lambda body: question_family.note(body) is not None,
        ),
    ],
    ids=["question", "decided", "withdrawn", "relay", "note"],
)
def test_2960_a_kind_counts_only_when_the_first_opening_pair_is_well_formed(
    pair: str, reads: Callable[[str], bool]
) -> None:
    assert reads(marked(f"{pair}\nText."))
    malformed = "Says something else.\n<!-- shipmill:needs-decision to=amy -->"  # its visible line disagrees
    assert not reads(marked(f"{malformed}\n{pair}\nText."))
