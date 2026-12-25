"""The question family's markers in one place, as every reader reads them (#2960, spec 160 part 3):
a needs-decision question, a relay shipmill refused, a decided comment, a withdrawn question, a
relay of a person's answer and a decision note, each a marker of `codec.MARKS` read through
`codec.opening`, and the agent marker.

A marker counts only among the pairs that open a text carrying the agent marker (D-62): the
opening pair says what the text is, so a pair a comment quotes further down, in a fence or not,
makes it no question, decided comment, relay or withdrawal. A person's text holds none. A
malformed line is no marker, and a text whose first opening pair is malformed is none of the
family. Whether the App or a trusted person wrote the text stays each reader's own check, as it
is today.

The writers render the same kinds through `codec.render`: `asking.ask_body`,
`asking.decided_body`, `asking.verdict_body`, `decision_label`'s withdrawn comment,
`answer.compose`, `decision_veto.compose`, `moves`' relays and `decision_note.compose`.
"""

import datetime as dt
from dataclasses import dataclass

from shipmill.domain.errors import ShipmillError
from shipmill.domain.grammar import DECISION_BY_NAMED as DECISION_BY_NAMED
from shipmill.domain.marks import agent_marker, codec
from shipmill.domain.marks.codec import MARKS, CommentRef, KeyType, Malformed, Marker, Token
from shipmill.domain.reference import GoalRef, ItemRef

QUESTION_KIND = "needs-decision"
REFUSED_KIND = "relay-refused"
DECIDED_KIND = "decided"
WITHDRAWN_KIND = "withdrawn"
NOTE_KIND = "decision-note"
KINDS = (QUESTION_KIND, REFUSED_KIND, DECIDED_KIND, WITHDRAWN_KIND, NOTE_KIND)
# The relay holds an item ref (`item`, a plan's hold), so it is read and written against the
# item's repo, never REPO
RELAY_KIND = "relay"

# The family's other kinds hold no item ref, so no repo shows in their pairs or their values; the
# codec asks for one all the same, and the family's writers and readers give it this one
REPO = "shipmill/shipmill"

for _kind in KINDS:
    _refs = [key.name for key in MARKS[_kind].keys if key.type is KeyType.REF]
    if _refs:
        raise ShipmillError(
            f"question_family reads {_kind} against a placeholder repo, and the registry gives it the ref keys "
            f"{', '.join(_refs)}: read it against the item's repo"
        )


def _opening(body: str, repo: str = REPO) -> list[Marker | Malformed]:
    """The markers of the pairs that open body, in order, a malformed line as `codec.Malformed`"""
    return list(codec.opening(body, repo))


def _first(body: str, kind: str, repo: str = REPO) -> Marker | None:
    """The marker of the pair that opens body when it is well-formed and of kind; None otherwise,
    a malformed first pair included, so a valid pair after it never counts in its place"""
    found = _opening(body, repo)
    first = found[0] if found else None
    return first if isinstance(first, Marker) and first.kind == kind else None


def _word(marker: Marker | None, key: str) -> str | None:
    """A token key's text, or None when the marker or the key is absent"""
    value = None if marker is None else marker.values.get(key)
    if value is None:
        return None
    if not isinstance(value, Token):
        raise ShipmillError(f"{marker.kind if marker else '?'}'s key {key} holds no token: {value!r}")
    return value.text


def pair(kind: str, **keys: object) -> str:
    """The visible line and the marker line of a family marker, as its writers put them in a
    body: `codec.render` over `Marker.of`"""
    if kind not in KINDS:
        raise ShipmillError(f"{kind!r} is no kind of the question family")
    visible, line = codec.render(Marker.of(kind, REPO, **keys))
    return f"{visible}\n{line}"


# -- the question --------------------------------------------------------------------------------


def opening(body: str) -> Marker | None:
    """The marker of the pair that opens a comment, whatever its kind; None when no pair does or the
    first is malformed"""
    found = _opening(body)
    return found[0] if found and isinstance(found[0], Marker) else None


ASKED_FOR = "Asked for:"
"""A question's line naming an ask the gate holds the pull request on"""


def asked_for(body: str) -> tuple[str, ...]:
    """The asks a question names on its `Asked for: <ask>` lines (needs-decision.md, Asking), each
    once; none for a comment that is no question"""
    if not is_question(body):
        return ()
    lines = (line.strip() for line in body.splitlines())
    return tuple(dict.fromkeys(line[len(ASKED_FOR) :].strip() for line in lines if line.startswith(ASKED_FOR)))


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
    """The option a question states it was answered with, recommended or other: the registry keeps
    `needs-decision answer=`, which nothing writes now (spec 160 section 4, D-199); None without one"""
    return _word(question(body), "answer")


def refused(body: str) -> str | None:
    """Why a re-asked question says the relay before it wasn't counted, format or zone; None
    without a relay-refused marker among the pairs that open a question"""
    found = _opening(body)
    if not found or not isinstance(found[0], Marker) or found[0].kind != QUESTION_KIND:
        return None
    refusals = [m for m in found[1:] if isinstance(m, Marker) and m.kind == REFUSED_KIND]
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
        raise ShipmillError(f"a decided marker holds a zone and a time, got {dict(found.values)!r}")
    return Decided(zone_, until, _word(found, "head"))


def is_decided(body: str) -> bool:
    """Whether a comment is a decided comment: the decided pair opens it"""
    return decided(body) is not None


# -- the withdrawn question ----------------------------------------------------------------------


def withdrawn(body: str) -> bool:
    """Whether a comment takes a question back (D-182): the withdrawn pair opens it"""
    return _first(body, WITHDRAWN_KIND) is not None


