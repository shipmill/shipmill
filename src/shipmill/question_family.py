"""The question family's markers in one place, as every reader reads them (#2960, spec 160 part 3):
a needs-decision question, a relay shipmill refused, a decided comment and a withdrawn question,
each a marker of `model.MARKS` read through `marker_text.opening`, and a relay's first line and its
`Note:` line, and the agent marker, which part 3b-2c moves to the grammar.

A marker counts only among the pairs that open a text carrying the agent marker (D-62): the
opening pair says what the text is, so a pair a comment quotes further down, in a fence or not,
makes it no question, decided comment or withdrawal. A person's text holds none. A
malformed line is no marker. Whether the App or a trusted person wrote the text stays each
reader's own check, as it is today.

The writers render the same kinds through `marker_text.render`: `asking.ask_body`,
`asking.decided_body`, `asking.verdict_body` and `decision_label`'s withdrawn comment.
"""

import datetime as dt
import re
from dataclasses import dataclass

from shipmill import agent_marker, marker_text, model
from shipmill.errors import ReleaseError
from shipmill.model import KeyType, Marker, Token

QUESTION_KIND = "needs-decision"
REFUSED_KIND = "relay-refused"
DECIDED_KIND = "decided"
WITHDRAWN_KIND = "withdrawn"
KINDS = (QUESTION_KIND, REFUSED_KIND, DECIDED_KIND, WITHDRAWN_KIND)

# The family's kinds hold no item ref, so no repo shows in their pairs or their values; the codec
# asks for one all the same, and the family's writers and readers give it this one
REPO = "shipmill/shipmill"

for _kind in KINDS:
    _refs = [key.name for key in model.MARKS[_kind].keys if key.type is KeyType.REF]
    if _refs:
        raise ReleaseError(
            f"question_family reads {_kind} against a placeholder repo, and the registry gives it the ref keys "
            f"{', '.join(_refs)}: read it against the item's repo"
        )


def _opening(body: str) -> list[Marker]:
    """The markers of the pairs that open body, in order, malformed lines left out"""
    return [m for m in marker_text.opening(body, REPO) if isinstance(m, Marker)]


def _first(body: str, kind: str) -> Marker | None:
    """The marker of the pair that opens body when it is of kind; None otherwise"""
    found = _opening(body)
    return found[0] if found and found[0].kind == kind else None


def _word(marker: Marker | None, key: str) -> str | None:
    """A token key's text, or None when the marker or the key is absent"""
    value = None if marker is None else marker.values.get(key)
    if value is None:
        return None
    if not isinstance(value, Token):
        raise ReleaseError(f"{marker.kind if marker else '?'}'s key {key} holds no token: {value!r}")
    return value.text


def pair(kind: str, **keys: object) -> str:
    """The visible line and the marker line of a family marker, as its writers put them in a
    body: `marker_text.render` over `Marker.of`"""
    if kind not in KINDS:
        raise ReleaseError(f"{kind!r} is no kind of the question family")
    visible, line = marker_text.render(Marker.of(kind, REPO, **keys))
    return f"{visible}\n{line}"


# -- the question --------------------------------------------------------------------------------


def question(body: str) -> Marker | None:
    """A comment's needs-decision marker, the pair that opens it; None for no question"""
    return _first(body, QUESTION_KIND)


def is_question(body: str) -> bool:
    """Whether a comment is a needs-decision question: the needs-decision pair opens it"""
    return question(body) is not None


def zone(body: str) -> str | None:
    """The zone a question names; None for no question or one with no zone"""
    return _word(question(body), "zone")


def head(body: str) -> str | None:
    """The full head a question on a pull request names; None without one"""
    return _word(question(body), "head")


def recheck(body: str) -> str | None:
    """The goal or non-goal a question rechecks (spec 111); None without one"""
    return _word(question(body), "recheck")


def stated_answer(body: str) -> str | None:
    """The option a question states it was answered with, recommended or other (written by the
    migration alone, spec 160 section 4); None without one"""
    return _word(question(body), "answer")


def refused(body: str) -> str | None:
    """Why a re-asked question says the relay before it wasn't counted, format or zone; None
    without a relay-refused marker among the pairs that open a question"""
    found = _opening(body)
    if not found or found[0].kind != QUESTION_KIND:
        return None
    refusals = [m for m in found[1:] if m.kind == REFUSED_KIND]
    return _word(refusals[0], "reason") if refusals else None


# -- the decided comment -------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Decided:
    """A decided comment's marker (spec 030): its zone, when its veto window ends, and the pull
    request's head it names (spec 067)"""

    zone: str
    until: dt.datetime
    head: str | None


def decided(body: str) -> Decided | None:
    """A comment's decided marker, the pair that opens it; None for no decided comment"""
    found = _first(body, DECIDED_KIND)
    if found is None:
        return None
    zone_, until = _word(found, "zone"), found.values["until"]
    if zone_ is None or not isinstance(until, dt.datetime):
        raise ReleaseError(f"a decided marker holds a zone and a time, got {dict(found.values)!r}")
    return Decided(zone_, until, _word(found, "head"))


def is_decided(body: str) -> bool:
    """Whether a comment is a decided comment: the decided pair opens it"""
    return decided(body) is not None


# -- the withdrawn question ----------------------------------------------------------------------


def withdrawn(body: str) -> bool:
    """Whether a comment takes a question back (D-182): the withdrawn pair opens it"""
    return _first(body, WITHDRAWN_KIND) is not None


# -- the relay (spec 160 part 3b-2c) -------------------------------------------------------------


def first_line(body: str) -> str:
    """A comment's first line, past any leading blank lines, stripped: where a relay and the
    markers spec 160 has not moved yet stand"""
    return body.lstrip().split("\n", 1)[0].strip()


# a relay's first line (needs-decision.md, Answered in the session), the login bare or in a code
# span (D-61): model.DECISION_BY, its groups 1 and 2
DECISION_BY = re.compile(model.DECISION_BY)
# the same, its groups named `bare` and `span` (credit.py)
DECISION_BY_NAMED = re.compile(
    r"Decision by (?:@(?P<bare>" + model.MENTIONED + r")(?=$|\s|[,;:)]|[.!?](?:\s|$))"
    r"|`@(?P<span>" + model.LOGIN.pattern + r")`(?![\w`-]))"
)
NOTE_START = "note:"  # a relay's line starting `Note:`, in any case, ends what is read (D-93)

# -- the agent marker ----------------------------------------------------------------------------

# spec 050's agent marker, any attributes after a space, matched against a stripped line
AGENT_LINE = agent_marker.LINE
