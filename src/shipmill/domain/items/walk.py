"""Spec 166 section 4: the walk's reading of an open item (spec 149), the chain that places
it, and `derive`, which reads it from the facts, the gate's own state and the clock (spec 158),
lifted from `model.py`, which imports each back.
"""

import datetime as dt
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from enum import StrEnum
from types import MappingProxyType

from shipmill.domain.grammar import moment
from shipmill.domain.items.clause import Clause
from shipmill.domain.items.holder import PRECEDENCE, Holder, carrier, placed
from shipmill.domain.items.item import Item, ItemFacts
from shipmill.domain.items.kind import Kind
from shipmill.domain.items.state import Rules, StackedRow, Triaged, cleared_by, waiting_holder
from shipmill.domain.items.waits import note_adds, open_waits
from shipmill.domain.reference import ItemRef


class Walk(StrEnum):
    """S-149-1: the walk's status of an open item, spec 141's ten"""

    HAND = "hand"  # the tick would hand it now, within its room
    DUE = "due"  # the walk would hand it, behind the items it hands now
    RUNNING = "running"  # a live session of the gate was handed it or claims it
    HANDED = "handed"  # handed within retry_hours to a session that ended ok
    BACKOFF = "backoff"  # handed to a session that ended other than ok, in its backoff
    IDLE = "idle"  # an idle hand
    CLAIMED = "claimed"  # a live claim of another holder
    HELD = "held"  # a start predicate's clause holds it (spec 130)
    OBSERVE = "observe"  # a land-stage row under land observe
    WAITING = "waiting"  # no tier's row names it


# S-149-1: the start predicate's clauses whose holder spec 130 gives directly, by value, as the model
# named them while it imported Clause for types alone; blocker, stack, spec and revert come through
# an item
DIRECT_CLAUSES = frozenset({"veto", "claim", "wip", "questions", "hold", "found"})


@dataclass(frozen=True, slots=True)
class ClauseHold:
    """S-149-1: the start predicate's clause that holds a reading (spec 130), and the open item of
    this repo its holder comes through (a blocker's, a stack's, a spec's, or a revert's), or None
    for a clause whose holder spec 130 gives directly (DIRECT_CLAUSES) and for one
    whose item is another repo's, which waits elsewhere (S-141-2)"""

    clause: Clause
    on: int | None = None

    def __post_init__(self) -> None:
        if self.on is not None and (isinstance(self.on, bool) or self.on < 1):
            raise ValueError(f"a clause's item is an issue or pull request number, got {self.on!r}")
        if self.on is not None and str(self.clause) in DIRECT_CLAUSES:
            raise ValueError(f"the {self.clause} clause's holder is direct: it comes through no item")


@dataclass(frozen=True, slots=True)
class Reading:
    """S-149-1: the walk's reading of one open item. It holds the facts record it reads, never a
    copy of its fields, and adds what the walk read of it and the holder it gives the item
    itself, `own`, before the chain places it. `walk` is None only in a tick's record of an item
    that tick didn't walk"""

    item: Item
    own: Holder
    walk: Walk | None = None
    reason: str | None = None
    until: str | None = None  # the time it changes on its own, ISO in UTC
    session: str | None = None  # the hand's session
    clause: ClauseHold | None = None  # held only
    verdict: Mapping[str, object] | None = None  # a pull request's alone: pr_gate.py's, as the merge reads it
    verdict_error: str | None = None  # a pull request's alone: the first line of a pr_gate.py run that failed it

    def __post_init__(self) -> None:
        if (self.clause is not None) != (self.walk is Walk.HELD):
            raise ValueError(f"#{self.item.number}: a held reading names its clause, and no other reading names one")
        if self.item.kind is not Kind.PULL and (self.verdict is not None or self.verdict_error is not None):
            raise ValueError(f"#{self.item.number}: only a pull request carries a merge gate verdict")
        if self.verdict is not None and self.verdict_error is not None:
            raise ValueError(f"#{self.item.number}: a verdict read leaves no verdict error")

    @property
    def number(self) -> int:
        return self.item.number

    @property
    def clears(self) -> str:
        """S-149-3: what moves it, as its root: the walk's reason, or for a facts reading its
        state's or row's note, else the condition that places it. A note that only lists linked
        pull requests is never one: the item clears by its condition (cleared_by, #3119, #3131)"""
        note = self.item.note
        for told in (self.reason, note if cleared_by(self.item.state, note) == note else None):
            if told is not None:
                return told
        return self.item.why


