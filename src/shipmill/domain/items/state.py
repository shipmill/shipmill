"""Spec 166 section 4: an open item's state as the reader's rules give it from its facts (spec
158), a waiting item's holder (spec 141) and the prose rule (spec 160 part 2), lifted from
`model.py`, which imports each back.
"""

import datetime as dt
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from types import MappingProxyType
from typing import Protocol

from shipmill.domain import author as author_rules
from shipmill.domain.author import Author
from shipmill.domain.errors import ShipmillError
from shipmill.domain.grammar import DRAFT_LISTED, LOGIN, OPEN_LISTED, PULL_LIST, moment
from shipmill.domain.items.holder import Holder
from shipmill.domain.items.item import Item, ItemFacts, TextFacts
from shipmill.domain.items.kind import Kind
from shipmill.domain.marks.codec import READ_KIND, READ_VERSION, READINGS_KIND, Marker
from shipmill.domain.reference import ItemRef

# #3119, #3131: the triage states whose note lists the item's linked pull requests and their states
# (`#P:merged(part)`) rather than says what moves it, each with what does, `{pull}` the listed pull
# request it waits on. The list is kept for the state listing and never read as what clears the item
NOTE_LISTS: Mapping[str, str] = MappingProxyType(
    {
        "NEEDS_PR": "a pull request that closes it",
        "IN_PROGRESS": "{pull} merging",
        "AGENT_DRAFT": "{pull}, the App's draft, landing",
        "AGENT_DRAFT_HELD": "the answer on {pull}, the App's draft",
        "DONE_NOT_CLOSED": "the issue closing: a merged pull request fixes it",
    }
)


def awaited_pull(note: str) -> str | None:
    """The pull request a note that lists them waits on, as `#N`: its first open one, else the
    App's first draft that waits on a decision, else its first draft; None with none of them"""
    opened = OPEN_LISTED.search(note)
    if opened is not None:
        return f"#{opened['number']}"
    drafts = sorted(DRAFT_LISTED.finditer(note), key=lambda d: d["asks"] is None)
    return f"#{drafts[0]['number']}" if drafts else None


def cleared_by(state: str | None, note: str | None) -> str:
    """S-173-32: what clears an issue by its state and that state's note, the one rule of the walk's
    reason and `derive`: the note, unless it is empty or only lists linked pull requests; then what
    NOTE_LISTS says of the state, and nothing for a state it doesn't name"""
    if note and PULL_LIST.fullmatch(note.strip()) is None:
        return note
    said = NOTE_LISTS.get(state or "", "")
    if "{pull}" not in said:
        return said
    pull = awaited_pull(note or "")
    return "" if pull is None else said.format(pull=pull)


