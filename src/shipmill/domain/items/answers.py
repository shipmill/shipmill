"""The one rule for whether a needs-decision question is answered (spec 171 section 2, S-171-46).

An item's comments, whichever read gave them, become `Turn`s: what each one says that the rule
reads. `answer` gives the newest answer to a question and whether it counts, `settled` whether the
question takes no other, and `standing`, `open_question` and `left_relay` what a reader of the open
question asks beside it. The triage read, `items show` and `state upstream` make their turns in
`item_rules`, the merge gate's readers in `domain.measures.thread_answers`. Whether an answer covers
a pull request's judged head stays the merge gate's own check, and when the `needs-decision` label
may come off stays `ops.label_move`'s.
"""

import hashlib
from collections.abc import Container, Iterator, Sequence
from dataclasses import dataclass

from shipmill.domain.items import readings
from shipmill.domain.marks import codec, question_family
from shipmill.domain.marks.codec import CommentRef, Marker

OTHER_QUESTION = "it names another question"
NO_MAINTAINER = "it names no maintainer"
ASKED_FOR = "Asked for:"  # a question's line naming an ask the gate holds the pull request on

type Maintainers = Container[str] | None
"""The maintainer's logins, lowercased; None where the run knows none (`answerers`), so whom a relay
names can't be checked and the App's word is taken (`decision answer` refuses any other `--by`)"""


def answerers(logins: frozenset[str] | None) -> Maintainers:
    """The logins a read was given as whom a relay may name: None without the roles, and where the
    maintainer role lists a team alone, whose members a read doesn't know"""
    return logins or None


@dataclass(frozen=True, slots=True)
class Turn:
    """A comment as the rule reads it: who wrote it, its databaseId (None where the read gave none),
    and at most one of these: a trusted author's question (``question``, its marker; ``own`` whether
    shipmill wrote it, D-62; ``asks``, its `Asked for:` lines, None where the read holds no text), a
    trusted author's withdrawn marker (``withdraws``), the App's relay (``relay``), or a trusted
    person's reading that answers a question (``reading``). A comment that is none of them says
    nothing about a question"""

    who: str
    id: int | None = None
    question: Marker | None = None
    own: bool = False
    app: bool = False
    asks: tuple[str, ...] | None = ()
    withdraws: bool = False
    relay: question_family.Relay | None = None
    reading: Marker | None = None


@dataclass(frozen=True, slots=True)
class Reply:
    """An answer to a question: its place among the turns, who answered, the option taken ("" for
    the person's own answer, a relay not counted, or none), why its marker says it isn't counted
    (`refused=`, D-228), and whether the App relayed it"""

    at: int
    who: str
    option: str
    refused: str | None = None
    relayed: bool = False

    @property
    def counts(self) -> bool:
        return self.refused is None


def opening(body: str) -> Marker | None:
    """The marker of the pair that opens a comment, whatever its kind; None when no pair does or the
    first is malformed"""
    first = next(iter(codec.opening(body, question_family.REPO)), None)
    return first if isinstance(first, Marker) else None


def asked_for(question: str) -> tuple[str, ...]:
    """The asks a question names on its `Asked for: <ask>` lines (needs-decision.md, Asking), each once"""
    lines = (line.strip() for line in question.splitlines())
    return tuple(dict.fromkeys(line[len(ASKED_FOR) :].strip() for line in lines if line.startswith(ASKED_FOR)))


def ask_hashes(question: str) -> tuple[str, ...]:
    """A hash of each ask a question names (`asked_for`), which every reader compares (`repeats`): the
    item cache holds no text (D-197, S-158-2), and a hash says whether two questions name one ask"""
    return tuple(hashlib.sha256(ask.encode()).hexdigest() for ask in asked_for(question))


def skipped(relay: question_family.Relay, question: int | None, maintainers: Maintainers) -> str | None:
    """Why a relay is no answer to the question whose comment is ``question``, so it leaves an earlier
    answer standing: it names another question (D-231) or someone who is no maintainer (D-228); None
    when it is one, a refused relay of a maintainer's too"""
    if question is not None and relay.question is not None and relay.question != question:
        return OTHER_QUESTION
    # asked last: the merge gate's maintainers may read a permission from GitHub (spec 055)
    if maintainers is not None and relay.by.lower() not in maintainers:
        return NO_MAINTAINER
    return None


def replies(
    turns: Sequence[Turn], start: int, question: int | None, maintainers: Maintainers = None
) -> Iterator[Reply]:
    """The answers among the turns from ``start`` on, oldest first, up to a newer question, to the one
    whose comment is ``question`` (None where the read gave no id: any answer is then its)"""
    for at in range(start, len(turns)):
        turn = turns[at]
        if turn.question is not None:
            return
        if turn.relay is not None:
            if skipped(turn.relay, question, maintainers) is None:
                given, refused = turn.relay, turn.relay.refused
                option = "" if refused is not None or given.option is None else str(given.option)
                yield Reply(at, given.by, option, refused, relayed=True)
        elif turn.reading is not None:
            named = turn.reading.values.get("question")
            if question is not None and isinstance(named, CommentRef) and named.id != question:
                continue
            taken = readings.option(turn.reading)
            if taken is not None:
                yield Reply(at, turn.who, taken)