@dataclass(frozen=True, slots=True)
class Placement:
    """S-149-3: a reading placed through its chain: the first holder in PRECEDENCE among its own
    and its chain's, the numbers from it to its chain's end (nearest first, empty when its holder
    is its own), that end, what moves the end, and the open items whose chain passes through it
    (nearest first)"""

    holder: Holder
    chain: tuple[int, ...]
    root: int
    clears: str
    blocks: tuple[int, ...]

    def record(self) -> dict[str, object]:
        return {
            "holder": self.holder.value,
            "chain": list(self.chain),
            "root": f"#{self.root}",
            "clears": self.clears,
            "blocks": list(self.blocks),
        }


def links(reading: Reading, repo: str, opened: frozenset[int]) -> tuple[int, ...]:
    """S-149-3: the open items of this repo a reading waits on: its `waits_on` and a held
    reading's clause item, in that order, each once"""
    found: list[int] = []
    for ref in reading.item.facts.waits_on:
        if ref.repo.casefold() == repo.casefold() and ref.number in opened:
            found.append(ref.number)
    if reading.clause is not None and reading.clause.on is not None and reading.clause.on in opened:
        found.append(reading.clause.on)
    return tuple(dict.fromkeys(n for n in found if n != reading.number))


def chain(readings: Sequence[Reading], repo: str) -> dict[int, Placement]:
    """S-149-3: every reading placed with `placed` over its own holder and its links, in
    PRECEDENCE, and its chain's end named by `carrier`. No other function places a holder
    through links"""
    by_number = {r.number: r for r in readings}
    if len(by_number) != len(readings):
        raise ValueError("chain reads one reading per open item")
    opened = frozenset(by_number)
    lines = placed(
        {n: r.own for n, r in by_number.items()},
        {n: links(r, repo, opened) for n, r in by_number.items()},
        PRECEDENCE,
    )

    def path(n: int) -> tuple[int, ...]:
        via = lines[n][1]
        return () if via is None else (via, *path(via))

    chains = {n: path(n) for n in by_number}
    through: dict[int, list[tuple[int, int]]] = {n: [] for n in by_number}
    for n, ends in chains.items():
        for distance, m in enumerate(ends):
            through[m].append((distance, n))
    found: dict[int, Placement] = {}
    for n in sorted(by_number):
        root = carrier(lines, n)
        found[n] = Placement(
            holder=lines[n][0],
            chain=chains[n],
            root=root,
            clears=by_number[root].clears,
            blocks=tuple(m for _, m in sorted(through[n])),
        )
    return found


@dataclass(frozen=True, slots=True)
class Frees:
    """S-149-9: a reading the maintainer holds as its own and the readings whose root it is,
    nearest first: what moves once its answer moves it"""

    root: int
    frees: tuple[int, ...]

    def record(self) -> dict[str, object]:
        return {"root": f"#{self.root}", "frees": [f"#{n}" for n in self.frees]}

    def line(self) -> str:
        """`after #N moves, #M and #K move`"""
        named = [f"#{n}" for n in self.frees]
        if len(named) == 1:
            return f"after #{self.root} moves, {named[0]} moves"
        return f"after #{self.root} moves, {', '.join(named[:-1])} and {named[-1]} move"