# #4045: what moves an issue in each state of the table when neither its walk reason nor its note
# says (`cleared_by` gives nothing): every state names its own condition, and a test over the table
# fails on a state missing here. `NO_STATE` is an issue read with no state at all
NO_STATE = "a read that gives its state"
STATE_NEEDS: Mapping[str, str] = MappingProxyType(
    {
        "MARKER_MALFORMED": "a triage pass that mends its malformed marker line",
        "UNREAD": "a triage pass that reads the trusted text no reading is bound to",
        "LEGACY": "a triage pass that writes its verdict in spec 160's markers",
        "SUSPECT_CLOSE": "a triage pass that checks how it closed",
        "VERIFY_CLOSED": "a run of its `## Check`",
        "DONE_NOT_CLOSED": NOTE_LISTS["DONE_NOT_CLOSED"],
        "DECIDED": "a triage pass that acts on the answer to its question",
        "RELAY_REFUSED": "a triage pass on its relay out of the grammar",
        "VETOED": "a triage pass on the veto of its decision",
        "OFF_MILESTONE": "a triage pass that puts it in its feature's milestone",
        "VERIFY_DUE": "a run of its `## Check`",
        "CHECK_FAILED": "a triage pass on its failed `## Check`",
        "ASSIGN_DUE": "its assignment to its role's users",
        "HANDOFF_DUE": "its hand-off to its person",
        "STALE_HANDOFF": "a new hand-off to its person",
        "NO_ASSIGNEE": "an assignee or a role",
        "UNBLOCKED": "a build: every wait of its implement verdict closed",
        "HOLD_UNLINKED": "a link that records its hold",
        "CYCLE": "a breaker of the cycle of waits it is on",
        "SPEC_REFUSED": "a triage pass on its spec pull request that closed unmerged",
        "REVISIT": "a triage pass that revisits its postponement",
        "PARKED_DUE": "a triage pass: nothing new came for parked_days",
        "DECLINE_RECHECK": "a triage pass that checks its won't fix again",
        "OPPORTUNITY_CLOSED": "a triage pass: the opportunity it was grouped into closed",
        "NEW": "its triage verdict: it waits to be triaged",
        "NEEDS_PR": NOTE_LISTS["NEEDS_PR"],
        "AGENT_DRAFT": "the App's draft that closes it landing",
        "IN_PROGRESS": "its open pull request merging",
        "AGENT_DRAFT_HELD": "the answer on the App's draft that closes it",
        "WITH_PERSON": "its person's step",
        "BLOCKED": "what it waits on closing",
        "TRIAGED": "nothing known: no read names what would move it",
        "POSTPONED": "its revisit",
        "UPSTREAM_UNOWNED": "the maintainer linking or taking its upstream report",
        "UPSTREAM": "the owning repo's fix of its upstream report",
        "NEEDS_DECISION": "the maintainer's answer",
        "PROPOSED": "the maintainer's answer to the proposal",
        "INCIDENT": "a triage pass on the incident",
        "AUTHOR_UNKNOWN": "a read that knows the App's login",
        "UNTRUSTED": "the maintainer's trust in its author",
    }
)


def state_needs(state: str | None) -> str:
    """#4045: what moves an issue in state when no note or reason says, in the state's own words;
    a state with none is a ShipmillError, never a shared fallback"""
    if state is None:
        return NO_STATE
    if state not in STATE_NEEDS:
        raise ShipmillError(f"the state {state!r} names no condition of its own")
    return STATE_NEEDS[state]


# S-141-4, S-149-2: spec 141's `waiting` holder table, the one copy. An item no tier's row names
# reads `waiting`; an issue's holder is its state row's held_by (triage_state.py's one rule, read
# through the reading), a pull request's comes from the watch row that names it
WAITING: Mapping[str, Holder] = {
    "NEEDS_DECISION": Holder.MAINTAINER,
    "UNTRUSTED": Holder.MAINTAINER,
    "PRS_PARKED WITH_PERSON": Holder.PEOPLE,  # the maintainer's when labelled theirs (D-153) and assigned them
    "PRS_PARKED TO_MERGE": Holder.MAINTAINER,
    "PRS_PARKED WAITS_ON": Holder.NOBODY,  # elsewhere when one target is another repo's
    "LAND_QUEUED": Holder.NOBODY,
    "AGENT_DRAFT_HELD": Holder.NOBODY,
    "DRAFT": Holder.PEOPLE,  # a person's draft, in no row
}


@dataclass(frozen=True, slots=True)
class PullRow:
    """S-141-4: what decides a waiting pull request's holder: the watch row that names it as the
    WAITING table keys it, None for one in no row; whether it is a person's draft; whether it is
    the maintainer's by its labels (item_text.maintainers_item: role:maintainer, or human, which
    counts as it) and assigned the maintainer (D-153); and whether a WAITS_ON target is another
    repo's"""

    row: str | None
    draft: bool = False
    maintainers: bool = False
    elsewhere: bool = False


@dataclass(frozen=True, slots=True)
class StackedRow(PullRow):
    """#4035: the PRS_PARKED WAITS_ON row of a pull request stacked on another open one of its repo, with that
    one (on), which its facts name nowhere, so a reader adds it to what the pull request waits on"""

    on: tuple[ItemRef, ...] = ()


