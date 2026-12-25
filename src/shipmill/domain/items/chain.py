"""The chain an issue belongs to (specs 017, 041 and 086): the items it waits on and those that wait on it,
across repos, and the row each one prints. `forge.chain_reads` reads the items; `script chains` prints the
rows, `state watch` reads them, and a link's cycle check walks the same items"""

import datetime as dt
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, fields
from enum import StrEnum

from shipmill.domain.grammar import RepoName
from shipmill.domain.items.item_rules import DECISION_LABEL, UPSTREAM_LABEL, shortest_loop
from shipmill.domain.items.item_text import MAINTAINER
from shipmill.domain.items.kind import Kind
from shipmill.domain.reference import ItemRef

OPEN = "OPEN"
UNREADABLE = "UNREADABLE"
POSTPONED_LABEL = "postponed"
DAY = dt.timedelta(days=1)


@dataclass(frozen=True, slots=True)
class ChainScope:
    """What a chain is asked from: the issues it starts at and the repos whose open issues it starts at. Under
    `trusted_only` an issue whose author the origins don't trust is read for its state alone (D-16)"""

    starts: tuple[ItemRef, ...] = ()
    repos: tuple[RepoName, ...] = ()
    trusted_only: bool = False
    bot_login: str | None = None

    @property
    def origins(self) -> tuple[str, ...]:
        """The repos an author is judged against, each once as first spelled"""
        found: dict[str, str] = {}
        for repo in (*(start.repo for start in self.starts), *(repo.value for repo in self.repos)):
            found.setdefault(repo.casefold(), repo)
        return tuple(found.values())


class ChainState(StrEnum):
    """What a row says of its item: an issue is READY when nothing open holds it"""

    READY = "READY"
    BLOCKED = "BLOCKED"
    CYCLE = "CYCLE"
    OPEN = "OPEN"  # a pull request
    CLOSED = "CLOSED"
    UNTRUSTED = "UNTRUSTED"
    UNREADABLE = "UNREADABLE"


class WaitingFor(StrEnum):
    """What an item waits for; for an open issue the first that applies, in this order down to `agent`"""

    DECISION = "decision"
    CYCLE = "cycle"
    ITEMS = "items"
    UPSTREAM = "upstream"
    POSTPONED = "postponed"
    MAINTAINER = "maintainer"
    PERSON = "person"
    PULL_REQUEST = "pull request"
    NO_GATE = "no gate"
    AGENT = "agent"
    UNTRUSTED = "untrusted"
    UNREADABLE = "unreadable"


class Gate(StrEnum):
    """A READY issue's repo has no `[agents]` table, so nothing takes the issue up"""

    NO_GATE = "NO_GATE"


@dataclass(frozen=True, slots=True)
class ChainItem:
    """An item as the walk reads it. `kind` is None for one that couldn't be read. `trusted` is D-16's answer
    under --trusted-only: an issue it is False for is read for its state alone. `holds` are the items it waits
    on, each with the state GitHub gave along, None for a recorded wait; `waited_on_by` the issues it blocks
    and its parent; `closers` when each open pull request that closes it was updated"""

    ref: ItemRef
    kind: Kind | None
    title: str = ""
    state: str = ""
    executor: str = ""
    holds: tuple[tuple[ItemRef, str | None], ...] = ()
    waited_on_by: tuple[ItemRef, ...] = ()
    labels: frozenset[str] = frozenset()
    roles: tuple[str, ...] = ()
    milestone: str | None = None
    updated: dt.datetime | None = None
    closers: tuple[dt.datetime, ...] = ()
    trusted: bool | None = True

    @property
    def withheld(self) -> ChainState | None:
        """UNREADABLE or UNTRUSTED for an item whose row shows that word and nothing it says"""
        if self.kind is None:
            return ChainState.UNREADABLE
        if self.kind is Kind.ISSUE and self.trusted is False:
            return ChainState.UNTRUSTED
        return None

    @property
    def open_issue(self) -> bool:
        """An open issue whose holds were read: the only items a cycle of issues runs through"""
        return self.kind is Kind.ISSUE and self.trusted is True and self.state == OPEN

    @property
    def open_pull(self) -> bool:
        return self.kind is Kind.PULL and self.state == OPEN


type Items = Mapping[ItemRef, ChainItem]
"""Every item read, by the reference it was asked by and by its own"""