@dataclass(frozen=True, slots=True)
class Next:
    """S-149-9: what the gate takes now, in the walk's order, and what each answer the maintainer
    owes frees"""

    takes: tuple[int, ...]
    frees: tuple[Frees, ...]

    def record(self) -> dict[str, object]:
        return {"takes": list(self.takes), "frees": [f.record() for f in self.frees]}

    def lines(self) -> list[str]:
        """`  next: takes #a, #b`, then one `  after #N moves, ...` line per entry of frees"""
        takes = ", ".join(f"#{n}" for n in self.takes) or "nothing"
        return [f"  next: takes {takes}", *(f"  {f.line()}" for f in self.frees)]


def next_of(readings: Sequence[Reading], placed: Mapping[int, Placement], order: Sequence[int]) -> Next:
    """S-149-9: `takes`, the readings the walk hands now (`hand`), in the walk's order, order;
    `frees`, for each reading whose own holder is the maintainer, ascending, the readings whose
    root it is, nearest first (by their chain's length, then number); a root that frees nothing
    is left out. placed is model.chain's placing of the same readings"""
    by_number = {r.number: r for r in readings}
    if set(placed) != set(by_number):
        raise ValueError("next_of reads one placement per reading")
    hands = [n for n in dict.fromkeys(order) if n in by_number and by_number[n].walk is Walk.HAND]
    rest = sorted(n for n, r in by_number.items() if r.walk is Walk.HAND and n not in hands)
    frees: list[Frees] = []
    for n in sorted(by_number):
        if by_number[n].own is not Holder.MAINTAINER:
            continue
        under = sorted(
            (m for m, p in placed.items() if m != n and p.root == n), key=lambda m: (len(placed[m].chain), m)
        )
        if under:
            frees.append(Frees(n, tuple(under)))
    return Next((*hands, *rest), tuple(frees))


@dataclass(frozen=True, slots=True)
class WalkReading:
    """S-158-8: the gate's own walk reading of one item, as the last tick wrote it in `tick.json`:
    its walk status, reason, the time it changes on its own (`until`, UTC), the hand's session,
    a held one's clause, and the own holder the walk gave it"""

    walk: Walk
    reason: str | None
    own: Holder
    until: dt.datetime | None = None
    session: str | None = None
    clause: ClauseHold | None = None

    def __post_init__(self) -> None:
        if self.until is not None:
            moment(self.until, "a walk reading's until")
        if (self.clause is not None) != (self.walk is Walk.HELD):
            raise ValueError("a held walk reading names its clause, and no other one does")


@dataclass(frozen=True, slots=True)
class GateRecord:
    """S-158-8: the gate's own state a reader combines with the facts, from its files and never
    from the cache: the last tick's time and its walk readings (`tick.json`), and the items it
    handed with the time of each hand (`handed.json`). `at` is None when no tick ran"""

    at: dt.datetime | None = None
    walked: Mapping[ItemRef, WalkReading] = MappingProxyType({})
    handed: Mapping[ItemRef, dt.datetime] = MappingProxyType({})

    def __post_init__(self) -> None:
        if self.at is not None:
            moment(self.at, "a tick's time")
        for at in self.handed.values():
            moment(at, "a hand's time")


def lapsed(walked: WalkReading, handed: dt.datetime | None, retry: dt.timedelta, now: dt.datetime) -> str | None:
    """S-158-20: why the gate's walk reading no longer holds at now, or None while it holds: its
    `until` passed (an idle hand past idle_days, a claim's or a backoff's end), or the hand it
    names is older than the retry"""
    if walked.until is not None and walked.until <= now:
        return f"{walked.walk.value} lapsed at {walked.until.strftime('%Y-%m-%d %H:%M')} UTC"
    if walked.walk in (Walk.HANDED, Walk.RUNNING) and handed is not None and handed + retry <= now:
        return f"hand lapsed at {(handed + retry).strftime('%Y-%m-%d %H:%M')} UTC"
    return None