# S-149-8: the row of a goal plan that waits on the maintainer's accept (its PLAN_STATE part PLAN_OPEN
# or PLAN_OVERDUE, S-094-17), which only the maintainer answers
PLAN_ROW = "PLAN_OPEN"


def plan_waits(answer_by: str | None) -> str:
    """S-149-8, S-160-25: what a goal plan on its PLAN_OPEN row waits on, as the walk words its
    reason after the row's name and `derive` gives it as the plan's note"""
    due = "" if answer_by is None else f", answer by {answer_by}"
    return f"waits on your accept{due}"


def waiting_holder(item: Item, held_by: Holder | None = None, pull: PullRow | None = None) -> Holder:
    """S-141-4, S-149-2: a waiting item's holder from the WAITING table: an issue's its reading's
    held_by, a pull request's its row's; a pull request in no row and no person's draft waits on
    nobody, as no row hands it. S-149-8: a goal plan on its PLAN_OPEN row waits on the maintainer"""
    if item.kind is Kind.ISSUE and item.row == PLAN_ROW:
        return Holder.MAINTAINER
    if item.kind is Kind.ISSUE:
        if held_by is None:
            raise ValueError(f"#{item.number}: a waiting issue's holder is its state's held_by")
        return held_by
    if pull is None:
        raise ValueError(f"#{item.number}: a waiting pull request's holder comes from its row")
    if pull.row is None:
        return WAITING["DRAFT"] if pull.draft else Holder.NOBODY
    if pull.row == "PRS_PARKED WITH_PERSON" and pull.maintainers:
        return Holder.MAINTAINER  # D-153
    if pull.row == "PRS_PARKED WAITS_ON" and pull.elsewhere:
        return Holder.ELSEWHERE
    if pull.row not in WAITING:
        raise ValueError(f"#{item.number}: no waiting holder for the row {pull.row!r}")
    return WAITING[pull.row]


@dataclass(frozen=True, slots=True)
class Triaged:
    """Spec 158: an open issue's reading by the triage state rule, from its facts alone: its
    state, that state's note, its row's holder (`held_by`), and the watch row and tier that
    hand it (None for a state no row hands). S-160-25: an open goal plan's reading also carries
    its answer date, YYYY-MM-DD (None for any other)"""

    state: str
    note: str | None
    held_by: Holder
    row: str | None = None
    tier: int | None = None
    answer_by: str | None = None


@dataclass(frozen=True, slots=True)
class Derivation:
    """#3430: one derivation, which its caller keeps while it reads it: the facts a reader holds,
    by ref, its clock, and each open issue's reading among them that the rules gave (`triaged`).
    An issue's start record reads its own reading and its blockers' from here, so the rules
    keep no state between calls"""

    known: Mapping[ItemRef, ItemFacts]
    now: dt.datetime
    triaged: Mapping[ItemRef, Triaged]


class Rules(Protocol):
    """S-158-21: the rules a reader derives with, its own version's: the triage state rule over
    the open issues' facts and a pull request's waiting row, each given every fact the reader
    holds and its clock, and the hand's retry. Two readers with different rules derive different
    holders from the same facts. #3430: the rules hold no state between calls; what one
    derivation gave is its caller's to keep (`Derivation`)"""

    @property
    def retry(self) -> dt.timedelta:
        """A hand's retry_hours: a hand older than this no longer holds its item"""
        ...

    def triaged(self, known: Mapping[ItemRef, ItemFacts], now: dt.datetime) -> Mapping[ItemRef, Triaged]:
        """Each open issue's reading among known, by ref, from its facts and the facts of the
        items they name"""
        ...

    def pull(self, facts: ItemFacts, known: Mapping[ItemRef, ItemFacts], now: dt.datetime) -> PullRow:
        """An open pull request's waiting row from its facts"""
        ...


# Spec 160 part 2: a person's prose is read once (D-198). The rule below gives an item UNREAD for
# a text owed a reading that has none bound to it, and MARKER_MALFORMED for a malformed line of
# shipmill's own. It reads `TextFacts`, never a text: the codec parsed each one already. Dormant
# until the third pull request wires it into the triage read (spec 160, section 8)

