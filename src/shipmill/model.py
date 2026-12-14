"""Spec 146: the model layer's module (`docs/domain-inventory.md`, Layers). One declaration of who
holds an open item, of the open item's record, and of the rules that fill its holder and chain.

It reads and never writes: it imports nothing that reads GitHub, git or the host, and nothing
from the modules that build the record from the repo's facts (`item_status`, `queue`). An issue
line's holder rule, `held_by`, stays in `triage_state.py`, which computes it for its JSON line;
the package reads its value as a `Holder` (S-094-4, #2485), as spec 127 reads the state table.

Spec 151: it declares a label's name and the labels an item carries, the one place a label's name
is compared, case-blind as GitHub compares it.
"""

import re
from collections.abc import Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum
from typing import TYPE_CHECKING

from shipmill.errors import ReleaseError

# start reads claims, which read GitHub: the model names its clause for types alone, so
# typing.get_type_hints can't resolve ClauseHold's annotations
if TYPE_CHECKING:
    from shipmill.start import Clause

REF = re.compile(r"(?P<repo>[\w.-]+/[\w.-]+)#(?P<number>[1-9]\d*)")


class Holder(StrEnum):
    """Who holds an open item (spec 094's seven, finer than spec 091's four lines)"""

    MAINTAINER = "maintainer"
    AGENT = "agent"
    ATTENTION = "attention"
    PEOPLE = "people"
    ELSEWHERE = "elsewhere"
    POSTPONED = "postponed"
    NOBODY = "nobody"

    @property
    def line(self) -> Holder:
        """S-094-13, S-146-2: spec 091's summary line; a person, another repo, or a postponement
        is outside the factory, so it counts on waits on nobody"""
        return self if self in (Holder.ATTENTION, Holder.MAINTAINER, Holder.AGENT) else Holder.NOBODY


# S-152-1: a goal's holder word, as intake_state.py --goals and watch_state.py's GOAL_STATE row
# write it (`none` for the script's null), as the Holder that reads it: a planned goal's projects
# are built by an agent, and a goal with no plan due is nobody's (#1905)
GOAL_HOLDER: Mapping[str, Holder] = {
    "maintainer": Holder.MAINTAINER,
    "agent": Holder.AGENT,
    "projects": Holder.AGENT,
    "none": Holder.NOBODY,
}
# S-152-1: a project head's holder word (spec 106's table, intake_state.py's PROJECT_HOLDERS), as
# the Holder that reads it: a held head waits for its slot or its turn, and someone other than the
# builder runs a closing head's check
HEAD_HOLDER: Mapping[str, Holder] = {
    "maintainer": Holder.MAINTAINER,
    "agent": Holder.AGENT,
    "start": Holder.POSTPONED,
    "agents": Holder.AGENT,
    "checker": Holder.PEOPLE,
    "none": Holder.NOBODY,
}


class Step(StrEnum):
    """Spec 117: the kind of step that clears a condition, read from the code that prints the
    step and never from its text. A condition an event clears, or one the gate's record holds,
    has none"""

    DECIDE = "decide"  # the maintainer answers a question on the item or settles it
    ACCEPT = "accept"  # the maintainer accepts, declines or edits a proposal
    LAND = "land"  # a pull request moves to its merge, by the maintainer or a session
    BUILD = "build"  # the work itself, by an agent
    INTAKE = "intake"  # a product intake pass
    TRIAGE = "triage"  # a triage pass, the spec gate's included
    PERSON = "person"  # a person's step: an assignee's, the reporter's, a draft's author's


class Kind(StrEnum):
    ISSUE = "issue"
    PULL = "pull"


class Who(StrEnum):
    """Who clears a condition: the maintainer, an agent (a gate tick), a person (an assignee or
    the reporter), or an event (a check finishing, the window opening, an item closing)"""

    MAINTAINER = "maintainer"
    AGENT = "agent"
    PERSON = "person"
    EVENT = "event"

    @property
    def text(self) -> str:
        return {"maintainer": "the maintainer", "agent": "an agent", "person": "a person", "event": "an event"}[
            self.value
        ]