def newest(turns: Sequence[Turn], asked: int, maintainers: Maintainers = None) -> Reply | None:
    """The newest answer after the question at ``asked``, counted or not; None while there is none"""
    found = None
    for reply in replies(turns, asked + 1, turns[asked].id, maintainers):
        found = reply
    return found


def takes(option: str) -> bool:
    """Spec 160 section 4: whether an answer takes the question's recommended option:
    `shipmill decision ask` writes that one first (S-055-19), so option 1 is it, and "" takes none"""
    return option == "1"


def repeats(newer: Turn, older: Turn) -> bool:
    """D-182: whether a question asks again what an older one asked: the same zone, and either each
    ask the newer names is one the older names too, or the newer names none and both name one head.
    A question naming no ask and no head is never a repeat, since a zone holds many asks, nor is one
    whose asks weren't read"""
    if newer.question is None or older.question is None or newer.asks is None or older.asks is None:
        return False
    zone, head = (newer.question.values.get(key) for key in ("zone", "head"))
    if zone is None or zone != older.question.values.get("zone"):
        return False
    if newer.asks:
        return set(newer.asks) <= set(older.asks)
    return head is not None and head == older.question.values.get("head")


def before(turns: Sequence[Turn], asked: int, maintainers: Maintainers = None) -> tuple[int, Reply] | None:
    """D-182 (#2737): for a question of shipmill's own nobody answered, the newest earlier question
    it repeats that has an answer, and that answer, when it counts and takes the recommended option.
    The look stops at the first question it doesn't repeat, whose answer is that question's, and at
    the first repeat with an answer, so the maintainer's newest answer to the ask decides"""
    if not turns[asked].own:
        return None  # its asks are shipmill's words only on shipmill's own question
    for at in range(asked - 1, -1, -1):
        if not turns[at].own:
            continue
        if not repeats(turns[asked], turns[at]):
            return None
        found = newest(turns, at, maintainers)
        if found is not None:
            return (at, found) if found.counts and takes(found.option) else None
    return None


def answer(turns: Sequence[Turn], asked: int, maintainers: Maintainers = None) -> Reply | None:
    """S-171-46: the answer that settles the question at ``asked``, or None while it is open. The
    newest answer to it decides, and one that isn't counted leaves it open whatever came earlier;
    with none, the answer to an earlier question it repeats (`before`)"""
    found = newest(turns, asked, maintainers)
    if found is not None:
        return found if found.counts else None
    earlier = before(turns, asked, maintainers)
    return None if earlier is None else earlier[1]


def settled(turns: Sequence[Turn], asked: int, maintainers: Maintainers = None) -> bool:
    """Whether the question at ``asked`` takes no answer: `answer` gives one, and one of an earlier
    question it repeats was asked at the same head, or both name none. At another head only the merge
    gate knows whether that answer covers the change, and it holds the question open where it doesn't
    (D-182), so the maintainer can still answer it"""
    if newest(turns, asked, maintainers) is not None:
        return answer(turns, asked, maintainers) is not None
    earlier = before(turns, asked, maintainers)
    return earlier is not None and _head(turns[asked]) == _head(turns[earlier[0]])


def _head(turn: Turn) -> object:
    return None if turn.question is None else turn.question.values.get("head")


def standing(turns: Sequence[Turn]) -> list[int]:
    """D-182 (#2737, #3386): the places of the turns that stand once each withdrawn question is left
    out. A withdrawn marker takes back the newest question before it still standing: that question,
    what came after it, and the marker go. A marker with no question before it takes back nothing"""
    kept: list[int] = []
    asked: list[int] = []  # the places in kept of the questions still standing
    for i, turn in enumerate(turns):
        if turn.withdraws and asked:
            del kept[asked.pop() :]
            continue
        if turn.question is not None:
            asked.append(len(kept))
        kept.append(i)
    return kept


def open_question(turns: Sequence[Turn], bot_login: str | None) -> int | None:
    """The place of an item's question, or None: the newest one, and with a --bot-login the App's,
    unless a person asked after it, so the item has none (#184)"""
    asked = next((i for i in range(len(turns) - 1, -1, -1) if turns[i].question is not None), None)
    return None if asked is None or (bot_login is not None and not turns[asked].app) else asked


def left_relay(
    turns: Sequence[Turn], asked: int, maintainers: Maintainers = None
) -> tuple[int, str, str | None] | None:
    """What a question whose label is off owes the relays after it, as the relay's place, who
    answered, and why it isn't counted (None when it is): the newest relay that answers the question,
    else, when no person answered either, the newest one skipped, so a session asks again; None
    with nothing owed"""
    given = list(replies(turns, asked + 1, turns[asked].id, maintainers))
    relays = [reply for reply in given if reply.relayed]
    if relays:
        return relays[-1].at, relays[-1].who, relays[-1].refused
    for at in range(len(turns) - 1, asked, -1):
        relay = turns[at].relay
        if relay is not None and not given:
            return at, relay.by, skipped(relay, turns[asked].id, maintainers)
    return None