UNREAD = "UNREAD"
MARKER_MALFORMED = "MARKER_MALFORMED"
LEGACY = "LEGACY"  # D-199: an open item with a legacy text, until triage reads it afresh


HANDOFF_KIND = "handoff"  # spec 017: the pair that hands a person's item to its assignees
_DONE_KEYS = frozenset({"of", "edited", "v", "done"})  # what an untrusted author's reading counts for


@dataclass(frozen=True, slots=True)
class Handed:
    """Spec 017, spec 160 section 1: an issue handed to its assignees, by its newest hand-off's
    time: an assignee's comment after it is owed a reading, trusted or not (S-017-12's done
    report)"""

    people: tuple[str, ...]
    at: dt.datetime

    def __post_init__(self) -> None:
        if not isinstance(self.people, tuple) or not all(
            isinstance(p, str) and LOGIN.fullmatch(p) is not None for p in self.people
        ):
            raise ShipmillError(f"an issue's assignees are GitHub logins, got {self.people!r}")
        moment(self.at, "a hand-off's time")

    def assigned(self, text: TextFacts) -> bool:
        """Whether text is a comment by one of the assignees, a person, after the hand-off"""
        if text.of.id is None or text.author.bot or text.at <= self.at:
            return False
        login = text.author.login.casefold()
        return any(login == person.casefold() for person in self.people)


def handed(texts: Sequence[TextFacts], people: Sequence[str]) -> Handed | None:
    """Spec 160 section 1: an issue's assignees and its newest hand-off, the newest text of
    shipmill's own that a `handoff` pair opens; None without an assignee or a hand-off"""
    if not people:
        return None
    times = [
        text.at
        for text in texts
        if text.own and any(m.kind == HANDOFF_KIND and m.spot is not None and m.spot.head for m in text.marks)
    ]
    return Handed(tuple(people), max(times)) if times else None


def trusts(author: Author, bot_login: str | None) -> bool:
    """D-16: whether a person's text speaks with trust: by the --bot-login without the agent
    marker (the maintainer's own account where no App is set), or by an OWNER, MEMBER or
    COLLABORATOR who is no bot, or a person with write access whose association reads NONE or
    CONTRIBUTOR to the token that read it (D-223)"""
    if bot_login is not None and author.login.lower() == bot_login.lower():
        return True
    return not author.bot and author_rules.trusted(author.association, author.login)


def relays_done(author: Author, bot_login: str | None) -> bool:
    """#3876, D-62: whether a relayed done report, `item done`'s `done` pair, by this author counts: by the
    --bot-login alone; where it is no account's login (`item_text.ANY_APP`, any App), a Bot, as no person
    writes as one; where no login is known, the maintainer's own account shipmill writes as, a trusted
    author who is no bot. Anyone else's pair, an outsider's or another Bot's, counts for nothing"""
    if bot_login is None:
        return not author.bot and author_rules.trusted(author.association, author.login)
    if LOGIN.fullmatch(bot_login) is None:
        return author.bot
    return author.login.lower() == bot_login.lower()


def owed(text: TextFacts, bot_login: str | None, handed: Handed | None = None) -> bool:
    """S-160-11, section 3: whether a text is owed a reading: a person's text by an author D-16
    trusts (`trusts`), and on an issue handed to its assignees (``handed``), a comment by one of
    them after the newest hand-off, trusted or not. shipmill's own text, any other outsider's and
    another bot's are owed none"""
    if text.own:
        return False
    return trusts(text.author, bot_login) or (handed is not None and handed.assigned(text))


def read_marks(texts: Sequence[TextFacts]) -> tuple[Marker, ...]:
    """S-160-10: the `read` markers of every readings comment among texts (shipmill's own text
    that holds the `readings` marker), in order"""
    found: list[Marker] = []
    for text in texts:
        if text.own and any(mark.kind == READINGS_KIND for mark in text.marks):
            found.extend(mark for mark in text.marks if mark.kind == READ_KIND)
    return tuple(found)