# S-094-4: a condition's holder from its who, unless the condition names another
WHO_HOLDER = {
    Who.MAINTAINER: Holder.MAINTAINER,
    Who.AGENT: Holder.AGENT,
    Who.PERSON: Holder.PEOPLE,
    Who.EVENT: Holder.NOBODY,
}
# S-091-5, S-091-6, S-094-5: an item counts on the first of these that holds
PRECEDENCE = (
    Holder.ATTENTION,
    Holder.MAINTAINER,
    Holder.AGENT,
    Holder.PEOPLE,
    Holder.ELSEWHERE,
    Holder.POSTPONED,
    Holder.NOBODY,
)
# S-091-1, S-094-7: the lines queue prints, in order, with their labels
LINES = (
    (Holder.MAINTAINER, "waits on you"),
    (Holder.AGENT, "agent takes it"),
    (Holder.ATTENTION, "needs attention"),
    (Holder.PEOPLE, "waits on people"),
    (Holder.ELSEWHERE, "waits elsewhere"),
    (Holder.POSTPONED, "postponed"),
    (Holder.NOBODY, "waits on nobody"),
)


@dataclass(frozen=True, slots=True)
class Condition:
    reason: str
    who: Who
    clears: str
    held: bool = False  # spec 091: the gate's record holds it (GATE_RETRY, GATE_IDLE, GATE_PAUSED)
    where: Holder | None = None  # S-094-4: a holder other than its who's
    step: Step | None = None  # S-117-1: the kind of step that clears it

    def __post_init__(self) -> None:
        """S-117-1: a condition the maintainer, an agent or a person clears names its step kind,
        and one an event clears or the gate's record holds names none"""
        stepped = self.who is not Who.EVENT and not self.held
        if stepped and self.step is None:
            raise ValueError(f"a condition {self.who.text} clears needs its step kind: {self.reason!r}")
        if not stepped and self.step is not None:
            raise ValueError(f"a condition an event clears or the gate holds has no step kind: {self.reason!r}")

    @property
    def holder(self) -> Holder:
        """S-094-4: attention when the gate's record holds it, else where, else its who's"""
        if self.held:
            return Holder.ATTENTION
        return self.where if self.where is not None else WHO_HOLDER[self.who]

    def record(self) -> dict[str, str | None]:
        return {
            "reason": self.reason,
            "who": self.who.value,
            "clears": self.clears,
            "holder": self.holder.value,
            "step_kind": None if self.step is None else self.step.value,  # S-117-3
        }


REPO = re.compile(r"[\w.-]+/[\w.-]+")  # S-153-1: an owner/name in REF's grammar
_HOME_REF = re.compile(r"#(?P<number>[1-9]\d*)")


@dataclass(frozen=True, slots=True, eq=False)
class ItemRef:
    """S-153-1, S-153-3: the one reference to an issue or pull request, owner/name#N. It refuses
    a repo outside REF's grammar or a number below 1 at construction, so it never holds a quote,
    a space or a #; equality, hash and order follow `key`, the repo compared case-blind, and its
    str keeps the repo as it was read"""

    repo: str
    number: int

    def __post_init__(self) -> None:
        if not isinstance(self.repo, str) or REPO.fullmatch(self.repo) is None:
            raise ReleaseError(f"{self.repo!r} is no owner/name repo")
        if isinstance(self.number, bool) or not isinstance(self.number, int) or self.number < 1:
            raise ReleaseError(f"{self.number!r} is no item number of {self.repo}")

    @classmethod
    def parse(cls, text: str, home: str | None = None) -> ItemRef:
        """owner/name#N, or #N as an item of home when a home repo is given; any other text,
        and #N with no home, is refused"""
        found = REF.fullmatch(text)
        if found is not None:
            return cls(found["repo"], int(found["number"]))
        own = _HOME_REF.fullmatch(text)
        if own is not None and home is not None:
            return cls(home, int(own["number"]))
        raise ReleaseError(f"{text!r} is no owner/name#N reference")

    @property
    def key(self) -> tuple[str, int]:
        return self.repo.casefold(), self.number

    def __eq__(self, other: object) -> bool:
        return isinstance(other, ItemRef) and self.key == other.key

    def __hash__(self) -> int:
        return hash(self.key)

    def __lt__(self, other: ItemRef) -> bool:
        return self.key < other.key

    def __le__(self, other: ItemRef) -> bool:
        return self.key <= other.key

    def __gt__(self, other: ItemRef) -> bool:
        return self.key > other.key

    def __ge__(self, other: ItemRef) -> bool:
        return self.key >= other.key

    def __str__(self) -> str:
        return f"{self.repo}#{self.number}"

    def shown(self, home: ItemRef | str) -> str:
        """#N in home's repo (an item's, or a repo's owner/name), else owner/name#N"""
        repo = home.repo if isinstance(home, ItemRef) else home
        return f"#{self.number}" if self.repo.casefold() == repo.casefold() else str(self)