def waiting_facts(facts: ItemFacts, reading: Triaged, closed: frozenset[ItemRef]) -> ItemFacts:
    """S-094-18 (D-245): an open issue's facts as its reading reads them, its `waits_on` what it waits on
    by the one rule (`waits.open_waits`): the targets of its blocked-by relations and marks and its
    sub-issues, none the facts in hand know closed, then what its state note adds; its `blocked_by` those
    of its relations still among them. The cached facts are left as GitHub holds them"""
    blocked = facts.blocked_by
    waits = open_waits(
        facts.ref,
        blocked_by=blocked,
        marks=(r for r in facts.waits_on if r not in blocked),
        sub_issues=facts.children,
        added=note_adds(facts.ref.repo, reading.state, reading.note),
        closed=closed,
    )
    if waits == facts.waits_on:
        return facts
    return replace(facts, waits_on=waits, blocked_by=tuple(r for r in blocked if r in waits))


def derive(
    facts: Sequence[ItemFacts], gate: GateRecord, now: dt.datetime, rules: Rules
) -> tuple[tuple[Reading, ...], dict[ItemRef, Triaged]]:
    """S-158-5, S-158-20, S-158-21: the readings of the open items among facts, ascending by ref,
    from their facts, the gate's own state and the clock, with the reader's rules: an issue's
    state from `rules.triaged`, its walk reading from the last tick unless it lapsed by now (then
    it reads as one the tick didn't walk), and an unwalked item's own holder by
    `waiting_holder`. No GitHub read: whatever changes with the clock alone is applied here, so
    facts read a week ago give today's reading. Also each issue's triage reading, by ref.
    S-160-25: an open goal plan the rules read PLAN_OPEN or PLAN_OVERDUE carries its answer date.
    #4035: a pull request's reading waits on the pull request its row says it is stacked on too"""
    moment(now, "a derivation's clock")
    known = {f.ref: f for f in facts}
    if len(known) != len(facts):
        raise ValueError("derive reads one facts record per item")
    readings: list[Reading] = []
    closed = frozenset(r for r, f in known.items() if not f.open)
    issues = rules.triaged(known, now)
    triaged: dict[ItemRef, Triaged] = {}
    for ref in sorted(known):
        item_facts = known[ref]
        if not item_facts.open:
            continue
        reading = issues[ref] if item_facts.kind is Kind.ISSUE else None
        pull = rules.pull(item_facts, known, now) if item_facts.kind is Kind.PULL else None
        if reading is not None:
            triaged[ref] = reading
        note = reading.note if reading is not None else None
        places = "" if reading is None else cleared_by(reading.state, note)
        if reading is not None:
            item_facts = waiting_facts(item_facts, reading, closed)
        if isinstance(pull, StackedRow):  # #4035: the pull request it is stacked on, which its facts don't name
            item_facts = replace(item_facts, waits_on=tuple(dict.fromkeys((*item_facts.waits_on, *pull.on))))
        item = Item(
            item_facts,
            Holder.NOBODY,
            None,
            None,
            places,
            places,
            None,
            (),
            answer_by=None if reading is None else reading.answer_by,
            state=None if reading is None else reading.state,
            note=note,
            row=reading.row if reading is not None else pull.row if pull is not None else None,
            tier=None if reading is None else reading.tier,
        )
        waiting = waiting_holder(item, held_by=None if reading is None else reading.held_by, pull=pull)
        walked = gate.walked.get(ref)
        why = None if walked is None else lapsed(walked, gate.handed.get(ref), rules.retry, now)
        if walked is None or why is not None:
            readings.append(Reading(item, waiting, None, why))
            continue
        until = None if walked.until is None else walked.until.isoformat()
        own = waiting if walked.walk is Walk.WAITING else walked.own  # a waiting item's holder is the rule's
        readings.append(Reading(item, own, walked.walk, walked.reason, until, walked.session, walked.clause))
    return tuple(readings), triaged