def bound(text: TextFacts, marks: Sequence[Marker], bot_login: str | None = None) -> Marker | None:
    """S-160-12, S-160-15: the reading bound to a text: the last `read` of the same `of` whose
    `edited` is the text's own and whose `v` is the registry's or newer; None when it has none,
    so a text edited since, or read at an older version, is owed again. Spec 160 section 1: the
    reading of a comment by an author D-16 doesn't trust (`trusts`, an issue's untrusted assignee's)
    counts for `done=yes` alone, so every other key of it is dropped here, once for every reader"""
    found = None
    for mark in marks:
        if mark.kind != READ_KIND or mark.values["of"] != text.of:
            continue
        version = mark.values["v"]
        if mark.values["edited"] == text.stamp and isinstance(version, int) and version >= READ_VERSION:
            found = mark
    if found is None or text.of.id is None or trusts(text.author, bot_login):
        return found
    kept = {name: value for name, value in found.values.items() if name in _DONE_KEYS}
    return Marker(found.kind, kept, found.repo, found.spot)


def unread(texts: Sequence[TextFacts], bot_login: str | None, handed: Handed | None = None) -> tuple[TextFacts, ...]:
    """S-160-11, S-160-12: the texts owed a reading (`owed`, an issue's assignees' after its
    newest hand-off by ``handed``) that none bound to them. A reading whose text is gone binds to
    nothing and counts for nothing"""
    marks = read_marks(texts)
    return tuple(text for text in texts if owed(text, bot_login, handed) and bound(text, marks, bot_login) is None)


def prose_rule(
    texts: Sequence[TextFacts],
    bot_login: str | None,
    handed: Handed | None = None,
    lift: str | None = None,
    lifted: Sequence[dt.datetime] = (),
) -> Triaged | None:
    """S-160-11, S-160-14: an item's reading by its texts alone: MARKER_MALFORMED, held by the
    agent, naming each malformed line of shipmill's own by its text, number and why (shipmill's
    bug, whose marker counts as absent); else UNREAD, held by the agent, naming each text owed a
    reading (`unread`, ``handed`` an issue's assignees and newest hand-off); else LEGACY
    (`legacy_rule`); else None, and the item's other rules decide"""
    broken = [f"{text.of.shown} line {bad.line}: {bad.why}" for text in texts for bad in text.malformed]
    if broken:
        return Triaged(MARKER_MALFORMED, "marker malformed: " + "; ".join(broken), Holder.AGENT)
    owing = unread(texts, bot_login, handed)
    if owing:
        return Triaged(UNREAD, "unread: " + "; ".join(text.named for text in owing), Holder.AGENT)
    return legacy_rule(texts, lift, lifted)


def legacy_rule(texts: Sequence[TextFacts], lift: str | None, lifted: Sequence[dt.datetime] = ()) -> Triaged | None:
    """S-160-29, S-160-33 (D-199): LEGACY, held by the agent, naming each legacy text of the item,
    until triage reads it afresh: a text of shipmill's own in the grammar created after the newest
    legacy text that carries the triage marker of the item's kind (``lift``: `verdict` on an
    issue), or a moment in ``lifted`` after it (a pull request's review records, which are no text
    of its thread); None for an item with no legacy text or one so lifted"""
    old = [text for text in texts if text.legacy]
    if not old:
        return None
    newest = max(text.stamp for text in old)
    marked = (t.at for t in texts if t.own and not t.legacy and any(m.kind == lift for m in t.marks))
    if any(at > newest for at in (*lifted, *marked)):
        return None
    return Triaged(LEGACY, "legacy: " + "; ".join(text.named for text in old), Holder.AGENT)


class StateName(str):
    """The name of a triage state, one of `item_rules.STATES`' rows (spec 166, row 8). A `str`, so a record
    prints, compares and is written as it always was"""

    __slots__ = ()