@dataclass(frozen=True, slots=True)
class ChainRow:
    """One item of a chain. `holds` are the open items it waits on; `waits_on` and `waited_on_by` every one it
    is linked to. `held` counts the open issues that wait on it, directly or through others, `held_direct`
    those that name it themselves, and `milestones` are theirs. `idle_days` is null but for an open issue"""

    ref: ItemRef
    kind: Kind | None
    trusted: bool | None
    title: str | None
    executor: str | None
    state: ChainState
    holds: tuple[ItemRef, ...]
    waits_on: tuple[ItemRef, ...]
    waited_on_by: tuple[ItemRef, ...]
    gate: Gate | None
    cycle: tuple[ItemRef, ...] | None
    held: int
    held_direct: int
    milestones: tuple[str, ...]
    waiting_for: WaitingFor | None
    idle_days: int | None

    @property
    def head(self) -> bool:
        """The item a chain waits on first: an open issue others wait on that waits on no item itself"""
        waits = self.waiting_for in (WaitingFor.ITEMS, WaitingFor.CYCLE)
        return self.idle_days is not None and self.held >= 1 and not waits


@dataclass(frozen=True, slots=True)
class PathRow(ChainRow):
    """An item of a milestone's path: `held_in_path` counts the path's open issues that wait on it"""

    held_in_path: int


def place(ref: ItemRef) -> tuple[str, str, int]:
    """The order rows, ties and loops keep: owner, name, number. ItemRef's own order compares the whole repo,
    where a "-" in an owner sorts before its "/" """
    owner, _, name = ref.repo.partition("/")
    return owner.lower(), name.lower(), ref.number


def hold_state(items: Items, ref: ItemRef, given: str | None) -> str:
    """A hold's state: the one GitHub gave along, else the item's as read"""
    if given is not None:
        return given
    return UNREADABLE if items[ref].kind is None else items[ref].state


def spelled(ref: ItemRef, items: Items) -> ItemRef:
    """A reference as its item spells itself, a renamed repo's by its new name; one not read as given"""
    return items[ref].ref if ref in items else ref


def holding(item: ChainItem, items: Items) -> tuple[ItemRef, ...]:
    """The holds of an item still open, one that can't be read among them"""
    still = (OPEN, UNREADABLE)
    return tuple(spelled(ref, items) for ref, given in item.holds if hold_state(items, ref, given) in still)


def linked(item: ChainItem, items: Items, walked: Callable[[ChainItem], bool]) -> list[ChainItem]:
    """The items `item` waits on that `walked` takes, as `item` itself must be: the links a cycle runs along"""
    if not walked(item):
        return []
    found = {items[hold].ref: items[hold] for hold, _ in item.holds if hold in items}
    return [found[ref] for ref in sorted(found, key=place) if walked(found[ref])]


def loops(items: Items) -> dict[ItemRef, tuple[ItemRef, ...]]:
    """Each open issue on a cycle of open issues with the shortest loop through it, from its least reference
    round to that one again"""
    named = {place(item.ref): item for item in items.values() if item.open_issue}
    graph = {
        at: [place(hold.ref) for hold in linked(item, items, lambda i: i.open_issue)] for at, item in named.items()
    }
    found = {item.ref: shortest_loop(graph, at) for at, item in named.items()}
    return {ref: tuple(named[at].ref for at in (*loop, loop[0])) for ref, loop in found.items() if loop is not None}


def waiters(holds: Mapping[ItemRef, Sequence[ItemRef]]) -> dict[ItemRef, set[ItemRef]]:
    """Who waits on each item, from what each one waits on"""
    found: dict[ItemRef, set[ItemRef]] = {}
    for ref, held_on in holds.items():
        for hold in held_on:
            found.setdefault(hold, set()).add(ref)
    return found


def reaching(ref: ItemRef, waiting: Mapping[ItemRef, set[ItemRef]]) -> set[ItemRef]:
    """Every item that waits on `ref`, directly or through others, each once; never `ref`, on a cycle too"""
    seen: set[ItemRef] = set()
    frontier = [ref]
    while frontier:
        frontier = [w for at in frontier for w in waiting.get(at, ()) if w not in seen]
        seen.update(frontier)
    return seen - {ref}


def waiting_for(item: ChainItem, holds: Sequence[ItemRef], cycle: bool, gate: Gate | None) -> WaitingFor | None:
    if item.withheld is not None:
        return WaitingFor(item.withheld.lower())
    if item.state != OPEN:
        return None
    if item.kind is Kind.PULL:
        return WaitingFor.ITEMS if holds else WaitingFor.PULL_REQUEST
    asked = (
        (WaitingFor.DECISION, DECISION_LABEL in item.labels),
        (WaitingFor.CYCLE, cycle),
        (WaitingFor.ITEMS, holds),
        (WaitingFor.UPSTREAM, UPSTREAM_LABEL in item.labels),
        (WaitingFor.POSTPONED, POSTPONED_LABEL in item.labels),
        (WaitingFor.MAINTAINER, MAINTAINER in item.roles),
        (WaitingFor.PERSON, item.roles),
        (WaitingFor.PULL_REQUEST, item.closers),
        (WaitingFor.NO_GATE, gate),
    )
    return next((word for word, applies in asked if applies), WaitingFor.AGENT)