@dataclass(frozen=True, slots=True)
class Waiter:
    """S-088-14: an open issue that waits on the item, its bucket, and the open items it waits on;
    S-104-7: its title from a read already made, None without one"""

    ref: ItemRef
    bucket: str
    waits_on: tuple[ItemRef, ...]
    title: str | None = None

    def record(self) -> dict[str, object]:
        return {
            "ref": str(self.ref),
            "bucket": self.bucket,
            "waits_on": [str(r) for r in self.waits_on],
            "title": self.title,
        }


@dataclass(frozen=True, slots=True)
class Item:
    """S-094-1: one open item's record: its line, the link it took it from, what it waits on,
    what waits on it, its umbrella, and the condition that places it"""

    number: int
    kind: Kind
    holder: Holder
    via: int | None
    accept: str | None
    why: str
    clears: str
    step: Step | None  # S-117-3: the step kind of the condition that places it
    waits_on: tuple[ItemRef, ...]  # S-153-4
    conditions: tuple[Condition, ...]
    blocks: tuple[Waiter, ...] = ()
    parent: ItemRef | None = None
    answer_by: str | None = None  # S-094-17: an open goal plan's answer date, from its PLAN_STATE row
    # S-149-1: the fields the walk reads, from the reads the listing makes; None without one
    title: str | None = None
    state: str | None = None  # triage_state.py's state of an issue; None for a pull request
    note: str | None = None  # that state's note, or for a pull request its watch row's
    row: str | None = None  # the watch row that names it (spec 141)
    tier: int | None = None  # that row's walk tier; None for a row no tier hands
    since: str | None = None  # its last activity, ISO in UTC: an issue's updated, a pull request's updatedAt

    def placing(self) -> dict[str, object]:
        """S-094-8, S-094-16, S-094-17: the keys --item adds to its explanation, the same as
        the summary's; its blocks come from its own walk (S-088-14)"""
        return {
            "holder": self.holder.value,
            "via": self.via,
            "accept": self.accept,
            "why": self.why,
            "clears": self.clears,
            "step_kind": None if self.step is None else self.step.value,
            "waits_on": [str(r) for r in self.waits_on],
            "parent": None if self.parent is None else str(self.parent),
            "answer_by": self.answer_by,
        }

    def record(self) -> dict[str, object]:
        return {
            "number": self.number,
            "kind": self.kind.value,
            **self.placing(),
            "blocks": [w.record() for w in self.blocks],
            "conditions": [c.record() for c in self.conditions],
        }


def own_holder(conditions: Sequence[Condition]) -> Holder:
    """S-091-5, S-091-6, S-094-5: the first holder in PRECEDENCE among its conditions'; nobody
    for none"""
    return min((c.holder for c in conditions), key=PRECEDENCE.index, default=Holder.NOBODY)


def placed[H](
    own: Mapping[int, H], links: Mapping[int, tuple[int, ...]], order: Sequence[H]
) -> dict[int, tuple[H, int | None]]:
    """S-091-7, S-094-2: each item's line, the first in order among its own and its links'
    lines, and the link it took it from (None for its own, which wins a tie); an item on a
    cycle of links counts by its own conditions alone, so every walk ends"""

    def reaches(start: int) -> bool:
        seen: set[int] = set()
        todo = list(links.get(start, ()))
        while todo:
            n = todo.pop()
            if n == start:
                return True
            if n not in seen:
                seen.add(n)
                todo.extend(links.get(n, ()))
        return False

    looped = {n for n in own if reaches(n)}
    found: dict[int, tuple[H, int | None]] = {}

    def line(n: int) -> H:
        if n not in found:
            best: tuple[H, int | None] = (own[n], None)
            for m in () if n in looped else links.get(n, ()):
                theirs = line(m)
                if order.index(theirs) < order.index(best[0]):
                    best = (theirs, m)
            found[n] = best
        return found[n][0]

    for n in own:
        line(n)
    return found