# -- the relay (spec 160 part 3b-2c) -------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Relay:
    """A relay's marker (spec 160 section 2, Relayed answers): who answered, the question comment
    it answers, the option taken or the person's own answer (and whether that is a veto), the
    basis, a refusal, and for a plan's, project's or opportunity's answer its word and the keys
    beside it, as the relaying command wrote them; `repo` is the repo its `item` was read in"""

    by: str
    repo: str
    question: int | None = None
    option: int | None = None
    own: bool = False
    veto: bool = False
    basis: str | None = None
    refused: str | None = None
    answer: str | None = None
    works: tuple[str, ...] = ()
    excepted: tuple[str, ...] = ()
    until: dt.date | None = None
    item: ItemRef | None = None
    release: bool = False
    reason: str | None = None
    goal: str | None = None
    new_goal: bool = False

    @property
    def line(self) -> str | None:
        """The answer line the relaying command's flags give, as `answer.plan_line`,
        `project_line` and `opportunity_line` spell it, so a reader of a person's answer line
        reads a relayed one alike: the option's number alone, `own` for the person's own answer,
        or the plan's, project's or opportunity's answer; None for a relay with none, such as a
        project move's"""
        if self.option is not None:
            return str(self.option)
        if self.own:
            return "own"
        reason = "" if self.reason is None else self.reason
        match self.answer:
            case "accept":
                if self.works:
                    return f"accept {', '.join(self.works)}"
                if self.excepted:
                    return f"accept except {', '.join(self.excepted)}"
                if self.goal is not None:
                    return f"accept {self.goal}"
                return "accept new goal" if self.new_goal else "accept"
            case "decline":
                return f"decline: {reason}" if reason else "decline"
            case "hold":
                if self.until is not None:
                    return f"hold until {self.until.isoformat()}"
                if self.item is not None:
                    return f"hold until {self.item.shown(self.repo)}"
                return "hold until release" if self.release else "hold"
            case "edit":
                return reason or None
            case "stop":
                return f"stop: {reason}" if reason else "stop"
            case None:
                return None
            case word:
                return word


def _int(marker: Marker, key: str) -> int | None:
    value = marker.values.get(key)
    if value is None:
        return None
    if isinstance(value, CommentRef):
        return value.id
    if isinstance(value, bool) or not isinstance(value, int):
        raise ShipmillError(f"{marker.kind}'s key {key} holds no number: {value!r}")
    return value


def _words(marker: Marker, key: str) -> tuple[str, ...]:
    value = marker.values.get(key)
    if value is None:
        return ()
    many = value if isinstance(value, tuple) else (value,)
    return tuple(str(one) for one in many)


def relay(body: str, repo: str) -> Relay | None:
    """A comment's relay marker, the pair that opens it, its `item` read as an item of repo (the
    item's own repo; a reader that reads no `item` may give REPO); None for no relay"""
    found = _first(body, RELAY_KIND, repo)
    return None if found is None else of_relay(found)


def of_relay(found: Marker) -> Relay:
    """What a relay marker says, its `item` read in the marker's repo: the one reading of a relay,
    whether a reader holds the comment's text (relay) or its parsed markers (S-160-25's
    plan_rule)"""
    if found.kind != RELAY_KIND:
        raise ShipmillError(f"a {found.kind} marker is no relay marker")
    repo = found.repo
    by, until, item, goal = (found.values.get(k) for k in ("by", "until", "item", "goal"))
    if not isinstance(by, Token):
        raise ShipmillError(f"a relay names a login, got {by!r}")
    return Relay(
        by.text,
        repo,
        _int(found, "question"),
        _int(found, "option"),
        found.values.get("own") is True,
        found.values.get("veto") is True,
        _word(found, "basis"),
        _word(found, "refused"),
        _word(found, "answer"),
        _words(found, "works"),
        _words(found, "except"),
        until if isinstance(until, dt.date) else None,
        item if isinstance(item, ItemRef) else None,
        found.values.get("release") is True,
        _word(found, "reason"),
        str(goal) if isinstance(goal, GoalRef) else None,
        found.values.get("new_goal") is True,
    )


def is_relay(body: str) -> bool:
    """Whether a comment is a relay: the relay pair opens it"""
    return _first(body, RELAY_KIND) is not None


def relay_pair(repo: str, **keys: object) -> str:
    """The visible line and the marker line of a relay, its `item` written as an item of repo, the
    item's own: `codec.render` over `Marker.of`"""
    visible, line = codec.render(Marker.of(RELAY_KIND, repo, **keys))
    return f"{visible}\n{line}"


# -- the decision note (spec 144, spec 160 part 3b-2c) -------------------------------------------


@dataclass(frozen=True, slots=True)
class Note:
    """A decision note's marker (S-144-3, S-160-32): who decided, the choice, and the condition
    for looking at it again, as the command was given them (None without `--until`)"""

    by: str
    choice: str
    until: str | None = None


def note(body: str) -> Note | None:
    """A comment's decision-note marker, the pair that opens it; None for no note"""
    return note_of(_first(body, NOTE_KIND))


def note_of(found: Marker | None) -> Note | None:
    """What a comment's opening decision-note marker says (`item.Remark.opening`); None for no
    note"""
    if found is None or found.kind != NOTE_KIND:
        return None
    by, choice, until = (_word(found, key) for key in ("by", "choice", "until"))
    if by is None or choice is None:
        raise ShipmillError(f"a decision note names its decider and its choice, got {dict(found.values)!r}")
    return Note(by, choice, until)


def first_line(body: str) -> str:
    """A comment's first line, past any leading blank lines, stripped: where the markers spec 160
    has not moved yet stand"""
    return body.lstrip().split("\n", 1)[0].strip()


# -- the agent marker ----------------------------------------------------------------------------

# spec 050's agent marker, any attributes after a space, matched against a stripped line
AGENT_LINE = agent_marker.LINE