def state_of(item: ChainItem, holds: Sequence[ItemRef], cycle: bool) -> ChainState:
    if item.withheld is not None:
        return item.withheld
    if item.state != OPEN:
        return ChainState.CLOSED
    if item.kind is Kind.PULL:
        return ChainState.OPEN
    return ChainState.CYCLE if cycle else ChainState.BLOCKED if holds else ChainState.READY


def idle_days(item: ChainItem, now: dt.datetime) -> int | None:
    """Whole days since an open issue, or an open pull request that closes it, was updated"""
    if not item.open_issue or item.updated is None:
        return None
    return max(0, (now - max((item.updated, *item.closers))) // DAY)


def rows_of(
    chain: Sequence[ChainItem], items: Items, gated: Callable[[str], bool], now: dt.datetime
) -> tuple[ChainRow, ...]:
    """A row per item of the chain, in its order. `gated` says whether a repo's config has an `[agents]` table,
    and is asked only of a repo with a READY issue"""
    # who waits on an item: what GitHub records it blocking, its parent, and each item of the chain that names
    # it, since a recorded wait has no reverse; the count below takes the open waits of every item read
    linked_to: dict[ItemRef, dict[ItemRef, None]] = {}
    for item in chain:
        linked_to.setdefault(item.ref, {}).update(dict.fromkeys(spelled(ref, items) for ref in item.waited_on_by))
        for hold, _ in item.holds:
            linked_to.setdefault(spelled(hold, items), {})[item.ref] = None
    read = {item.ref: item for item in items.values()}
    waiting = waiters({ref: holding(item, items) for ref, item in read.items() if item.open_issue})
    cycles = loops(items)

    rows = []
    for item in chain:
        cycle = cycles.get(item.ref)
        followed = item.withheld is None and item.state == OPEN
        holds = holding(item, items) if followed else ()
        state = state_of(item, holds, cycle is not None)
        gate = Gate.NO_GATE if state is ChainState.READY and not gated(item.ref.repo) else None
        behind = reaching(item.ref, waiting)
        aims = {f"{ref.repo} {read[ref].milestone}" for ref in behind if read[ref].milestone is not None}
        rows.append(
            ChainRow(
                ref=item.ref,
                kind=item.kind,
                trusted=item.trusted,
                title=item.title if item.withheld is None else None,
                executor=item.executor if item.withheld is None else None,
                state=state,
                holds=holds,
                waits_on=tuple(spelled(hold, items) for hold, _ in item.holds),
                waited_on_by=tuple(linked_to[item.ref]),
                gate=gate,
                cycle=cycle,
                held=len(behind),
                held_direct=len(waiting.get(item.ref, set()) - {item.ref}),
                milestones=tuple(sorted(aims)),
                waiting_for=waiting_for(item, holds, cycle is not None, gate),
                idle_days=idle_days(item, now),
            )
        )
    return tuple(rows)


# -- the views of one walk (spec 086) --------------------------------------------------------------

STALL_DAYS = 7
"""How long a head is idle before its chain reads as stalled"""

FIRST = (WaitingFor.DECISION, WaitingFor.MAINTAINER)
"""What waits on the maintainer leads a milestone's path"""


def held_rows(rows: Sequence[ChainRow]) -> tuple[ChainRow, ...]:
    """The items others wait on, most held first, then most held directly"""
    held = [row for row in rows if row.held >= 1]
    return tuple(sorted(held, key=lambda row: (-row.held, -row.held_direct, place(row.ref))))


def stalled_rows(rows: Sequence[ChainRow], days: int = STALL_DAYS) -> tuple[ChainRow, ...]:
    """The heads idle for `days` or more, most held first, then the longest idle"""
    idle = [(row.idle_days, row) for row in rows if row.head and row.idle_days is not None and row.idle_days >= days]
    return tuple(row for _, row in sorted(idle, key=lambda pair: (-pair[1].held, -pair[0], place(pair[1].ref))))


def path_rows(starts: Sequence[ItemRef], rows: Sequence[ChainRow], items: Items) -> tuple[PathRow, ...]:
    """The starts and every open item they wait on, each once: what waits on the maintainer first, then what
    holds the most of the path"""
    holds: dict[ItemRef, tuple[ItemRef, ...]] = {}
    frontier = [items[ref] for ref in starts]
    while frontier:
        item = frontier.pop()
        if item.ref not in holds:
            holds[item.ref] = holding(item, items) if item.open_issue else ()
            frontier += [items[ref] for ref in holds[item.ref]]
    waiting = waiters(holds)
    found = [
        PathRow(**{f.name: getattr(row, f.name) for f in fields(row)}, held_in_path=len(reaching(row.ref, waiting)))
        for row in rows
        if row.ref in holds
    ]

    def leads(row: PathRow) -> tuple[int, int, tuple[str, str, int]]:
        first = FIRST.index(row.waiting_for) if row.waiting_for in FIRST else len(FIRST)
        return first, -row.held_in_path, place(row.ref)

    return tuple(sorted(found, key=leads))
