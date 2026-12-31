"""#3235: the open items as `shipmill status` gives them in its JSON: each with its state, who holds it and why,
as fields. They are placed by the walk's own rules, with nothing read here: a waiting issue's reason is its state
with what clears it (`cleared_by`), a pull request's the watch row that names it, an item the gate's last walk
handed, held or claimed the walk's own reading while it holds (`lapsed`), and every holder comes through what the
item waits on (`chain`), as `items show` gives it.
"""

import datetime as dt
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass, replace

from shipmill.domain.gate.triage_line import TriageIssue, waits_on
from shipmill.domain.gate.watch_row import NEEDS_DECISION
from shipmill.domain.items.holder import Holder
from shipmill.domain.items.item import Item, ItemFacts
from shipmill.domain.items.kind import Kind
from shipmill.domain.items.state import cleared_by
from shipmill.domain.items.triage_states import states
from shipmill.domain.items.walk import GateRecord, Reading, Walk, WalkReading, chain, lapsed
from shipmill.domain.reference import ItemRef

UNPLACED = "open, and no kept read has placed it yet"
IN_NO_ROW = "in no row of the watch"


@dataclass(frozen=True, slots=True)
class StatusParent:
    """#3948: the open issue an issue is a sub-issue of. title is None when the open items' list doesn't give it, as
    for one in another repository, whose title the caller may have no right to read"""

    repo: str
    number: int
    title: str | None


@dataclass(frozen=True, slots=True)
class StatusItem:
    """One item of the picture. title is None when no read here gave one; state is triage's for an issue and the
    watch row's name for a pull request; state and holder are None for an item no kept read has placed, whose why
    says so. open is False for a recently closed issue triage still has to look at. #3948: asked_at is when the question
    it waits on was asked, None without one or when the item cache keeps no time of it"""

    number: int
    kind: Kind
    title: str | None
    state: str | None
    holder: Holder | None
    why: str
    open: bool = True
    asked_at: dt.datetime | None = None
    parent: StatusParent | None = None


@dataclass(frozen=True, slots=True)
class NamedItem:
    """An open item as a watch row places it: a pull request, or an issue such as a hold, an incident or a goal
    plan. state is None for a pull request in no row"""

    number: int
    kind: Kind
    title: str | None
    state: str | None
    holder: Holder
    why: str
    waits: tuple[ItemRef, ...] = ()


@dataclass(frozen=True, slots=True)
class WalkSeen:
    """What the gate on this host recorded of its last walk: its readings and hands, the state or row it read each
    item in, by number, and how long a hand holds"""

    record: GateRecord = GateRecord()
    states: Mapping[int, str | None] | None = None
    retry: dt.timedelta = dt.timedelta(hours=24)

    def reading(self, ref: ItemRef, state: str | None, now: dt.datetime) -> WalkReading | None:
        """The walk's reading of an item it did more with than see it wait, while it still holds and the item is
        still in the state the walk read it in"""
        found = self.record.walked.get(ref)
        if found is None or found.walk is Walk.WAITING or found.reason is None:
            return None
        if (self.states or {}).get(ref.number) != state:
            return None
        return None if lapsed(found, self.record.handed.get(ref), self.retry, now) is not None else found


def issue_why(issue: TriageIssue) -> str:
    """The walk's reason of a waiting issue, and where that is its state's name alone, the fact that puts it there"""
    told = cleared_by(issue.state, issue.note)
    if not told:
        state = states().get(issue.state)
        told = "" if state is None else state.fact
    return f"{issue.state}: {told}" if told else issue.state


def issue_holder(issue: TriageIssue) -> Holder:
    """Triage's holder of the issue, its state's in the table without one"""
    if issue.holder is not None:
        return issue.holder
    state = states().get(issue.state)
    return Holder.NOBODY if state is None else state.holder


def placed_items(
    repo: str,
    issues: Sequence[TriageIssue],
    named: Sequence[NamedItem],
    closed_states: Collection[str],
    unplaced: Mapping[int, tuple[Kind, str | None]],
    walked: WalkSeen,
    now: dt.datetime,
) -> tuple[StatusItem, ...]:
    """Every item, newest first. An issue a row names keeps triage's state, with the row's holder and reason, as
    the verdict's reason says it, unless its own question waits. unplaced: the open items no kept read of the
    issues has placed, each with its kind and title; one a row names all the same is that row's"""
    by_row = {entry.number: entry for entry in named if entry.state is not None}
    found: dict[int, StatusItem] = {}
    readings: list[Reading] = []

    def add(
        n: int, kind: Kind, title: str | None, state: str | None, own: Holder, why: str, waits: tuple[ItemRef, ...]
    ) -> None:
        ref = ItemRef(repo, n)
        told = walked.reading(ref, state, now)
        if told is not None and told.reason is not None:
            own, why = told.own, told.reason
        facts = ItemFacts(ref, kind, title=title, waits_on=tuple(w for w in dict.fromkeys(waits) if w != ref))
        clause = None if told is None else told.clause
        walk = Walk.WAITING if told is None else told.walk
        item = Item(facts, own, None, None, why, why, None, (), state=state)
        readings.append(Reading(item, own, walk, why, clause=clause))
        found[n] = StatusItem(n, kind, title, state, own, why)

    for issue in issues:
        why, own = issue_why(issue), issue_holder(issue)
        if issue.closed or issue.state in closed_states:
            found[issue.number] = StatusItem(issue.number, Kind.ISSUE, issue.title, issue.state, own, why, open=False)
            continue
        row = by_row.get(issue.number)
        if row is not None and issue.state != NEEDS_DECISION:
            why, own = row.why, row.holder
        add(issue.number, Kind.ISSUE, issue.title, issue.state, own, why, waits_on(repo, issue))
    for entry in named:
        if entry.number not in found and (entry.state is not None or entry.number not in unplaced):
            add(entry.number, entry.kind, entry.title, entry.state, entry.holder, entry.why, entry.waits)
    holders = chain(readings, repo)
    for n, (kind, title) in unplaced.items():
        found.setdefault(n, StatusItem(n, kind, title, None, None, UNPLACED))
    return tuple(
        replace(i, holder=holders[n].holder) if n in holders else i for n, i in sorted(found.items(), reverse=True)
    )