def carrier[H](lines: Mapping[int, tuple[H, int | None]], n: int) -> int:
    """S-094-7, S-146-3: the end of an item's chain, the item whose own condition places it, at
    the end of its via links; placed never leaves a cycle of via links"""
    via = lines[n][1]
    return n if via is None else carrier(lines, via)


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


# S-149-1: the start predicate's clauses whose holder spec 130 gives directly, by value, since the
# model imports Clause for types alone; blocker, stack, spec and revert come through an item
DIRECT_CLAUSES = frozenset({"veto", "claim", "wip", "questions"})


@dataclass(frozen=True, slots=True)
class ClauseHold:
    """S-149-1: the start predicate's clause that holds a reading (spec 130), and the open item of
    this repo its holder comes through (a blocker's, a stack's, a spec's, or a revert's), or None
    for a clause whose holder spec 130 gives directly (veto, claim, wip, questions) and for one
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
        state's or row's note, else the condition that places it"""
        for told in (self.reason, self.item.note):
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
    for ref in reading.item.waits_on:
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


@dataclass(frozen=True, slots=True, eq=False)
class LabelName:
    """Spec 151: a label's name as GitHub spells it. GitHub compares names without regard to
    case, so `key` is the one comparison of a label's name in the package, and two names are
    equal, and hash the same, when their keys are"""

    value: str

    def __post_init__(self) -> None:
        if not self.value:
            raise ValueError("a label's name is never empty")

    @property
    def key(self) -> str:
        return self.value.lower()

    def starts(self, prefix: str) -> bool:
        """Whether the name is one of a prefix's group: it starts with the prefix in any case and
        is longer than it (`Role:Maintainer` starts `role:`; `role:` alone doesn't)"""
        start = prefix.lower()
        return self.key.startswith(start) and len(self.key) > len(start)

    def __eq__(self, other: object) -> bool:
        return isinstance(other, LabelName) and self.key == other.key

    def __hash__(self) -> int:
        return hash(self.key)

    def __str__(self) -> str:
        return self.value


@dataclass(frozen=True, slots=True)
class Labels:
    """Spec 151: the labels one item carries, in the order GitHub listed them; `name in labels`
    takes a `str` or a `LabelName` and compares by key"""

    items: tuple[LabelName, ...] = ()

    @classmethod
    def of(cls, names: Iterable[str | LabelName]) -> Labels:
        return cls(tuple(n if isinstance(n, LabelName) else LabelName(n) for n in names))

    def __contains__(self, name: object) -> bool:
        if isinstance(name, str):
            name = LabelName(name) if name else None
        return isinstance(name, LabelName) and any(name == label for label in self.items)

    def __iter__(self) -> Iterator[LabelName]:
        return iter(self.items)

    def __len__(self) -> int:
        return len(self.items)

    def __bool__(self) -> bool:
        return bool(self.items)

    def prefixed(self, prefix: str) -> tuple[LabelName, ...]:
        """The labels that start the prefix, in order"""
        return tuple(label for label in self.items if label.starts(prefix))

    @property
    def names(self) -> tuple[str, ...]:
        """The names as GitHub spelled them"""
        return tuple(label.value for label in self.items)


# S-141-4, S-149-2: spec 141's `waiting` holder table, the one copy. An item no tier's row names
# reads `waiting`; an issue's holder is its state row's held_by (triage_state.py's one rule, read
# through the reading), a pull request's comes from the watch row that names it
WAITING: Mapping[str, Holder] = {
    "NEEDS_DECISION": Holder.MAINTAINER,
    "UNTRUSTED": Holder.MAINTAINER,
    "PRS_PARKED WITH_PERSON": Holder.PEOPLE,  # the maintainer's when labelled role:maintainer and assigned them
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
    labelled role:maintainer and assigned the maintainer (D-153); and whether a WAITS_ON target is
    another repo's"""

    row: str | None
    draft: bool = False
    maintainers: bool = False
    elsewhere: bool = False


# S-149-8: the row of a goal plan that waits on the maintainer's accept (its PLAN_STATE part PLAN_OPEN
# or PLAN_OVERDUE, S-094-17), which only the maintainer answers
PLAN_ROW = "PLAN_OPEN"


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
