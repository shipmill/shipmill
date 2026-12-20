"""Spec 146: the model layer's module (`docs/domain-inventory.md`, Layers). One declaration of who
holds an open item, of the open item's record, and of the rules that fill its holder and chain.

It reads and never writes: it imports nothing that reads GitHub, git or the host, and nothing
from the modules that build the record from the repo's facts (`item_status`, `queue`). An issue
line's holder rule, `held_by`, stays in `triage_state.py`, which computes it for its JSON line;
the package reads its value as a `Holder` (S-094-4, #2485), as spec 127 reads the state table.

Spec 151: it declares a label's name and the labels an item carries, the one place a label's name
is compared, case-blind as GitHub compares it.
"""

import dataclasses
import datetime as dt
import re
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum
from types import MappingProxyType
from typing import TYPE_CHECKING, Protocol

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
    GOAL = "goal"  # S-161-27: a goal of the repo's direction, an item of the cache (spec 161 section 8)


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
_SEGMENT = re.compile(r"[A-Za-z0-9._-]+")  # the characters GitHub allows in an owner or a repo name


def plain_part(part: str) -> bool:
    """One plain folder name: GitHub's characters, never `.` or `..`"""
    return part not in {".", ".."} and _SEGMENT.fullmatch(part) is not None


def is_plain_repo(repo: str) -> bool:
    """repo is owner/name by `app.repo_name`'s rule, each part a plain name by the cache's rule
    (#3178: the model's, so `agents` reads it without importing `app`)"""
    owner, slash, name = repo.partition("/")
    return bool(owner and slash and name) and "/" not in name and plain_part(owner) and plain_part(name)


_HOME_REF = re.compile(r"#(?P<number>[1-9]\d*)")
# S-161-27: a goal of a repo's direction as an item, `owner/name G-n`, or with a home `G-n`
_GOAL_REF = re.compile(r"(?P<repo>[\w.-]+/[\w.-]+) (?P<goal>G-[1-9]\d*)")
_HOME_GOAL = re.compile(r"G-[1-9]\d*")


@dataclass(frozen=True, slots=True, eq=False, init=False)
class ItemRef:
    """S-153-1, S-153-3: the one reference to an issue or pull request, owner/name#N. It refuses
    a repo outside REF's grammar or a number below 1 at construction, so it never holds a quote,
    a space or a #; equality, hash and order follow `key`, the repo compared case-blind, and its
    str keeps the repo as it was read. S-161-27: or a goal of the repo's direction, `owner/name
    G-n` (`ItemRef(repo, goal="G-3")`), which holds a goal id and no number: its `number` refuses,
    and a repo's goals order after its numbered items, by n"""

    repo: str
    item: int | str  # the issue or pull request's number, or the goal's id

    def __init__(self, repo: str, number: int | None = None, *, goal: str | None = None) -> None:
        if not isinstance(repo, str) or REPO.fullmatch(repo) is None:
            raise ReleaseError(f"{repo!r} is no owner/name repo")
        if (number is None) == (goal is None):
            raise ReleaseError(f"an item of {repo} holds a number or a goal id, not {number!r} and {goal!r}")
        if goal is not None:
            if not isinstance(goal, str) or GOAL_ID.fullmatch(goal) is None:
                raise ReleaseError(f"{goal!r} is no goal id G-n of {repo}")
            item: int | str = goal
        elif isinstance(number, bool) or not isinstance(number, int) or number < 1:
            raise ReleaseError(f"{number!r} is no item number of {repo}")
        else:
            item = number
        object.__setattr__(self, "repo", repo)
        object.__setattr__(self, "item", item)

    @classmethod
    def parse(cls, text: str, home: str | None = None, *, goals: bool = False) -> ItemRef:
        """owner/name#N, or #N as an item of home when a home repo is given; any other text, and
        #N with no home, is refused. S-161-27: with goals, also owner/name G-n, or G-n with a
        home; a reader of an issue or pull request (a marker's ref keys, `chains`) parses without
        goals, so a goal's id there is refused as before"""
        found = REF.fullmatch(text)
        if found is not None:
            return cls(found["repo"], int(found["number"]))
        own = _HOME_REF.fullmatch(text)
        if own is not None and home is not None:
            return cls(home, int(own["number"]))
        if not goals:
            raise ReleaseError(f"{text!r} is no owner/name#N reference")
        goal = _GOAL_REF.fullmatch(text)
        if goal is not None:
            return cls(goal["repo"], goal=goal["goal"])
        if _HOME_GOAL.fullmatch(text) is not None and home is not None:
            return cls(home, goal=text)
        raise ReleaseError(f"{text!r} is no owner/name#N or owner/name G-n reference")

    @property
    def goal(self) -> str | None:
        """The goal id of a goal's ref; None for an issue or pull request"""
        return self.item if isinstance(self.item, str) else None

    @property
    def number(self) -> int:
        """The issue or pull request's number; a goal's ref holds none and refuses"""
        if isinstance(self.item, str):
            raise ReleaseError(f"{self} is a goal: it has no issue or pull request number")
        return self.item

    @property
    def key(self) -> tuple[str, int | str]:
        return self.repo.casefold(), self.item

    @property
    def order(self) -> tuple[str, int, int]:
        """A repo's numbered items by number, then its goals by n (G-2 before G-10)"""
        if isinstance(self.item, str):
            return self.repo.casefold(), 1, int(self.item[2:])
        return self.repo.casefold(), 0, self.item

    def __eq__(self, other: object) -> bool:
        return isinstance(other, ItemRef) and self.key == other.key

    def __hash__(self) -> int:
        return hash(self.key)

    def __lt__(self, other: ItemRef) -> bool:
        return self.order < other.order

    def __le__(self, other: ItemRef) -> bool:
        return self.order <= other.order

    def __gt__(self, other: ItemRef) -> bool:
        return self.order > other.order

    def __ge__(self, other: ItemRef) -> bool:
        return self.order >= other.order

    def __repr__(self) -> str:
        if isinstance(self.item, str):
            return f"ItemRef(repo={self.repo!r}, goal={self.item!r})"
        return f"ItemRef(repo={self.repo!r}, number={self.item!r})"

    def __str__(self) -> str:
        if isinstance(self.item, str):
            return f"{self.repo} {self.item}"
        return f"{self.repo}#{self.item}"

    def shown(self, home: ItemRef | str) -> str:
        """#N or G-n in home's repo (an item's, or a repo's owner/name), else its full form"""
        repo = home.repo if isinstance(home, ItemRef) else home
        if self.repo.casefold() != repo.casefold():
            return str(self)
        return self.item if isinstance(self.item, str) else f"#{self.item}"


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
    """S-094-1: one open item's record: its line, the link it took it from, what waits on it,
    and the condition that places it. S-158-30: it holds its facts as GitHub holds them,
    `facts` (its number, kind, title, what it waits on, its umbrella, its last activity), and
    declares none of their fields: it adds only what is derived from them"""

    facts: ItemFacts
    holder: Holder
    via: int | None
    accept: str | None
    why: str
    clears: str
    step: Step | None  # S-117-3: the step kind of the condition that places it
    conditions: tuple[Condition, ...]
    blocks: tuple[Waiter, ...] = ()
    answer_by: str | None = None  # S-094-17: an open goal plan's answer date, its PLAN_STATE row's or derive's
    # S-149-1: the fields the walk reads, from the reads the listing makes; None without one
    state: str | None = None  # triage_state.py's state of an issue; None for a pull request
    note: str | None = None  # that state's note, or for a pull request its watch row's
    row: str | None = None  # the watch row that names it (spec 141)
    tier: int | None = None  # that row's walk tier; None for a row no tier hands

    @property
    def number(self) -> int:
        """Its facts' number, as `Reading.number` reads it: no field of its own"""
        return self.facts.ref.number

    @property
    def kind(self) -> Kind:
        """Its facts' kind: no field of its own"""
        return self.facts.kind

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
            "waits_on": [str(r) for r in self.facts.waits_on],
            "parent": None if self.facts.parent is None else str(self.facts.parent),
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
DIRECT_CLAUSES = frozenset({"veto", "claim", "wip", "questions", "hold"})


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


# #3119: the triage states whose note lists what the item links rather than says what moves it,
# each with the condition that moves it: NEEDS_PR's note is its linked pull requests and their
# states (`#P:merged(part)`), kept for the state listing and never read as what clears it
NOTE_LISTS: Mapping[str, str] = MappingProxyType({"NEEDS_PR": "a pull request that closes it"})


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
        state's or row's note, else the condition that places it. A state whose note only lists
        (NOTE_LISTS) clears by its condition: NEEDS_PR's linked pulls never read as one (#3119)"""
        for told in (self.reason, None if self.item.state in NOTE_LISTS else self.item.note):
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


@dataclass(frozen=True, slots=True, eq=False)
class LabelName:
    """Spec 151: a label's name as GitHub spells it. GitHub compares names without regard to
    case, so `key` is the one comparison of a label's name in the package, and two names are
    equal, and hash the same, when their keys are"""

    value: str

    def __post_init__(self) -> None:
        if not isinstance(self.value, str):
            raise ValueError(f"a label's name is text, got {self.value!r}")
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


# Spec 158: an item's facts as GitHub holds them, the read path that gives them, and `derive`, which
# turns them, the gate's own state and the clock into readings. Nothing here reads GitHub, git or
# the host: the item cache (`item_cache`, an adapter) implements `ItemSource` over SQLite


class LinkKind(StrEnum):
    """S-158-25: the relations between items, each one relation field of `ItemFacts`, whatever
    form GitHub holds it in (the first part of the inventory's Part 5 step 6, Wait)"""

    WAITS_ON = "waits_on"  # the items it waits on: a blocked-by relation, a Depends on line, a hold
    PARENT = "parent"  # its sub-issue parent
    CHILD = "child"  # its sub-issues, the reverse of a child's parent
    CLOSES = "closes"  # the pull requests that close an issue


GOAL_ID = re.compile(r"G-[1-9]\d*")
NON_GOAL_ID = re.compile(r"N-[1-9]\d*")  # #2924: a non-goal of the direction, as a Won't fix names it


@dataclass(frozen=True, slots=True)
class GoalRef:
    """S-106-25, S-158-25: a goal of the direction by its id, as given (the item `status --item`
    names, or an issue's `Serves: G-n` line); moved here from `item_status`"""

    given: str
    goal: str

    def __post_init__(self) -> None:
        if not isinstance(self.goal, str) or GOAL_ID.fullmatch(self.goal) is None:
            raise ReleaseError(f"{self.goal!r} is no goal id G-n")

    @classmethod
    def parse(cls, text: str) -> GoalRef:
        """G-n, with no space around it; any other text is refused"""
        return cls(text, text)

    def __str__(self) -> str:
        return self.goal


class Association(StrEnum):
    """An author's association with the repo, as GitHub's `authorAssociation` gives it"""

    OWNER = "OWNER"
    MEMBER = "MEMBER"
    COLLABORATOR = "COLLABORATOR"
    CONTRIBUTOR = "CONTRIBUTOR"
    FIRST_TIME_CONTRIBUTOR = "FIRST_TIME_CONTRIBUTOR"
    FIRST_TIMER = "FIRST_TIMER"
    MANNEQUIN = "MANNEQUIN"
    NONE = "NONE"


# A login is GitHub's fact, so its shape is checked loosely: today's sign-up grammar refuses
# what GitHub still serves (a legacy login's trailing hyphen or `--`, an Enterprise Managed
# User's `<handle>_<shortcode>`, #2926). 1 to 39 characters, a Bot's with `[bot]`, and none
# that a login never holds: whitespace, a control character, `@`, `/`, or a bracket
PERSON = re.compile(r"[^\s\x00-\x1f\x7f@/\[\]]{1,39}")  # a person's login: LOGIN without a Bot's [bot]
LOGIN = re.compile(PERSON.pattern + r"(?:\[bot\])?")
# A login read in prose, a bare @login or a legacy relay's `Decision by @login`: by a login's own
# characters, a legacy login's trailing or doubled '-' and a managed user's '_' included (#2926),
# since LOGIN's loose class would take the punctuation after it (#2934)
MENTIONED = r"[A-Za-z0-9][A-Za-z0-9_-]{0,38}"


@dataclass(frozen=True, slots=True)
class Author:
    """Who wrote an item or a marker: a login as GitHub spells it (`ghost` for a deleted
    account, a Bot's with `[bot]`), its association, and whether GitHub gave it as a Bot (its
    `__typename`: a User named like a Bot is none, D-30). Whether it is trusted is the reader's
    rule (D-16), never a fact"""

    login: str
    association: Association
    bot: bool = False

    def __post_init__(self) -> None:
        if not isinstance(self.login, str) or LOGIN.fullmatch(self.login) is None:
            raise ReleaseError(f"{self.login!r} is no GitHub login")
        if not isinstance(self.association, Association):
            raise ReleaseError(f"{self.association!r} is no author association")
        if not isinstance(self.bot, bool):
            raise ReleaseError(f"whether {self.login} is a Bot is true or false, got {self.bot!r}")


def _moment(value: object, what: str) -> None:
    if not isinstance(value, dt.datetime) or value.utcoffset() != dt.timedelta(0):
        raise ReleaseError(f"{what} is a time in UTC, got {value!r}")


def _refs(value: object, what: str) -> None:
    if not isinstance(value, tuple) or not all(isinstance(r, ItemRef) for r in value):
        raise ReleaseError(f"{what} is a tuple of item references, got {value!r}")
    if len(set(value)) != len(value):
        raise ReleaseError(f"{what} names an item twice: {', '.join(map(str, value))}")


# Spec 160 section 6, D-199, D-206: nothing is migrated to the grammar. A text of shipmill's own
# whose agent marker has no visible line right above it, created and last edited before this
# cutoff, was written before spec 160's writers: a legacy text, holding no marker and no malformed
# line. The App-author half of the rule (where the App is set) is each read's own D-62 check,
# which already makes a text by anyone else a person's. The cutoff is the latest of 0.337.0's
# PyPI upload (13:49:11.968Z), #3055's merge (15:18:24Z), which stops an older shipmill in this
# repo, and the newest text of that shape a scan found by the App (15:11:37Z, by 0.336.0, #3054);
# from it on, a text of that shape is MARKER_MALFORMED. None reads every such text as legacy
# (`is_legacy`'s cutoff), as it did until this was set (D-204)
LEGACY_CUTOFF: dt.datetime | None = dt.datetime(2026, 12, 17, 15, 18, 24, tzinfo=dt.UTC)


def is_legacy(
    own: bool,
    marks: Sequence[Marker],
    at: dt.datetime,
    edited: dt.datetime | None,
    cutoff: dt.datetime | None = LEGACY_CUTOFF,
) -> bool:
    """S-160-29, S-160-36 (D-199, D-204): whether a text is a legacy text: shipmill's own, its
    agent marker read as no pair (no `agent` marker among its markers: the line has no visible
    line, or one that isn't its own), and created and last edited before ``cutoff``
    (`LEGACY_CUTOFF`; None, any time)"""
    old = cutoff is None or (edited or at) < cutoff
    return own and not any(m.kind == AGENT_KIND for m in marks) and old


@dataclass(frozen=True, slots=True)
class Remark:
    """S-160-18: one comment of an item as a read gave it, never its text: its native facts (its
    databaseId and lastEditedAt, None where the read didn't give them, its author and its time),
    whether it is shipmill's own (D-62: the agent marker on a line of its own, by the App where
    set), and its markers and malformed lines as `marker_text.parse` read them, which only
    shipmill's own comment holds (S-160-6). What a marker says is its kind's keys, read by each
    reader through `model.MARKS`; which comment counts stays the reader's rule (D-16)"""

    author: Author
    at: dt.datetime
    agent: bool = False
    id: int | None = None
    edited: dt.datetime | None = None
    marks: tuple[Marker, ...] = ()
    malformed: tuple[Malformed, ...] = ()

    def __post_init__(self) -> None:
        _moment(self.at, "a comment's time")
        if self.id is not None and (type(self.id) is not int or self.id < 1):
            raise ReleaseError(f"a comment's databaseId is a whole number from 1, got {self.id!r}")
        if self.edited is not None:
            _moment(self.edited, "a comment's edited time")
        if not isinstance(self.agent, bool):
            raise ReleaseError(f"whether a comment is shipmill's own is true or false, got {self.agent!r}")
        if not isinstance(self.marks, tuple) or not all(isinstance(m, Marker) for m in self.marks):
            raise ReleaseError(f"a comment's marks are Markers, got {self.marks!r}")
        if not isinstance(self.malformed, tuple) or not all(isinstance(m, Malformed) for m in self.malformed):
            raise ReleaseError(f"a comment's malformed lines are Malformed, got {self.malformed!r}")
        if not self.agent and (self.marks or self.malformed):
            raise ReleaseError("a person's comment holds no marker (S-160-6)")
        if self.legacy:  # D-199: a legacy text holds no marker and no malformed line, for every reader
            object.__setattr__(self, "marks", ())
            object.__setattr__(self, "malformed", ())

    @property
    def legacy(self) -> bool:
        """S-160-29 (D-199): whether the comment is a legacy text of shipmill's own (`is_legacy`)"""
        return is_legacy(self.agent, self.marks, self.at, self.edited)

    @property
    def opening(self) -> Marker | None:
        """The marker of the pair that opens the comment (`MarkSpot.head`), which says what the
        comment is; None for a person's comment, one no pair opens, or one whose opening pair is
        malformed"""
        return opening(self.marks)


def opening(marks: Sequence[Marker]) -> Marker | None:
    """The marker among a text's markers whose pair opened the text (`MarkSpot.head`), as
    `marker_text.opening`'s first pair; None when none did"""
    return next((m for m in marks if m.spot is not None and m.spot.head), None)


class MergeState(StrEnum):
    """A pull request's `mergeStateStatus`, as GitHub gives it"""

    BEHIND = "BEHIND"
    BLOCKED = "BLOCKED"
    CLEAN = "CLEAN"
    DIRTY = "DIRTY"
    DRAFT = "DRAFT"
    HAS_HOOKS = "HAS_HOOKS"
    UNKNOWN = "UNKNOWN"
    UNSTABLE = "UNSTABLE"


class Rollup(StrEnum):
    """The state of a pull request head's check rollup (`statusCheckRollup.state`)"""

    SUCCESS = "SUCCESS"
    FAILURE = "FAILURE"
    PENDING = "PENDING"
    ERROR = "ERROR"
    EXPECTED = "EXPECTED"


SHA = re.compile(r"[0-9a-f]{40}")


@dataclass(frozen=True, slots=True)
class PullFacts:
    """A pull request's own facts: its head commit (`headRefOid`), its base branch, whether it is
    a draft, its merge state, its head's check rollup (None when its head has no checks), and
    whether its head is in another repo, a fork (`isCrossRepository`, #2939)"""

    head: str
    base: str
    draft: bool
    merge: MergeState
    rollup: Rollup | None = None
    fork: bool = False

    def __post_init__(self) -> None:
        if not isinstance(self.head, str) or SHA.fullmatch(self.head) is None:
            raise ReleaseError(f"a pull request's head is a 40-digit commit sha, got {self.head!r}")
        if not isinstance(self.base, str) or not self.base:
            raise ReleaseError(f"a pull request's base is a branch name, got {self.base!r}")
        if not isinstance(self.fork, bool):
            raise ReleaseError(f"whether a pull request's head is a fork is true or false, got {self.fork!r}")


class PullState(StrEnum):
    """A pull request's `state`, as GitHub gives it"""

    OPEN = "OPEN"
    CLOSED = "CLOSED"
    MERGED = "MERGED"


class PullLink(StrEnum):
    """#2920: how a pull request of the repo names the issue it links to, as the triage read tells
    them apart (linked_prs): a closer or one linked by hand, or a part it builds alone"""

    WHOLE = "whole"  # GitHub's willCloseTarget, a closing reference GitHub links, or linked by hand
    PART = "part"  # its `item part_of=` pair or a person's `read part_of=` naming it, no closer


@dataclass(frozen=True, slots=True)
class LinkedPull:
    """#2920: one pull request of the issue's own repo its timeline links, by a cross-reference or
    by hand, never its text: its number, state, how it names the issue (None for a mention
    alone), whether its body's first line is `Spec for` naming the issue (spec 126), its author
    (the association the cross-reference gives, NONE for one linked by hand alone; None when the
    read gave none), whether it is a draft, its labels, and when it merged and closed, as GitHub
    gave them (None when unread). Whether its author is trusted is the reader's rule (D-16)"""

    number: int
    state: PullState
    link: PullLink | None = None
    spec: bool = False
    author: Author | None = None
    draft: bool = False
    labels: Labels = Labels()
    merged_at: str | None = None
    closed_at: str | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.number, int) or isinstance(self.number, bool) or self.number < 1:
            raise ReleaseError(f"a pull request's number is a positive integer, got {self.number!r}")
        if not isinstance(self.state, PullState):
            raise ReleaseError(f"#{self.number}: {self.state!r} is no pull request state")
        if self.link is not None and not isinstance(self.link, PullLink):
            raise ReleaseError(f"#{self.number}: {self.link!r} is no pull request link")
        if not isinstance(self.spec, bool) or not isinstance(self.draft, bool):
            raise ReleaseError(f"#{self.number}: whether it is a spec or a draft is true or false")
        if self.author is not None and not isinstance(self.author, Author):
            raise ReleaseError(f"#{self.number}: {self.author!r} is no author")
        _stamp(self.merged_at, f"#{self.number}'s merged_at")
        _stamp(self.closed_at, f"#{self.number}'s closed_at")


class Closed(StrEnum):
    """#2921: how a closed item closed, as GitHub gives it: an issue's `stateReason`, or whether
    a pull request merged"""

    COMPLETED = "COMPLETED"
    NOT_PLANNED = "NOT_PLANNED"
    DUPLICATE = "DUPLICATE"
    MERGED = "MERGED"
    UNMERGED = "UNMERGED"


PULL_CLOSES = frozenset({Closed.MERGED, Closed.UNMERGED})
COMMIT_OID = re.compile(r"[0-9a-f]{4,40}")  # a commit's object id, abbreviated or whole


@dataclass(frozen=True, slots=True)
class CloseEvent:
    """#2921: an item's last close as its timeline gives it, never a commit's message: when
    (None when the read gave no time), who closed it as login() spells it, and what closed it,
    a pull request by its number or a commit by its abbreviated id, or neither for a close by
    hand"""

    at: dt.datetime | None
    actor: str
    pull: int | None = None
    commit: str | None = None

    def __post_init__(self) -> None:
        if self.at is not None:
            _moment(self.at, "a close's time")
        if not isinstance(self.actor, str) or LOGIN.fullmatch(self.actor) is None:
            raise ReleaseError(f"{self.actor!r} is no GitHub login")
        if self.pull is not None and (type(self.pull) is not int or self.pull < 1):
            raise ReleaseError(f"a closing pull request is a number, got {self.pull!r}")
        if self.commit is not None and (not isinstance(self.commit, str) or COMMIT_OID.fullmatch(self.commit) is None):
            raise ReleaseError(f"a closing commit is its object id, got {self.commit!r}")
        if self.pull is not None and self.commit is not None:
            raise ReleaseError("a close has one closer, a pull request or a commit")


UPGRADE_ID = re.compile(r"[a-z][a-z0-9]*(?:-[a-z0-9]+)*")  # a config upgrade's id (D-30)
STAMP = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|\+00:00)")


def _stamp(value: object, what: str) -> None:
    if value is not None and (not isinstance(value, str) or STAMP.fullmatch(value) is None):
        raise ReleaseError(f"{what} is an ISO time in UTC as GitHub gives it, got {value!r}")


@dataclass(frozen=True, slots=True)
class ItemFacts:
    """S-158-1, S-158-2: one item's facts as GitHub holds them, and nothing derived: no state,
    holder, chain, walk reading, verdict, trust or due time, and never a body's or a comment's
    text. Its relation fields (`waits_on`, `parent`, `children`, `closes`) are the item's links,
    whatever form filled them (S-158-25). `updated_at` and `closed_at` are as GitHub gave them;
    a reading that read no more than an item's number and kind leaves the rest empty"""

    ref: ItemRef
    kind: Kind
    open: bool = True
    title: str | None = None
    updated_at: str | None = None
    closed_at: str | None = None
    project: ItemRef | None = None  # the project or opportunity it belongs to
    waits_on: tuple[ItemRef, ...] = ()  # S-153-4
    blocked_by: tuple[ItemRef, ...] = ()  # #2921: of waits_on, the forge's blocked-by relations
    parent: ItemRef | None = None
    children: tuple[ItemRef, ...] = ()
    closes: tuple[ItemRef, ...] = ()  # an issue's: the pull requests that close it
    labels: Labels = Labels()
    author: Author | None = None
    comments: tuple[Remark, ...] = ()  # oldest first, as the read gives them
    pull: PullFacts | None = None  # a pull request's alone
    pulls: tuple[LinkedPull, ...] = ()  # #2920: an issue's: the pull requests of its repo its timeline links
    assignees: tuple[str, ...] = ()  # #2922: the logins it is assigned to, as GitHub gives them
    milestone: str | None = None  # #2922: its milestone's title (spec 022)
    closed_as: Closed | None = None  # #2921: how it closed; None while open or when the read gave none
    close: CloseEvent | None = None  # #2921: a closed item's last close, when the read gave it
    child_count: int | None = None  # #2921: how many sub-issues the forge counts, when the read gave it
    body: TextFacts | None = None  # spec 160 part 3: its body's native facts and markers; None unread

    def __post_init__(self) -> None:
        if self.body is not None and (not isinstance(self.body, TextFacts) or self.body.of.id is not None):
            raise ReleaseError(f"{self.ref}'s body is the TextFacts of its body, got {self.body!r}")
        if not isinstance(self.ref, ItemRef):
            raise ReleaseError(f"an item's facts are keyed by its ItemRef, got {self.ref!r}")
        if not isinstance(self.kind, Kind):
            raise ReleaseError(f"{self.ref}: {self.kind!r} is no item kind")
        _stamp(self.updated_at, f"{self.ref}'s updated_at")
        _stamp(self.closed_at, f"{self.ref}'s closed_at")
        if self.open and self.closed_at is not None:
            raise ReleaseError(f"{self.ref}: an open item has no closed_at")
        for what, refs in (("waits_on", self.waits_on), ("children", self.children), ("closes", self.closes)):
            _refs(refs, f"{self.ref}'s {what}")
            if self.ref in refs:
                raise ReleaseError(f"{self.ref}'s {what} names the item itself")
        if self.parent is not None and (not isinstance(self.parent, ItemRef) or self.parent == self.ref):
            raise ReleaseError(f"{self.ref}'s parent is another item's ItemRef, got {self.parent!r}")
        if self.pull is not None and self.kind is not Kind.PULL:
            raise ReleaseError(f"{self.ref}: only a pull request has a head")
        if self.kind is Kind.PULL and (self.closes or self.children):
            raise ReleaseError(f"{self.ref}: a pull request has no sub-issues and no closers")
        _refs(self.blocked_by, f"{self.ref}'s blocked_by")
        if not set(self.blocked_by) <= set(self.waits_on):
            raise ReleaseError(f"{self.ref}: a blocked-by relation's item is not in waits_on")
        if self.pulls and self.kind is not Kind.ISSUE:
            raise ReleaseError(f"{self.ref}: only an issue links pull requests")
        numbers = [p.number for p in self.pulls if isinstance(p, LinkedPull)]
        if len(numbers) != len(self.pulls) or len(set(numbers)) != len(numbers):
            raise ReleaseError(f"{self.ref}: its linked pull requests are LinkedPulls, each once")
        if not isinstance(self.assignees, tuple) or not all(
            isinstance(a, str) and LOGIN.fullmatch(a) is not None for a in self.assignees
        ):
            raise ReleaseError(f"{self.ref}: its assignees are GitHub logins, got {self.assignees!r}")
        if self.milestone is not None and (not isinstance(self.milestone, str) or not self.milestone):
            raise ReleaseError(f"{self.ref}: its milestone is a title, got {self.milestone!r}")
        if self.closed_as is not None:
            if not isinstance(self.closed_as, Closed) or self.open:
                raise ReleaseError(f"{self.ref}: how it closed is said of a closed item, got {self.closed_as!r}")
            if (self.closed_as in PULL_CLOSES) != (self.kind is Kind.PULL):
                raise ReleaseError(f"{self.ref}: a {self.kind.value} doesn't close as {self.closed_as.value}")
        if self.close is not None and (not isinstance(self.close, CloseEvent) or self.open):
            raise ReleaseError(f"{self.ref}: a close is said of a closed item, got {self.close!r}")
        if self.child_count is not None and (type(self.child_count) is not int or self.child_count < 0):
            raise ReleaseError(f"{self.ref}: a sub-issue count is a whole number, got {self.child_count!r}")

    @property
    def number(self) -> int:
        return self.ref.number

    @property
    def since(self) -> str | None:
        """Its last activity, ISO in UTC: an issue's updated, a pull request's updatedAt"""
        return self.updated_at


@dataclass(frozen=True, slots=True)
class Known:
    """S-158-5: what the read path answers for one item: its facts and when they were read from
    GitHub, in UTC"""

    facts: ItemFacts
    read_at: dt.datetime

    def __post_init__(self) -> None:
        _moment(self.read_at, f"{self.facts.ref}'s read_at")


@dataclass(frozen=True, slots=True)
class Unread:
    """S-158-17: an item the read path couldn't read from GitHub, and why, in one line"""

    ref: ItemRef
    why: str

    def __post_init__(self) -> None:
        if not self.why or "\n" in self.why:
            raise ReleaseError(f"{self.ref}: why a read failed is one line")


# D-211, S-161-32: a read's age bound that takes what the cache keeps as it is, at any age: a row it
# has answers, a repo is never list-read for staleness, and only what it doesn't have is read
AS_IS = dt.timedelta.max


class ItemSource(Protocol):
    """S-158-5, S-158-24: the one way a package module asks for items' facts. `item_cache.Cache`
    implements it over SQLite; tests hand a fake. A reader takes an `ItemSource` and never imports
    `item_cache` or `sqlite3`"""

    def read(
        self, refs: Sequence[ItemRef], *, max_age: dt.timedelta, list_age: dt.timedelta | None = None
    ) -> Mapping[ItemRef, Known | Unread]:
        """Each ref's facts no older than max_age: a repo whose `listed_at` is older than list_age,
        which defaults to max_age (S-161-15), is list-read first (spec 158, section 2), a row read
        longer than max_age ago is missing, and a missing one is read from GitHub and written;
        max_age 0 reads every ref again. D-211: list_age `AS_IS` lists no repo, and max_age
        `AS_IS` serves a row of any age. An item GitHub couldn't give is `Unread`"""
        ...

    def listed_at(self, repo: str) -> dt.datetime | None:
        """The start, less the cursor's overlap, of that repo's last list read; None for none"""
        ...

    def forget(self, refs: Iterable[ItemRef]) -> None:
        """Drop the rows of these items, leaving a tombstone each, so the next read reads them"""
        ...


class ItemWrites(ItemSource, Protocol):
    """Spec 158 section 11: an `ItemSource` that follows shipmill's own writes, the one
    `operations.settle` takes; a reader that only reads (a triage read's facts) is no such source"""

    def apply(self, changes: Sequence[Change]) -> frozenset[ItemRef]:
        """Spec 158 section 11 (S-158-32, S-158-35): follow shipmill's own writes, in one
        transaction: each item's row whose every change applies becomes `apply_change` over its
        facts, keeping its `read_at` and `updated_at` and leaving a tombstone; any other row of an
        item a change names is dropped as `forget` drops it, and the repo's kept listing follows
        the changes or is dropped. The items whose rows it updated or wrote; none for a source
        that can't write"""
        ...


# -- spec 158 section 11 (D-217): what a write of shipmill's own names, so the cache follows it --

# a comment's wait record: a pull request's wait (pull_depends), an issue's only while it carries text-wait
_WAITS_ON_KIND = "waits-on"


def _url(value: object, what: str) -> None:
    if not isinstance(value, str) or not value.startswith("https://"):
        raise ReleaseError(f"{what} is GitHub's https URL, got {value!r}")


def _ref(value: object, what: str) -> None:
    if not isinstance(value, ItemRef):
        raise ReleaseError(f"{what} is an ItemRef, got {value!r}")


@dataclass(frozen=True, slots=True)
class Commented:
    """S-158-32: a comment the write posted, from the text it sent and GitHub's answer to it: the
    comment's databaseId, its author as the answer gives them, the text, when it was created, and
    its URL"""

    ref: ItemRef
    id: int
    author: Author
    body: str
    at: dt.datetime
    url: str

    def __post_init__(self) -> None:
        _ref(self.ref, "a comment's item")
        if type(self.id) is not int or self.id < 1:
            raise ReleaseError(f"a comment's id is a whole number from 1, got {self.id!r}")
        if not isinstance(self.author, Author) or not isinstance(self.body, str):
            raise ReleaseError(f"a comment is a text by an Author, got {self.author!r}")
        _moment(self.at, "a comment's time")
        _url(self.url, "a comment's URL")


@dataclass(frozen=True, slots=True)
class CommentEdited:
    """S-158-32: a comment the write rewrote, by its id: the new text, when GitHub says it was
    edited, and its URL"""

    ref: ItemRef
    id: int
    body: str
    edited: dt.datetime
    url: str

    def __post_init__(self) -> None:
        _ref(self.ref, "an edited comment's item")
        if type(self.id) is not int or self.id < 1:
            raise ReleaseError(f"a comment's id is a whole number from 1, got {self.id!r}")
        if not isinstance(self.body, str):
            raise ReleaseError(f"an edited comment's text is text, got {self.body!r}")
        _moment(self.edited, "a comment's edited time")
        _url(self.url, "a comment's URL")


@dataclass(frozen=True, slots=True)
class Labelled:
    """S-158-32: labels the write added and removed, and the item's labels as GitHub's answer
    lists them; None where the write's answer gave none, its labels then the row's plus the added
    less the removed"""

    ref: ItemRef
    added: tuple[LabelName, ...] = ()
    removed: tuple[LabelName, ...] = ()
    labels: Labels | None = None

    def __post_init__(self) -> None:
        _ref(self.ref, "a labelled item")
        for what, names in (("added", self.added), ("removed", self.removed)):
            if not isinstance(names, tuple) or not all(isinstance(n, LabelName) for n in names):
                raise ReleaseError(f"the labels {what} are LabelNames, got {names!r}")
        if set(self.added) & set(self.removed):
            raise ReleaseError(f"{self.ref}: a label is added or removed, not both")
        if self.labels is not None and not isinstance(self.labels, Labels):
            raise ReleaseError(f"{self.ref}: GitHub's labels are Labels, got {self.labels!r}")

    def on(self, labels: Labels) -> Labels:
        """The item's labels once the write moved them from labels: GitHub's answer's, else these"""
        if self.labels is not None:
            return self.labels
        kept = [label for label in labels if label not in self.removed]
        return Labels((*kept, *(label for label in self.added if label not in kept)))


@dataclass(frozen=True, slots=True)
class ItemClosed:
    """S-158-32: a close the write made, from GitHub's answer to it: when it closed and who
    closed it (each None where the write's answer gave none, as `gh issue close` gives none), and
    how (`model.Closed`, which names how a closed item closed; None where the answer gave none). A
    close with no time or no closer applies to no row and drops the kept listing (S-158-35)"""

    ref: ItemRef
    at: dt.datetime | None
    actor: str | None
    reason: Closed | None = None

    def __post_init__(self) -> None:
        _ref(self.ref, "a closed item")
        if self.at is not None:
            _moment(self.at, "a close's time")
        if self.actor is not None and (not isinstance(self.actor, str) or LOGIN.fullmatch(self.actor) is None):
            raise ReleaseError(f"{self.actor!r} is no GitHub login")
        if self.reason is not None and not isinstance(self.reason, Closed):
            raise ReleaseError(f"how {self.ref} closed is a Closed, got {self.reason!r}")


@dataclass(frozen=True, slots=True)
class Reopened:
    """S-158-34: an item the write reopened; its row and its repo's kept listing are dropped"""

    ref: ItemRef

    def __post_init__(self) -> None:
        _ref(self.ref, "a reopened item")


@dataclass(frozen=True, slots=True)
class Created:
    """S-158-32: an item the write filed, from the text it sent and GitHub's answer: its kind,
    title, body, labels, assignees, author, when it was created and updated, and its URL; a fact
    the answer lacked is None, and its item then gets no row"""

    ref: ItemRef
    kind: Kind
    title: str
    url: str
    body: str | None = None
    labels: Labels = Labels()
    author: Author | None = None
    at: dt.datetime | None = None
    updated: dt.datetime | None = None
    assignees: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        _ref(self.ref, "a created item")
        if not isinstance(self.kind, Kind) or not isinstance(self.title, str):
            raise ReleaseError(f"{self.ref}: a created item has a kind and a title")
        _url(self.url, f"{self.ref}'s URL")
        if self.body is not None and not isinstance(self.body, str):
            raise ReleaseError(f"{self.ref}'s body is text, got {self.body!r}")
        if not isinstance(self.labels, Labels):
            raise ReleaseError(f"{self.ref}'s labels are Labels, got {self.labels!r}")
        if self.author is not None and not isinstance(self.author, Author):
            raise ReleaseError(f"{self.ref}'s author is an Author, got {self.author!r}")
        for what, at in (("created", self.at), ("updated", self.updated)):
            if at is not None:
                _moment(at, f"when {self.ref} was {what}")
        if not isinstance(self.assignees, tuple) or not all(
            isinstance(a, str) and LOGIN.fullmatch(a) is not None for a in self.assignees
        ):
            raise ReleaseError(f"{self.ref}: its assignees are GitHub logins, got {self.assignees!r}")


def _link(ref: object, other: object, kind: object) -> None:
    _ref(ref, "a linked item")
    _ref(other, "a linked item")
    if ref == other:
        raise ReleaseError(f"{ref} is linked to another item, not to itself")
    if not isinstance(kind, LinkKind) or kind is LinkKind.CLOSES:
        raise ReleaseError(f"a write links by waits_on, child or parent, got {kind!r}")


@dataclass(frozen=True, slots=True)
class Linked:
    """S-158-32: a relation the write made: `ref` waits on `other` (`LinkKind.WAITS_ON`, a
    blocked-by relation), or has it as its sub-issue (`CHILD`) or its parent (`PARENT`)"""

    ref: ItemRef
    other: ItemRef
    kind: LinkKind = LinkKind.WAITS_ON

    def __post_init__(self) -> None:
        _link(self.ref, self.other, self.kind)


@dataclass(frozen=True, slots=True)
class Unlinked:
    """S-158-32: a relation the write removed, as `Linked` names one"""

    ref: ItemRef
    other: ItemRef
    kind: LinkKind = LinkKind.WAITS_ON

    def __post_init__(self) -> None:
        _link(self.ref, self.other, self.kind)


# S-158-32: one typed value per kind of write a change names (spec 158 section 11's table)
type Change = Commented | CommentEdited | Labelled | ItemClosed | Reopened | Created | Linked | Unlinked
CHANGES: tuple[type, ...] = (Commented, CommentEdited, Labelled, ItemClosed, Reopened, Created, Linked, Unlinked)

# What a read extracts from a text of an item (`item_facts.text_marks` with the reader's
# --bot-login, `item_cache.EXTRACTION`): whether it is shipmill's own, its markers and its
# malformed lines, from its item, its text, its author and when it was written
type Extract = Callable[[ItemRef, str, Author, dt.datetime], tuple[bool, tuple[Marker, ...], tuple[Malformed, ...]]]


def changed(change: Change) -> tuple[ItemRef, ...]:
    """The items whose rows a change moves: a link's two, any other change's one"""
    if isinstance(change, (Linked, Unlinked)):
        return (change.ref, change.other)
    return (change.ref,)


def github_time(at: dt.datetime) -> str:
    """A time as GitHub spells it in a read, `2026-12-20T13:34:09Z`"""
    return at.astimezone(dt.UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _waits_record(facts: ItemFacts, marks: Sequence[Marker], text_wait: LabelName) -> bool:
    """Whether a comment's markers record what a full read takes the item's waits_on from: a
    reading of its body, whose `depends=` the read binds (body_depends), and a waits-on pair on a
    pull request (pull_depends) or on an issue carrying text-wait (item_depends)"""
    if any(m.kind == READ_KIND and m.values.get("of") == CommentRef(None) for m in marks):
        return True
    waits = facts.kind is Kind.PULL or text_wait in facts.labels
    return waits and any(m.kind == _WAITS_ON_KIND for m in marks)


def apply_change(facts: ItemFacts, change: Change, extract: Extract, text_wait: LabelName) -> ItemFacts | None:
    """S-158-32: an item's facts once one write of shipmill's own moved them, a pure function of
    the facts, the change and what a read extracts from a text; None where the change can't be
    applied to them, so the row is dropped and read again (S-158-34): a comment edit of a comment
    the facts don't hold, a comment they hold already or one older than their newest (a read
    after the write, or a later write's settle, came first), a close with no time, a reopen, a
    create (its item has no facts yet), a change of a wait's records (a reading of the body, a
    pull request's waits-on comment, an issue's while it carries text-wait, or the text-wait
    label, which moves what records the wait), and a relation the facts can't take"""
    if facts.ref not in changed(change):
        raise ReleaseError(f"a change of {change.ref} applies to its own item's facts, not {facts.ref}'s")
    if isinstance(change, Commented):
        if any(c.id == change.id or c.at > change.at for c in facts.comments):
            return None  # a read after the write holds it already, or a later write's settle ran first
        own, marks, malformed = extract(change.ref, change.body, change.author, change.at)
        if _waits_record(facts, marks, text_wait):
            return None
        remark = Remark(change.author, change.at, own, change.id, None, marks, malformed)
        return _replaced(facts, comments=(*facts.comments, remark))
    if isinstance(change, CommentEdited):
        at = next((i for i, c in enumerate(facts.comments) if c.id == change.id), None)
        if at is None:
            return None
        old = facts.comments[at]
        own, marks, malformed = extract(change.ref, change.body, old.author, old.at)
        if _waits_record(facts, marks, text_wait) or _waits_record(facts, old.marks, text_wait):
            return None
        remark = Remark(old.author, old.at, own, old.id, change.edited, marks, malformed)
        return _replaced(facts, comments=(*facts.comments[:at], remark, *facts.comments[at + 1 :]))
    if isinstance(change, Labelled):
        if text_wait in Labels((*change.added, *change.removed)):
            return None
        return _replaced(facts, labels=change.on(facts.labels))
    if isinstance(change, ItemClosed):
        if change.at is None or change.actor is None or not facts.open:
            return None
        if change.reason is not None and (change.reason in PULL_CLOSES) != (facts.kind is Kind.PULL):
            return None
        close = CloseEvent(change.at, change.actor)
        return _replaced(facts, open=False, closed_at=github_time(change.at), close=close, closed_as=change.reason)
    if isinstance(change, (Reopened, Created)):
        return None
    return _relation(facts, change, text_wait)


def _relation(facts: ItemFacts, change: Linked | Unlinked, text_wait: LabelName) -> ItemFacts | None:
    """A link's or an unlink's facts on either of its items (`apply_change`)"""
    linked = isinstance(change, Linked)
    if change.kind is LinkKind.WAITS_ON:
        if facts.ref == change.other:
            return facts  # a blocked-by relation is a fact of the waiting item alone
        if facts.kind is not Kind.ISSUE or text_wait in facts.labels:
            return None  # a pull request's wait is a comment, and text-wait moves what records a wait
        recorded = facts.body is not None and any(
            change.other in _refs_of(m.values.get("depends")) for m in facts.body.marks
        )
        if not linked and recorded:
            return None  # unlink takes the item off its body's depends pair too
        lines = tuple(r for r in facts.waits_on if r not in facts.blocked_by)
        if linked:
            blocked = tuple(dict.fromkeys((*facts.blocked_by, change.other)))
        else:
            blocked = tuple(r for r in facts.blocked_by if r != change.other)
        return _replaced(facts, blocked_by=blocked, waits_on=tuple(dict.fromkeys((*blocked, *lines))))
    parent, child = (change.ref, change.other) if change.kind is LinkKind.CHILD else (change.other, change.ref)
    if facts.ref == parent:
        if facts.kind is not Kind.ISSUE:
            return None
        has = child in facts.children
        if linked == has:
            return facts
        children = (*facts.children, child) if linked else tuple(r for r in facts.children if r != child)
        count = None if facts.child_count is None else facts.child_count + (1 if linked else -1)
        return _replaced(facts, children=children, child_count=count)
    if linked:
        return (
            facts if facts.parent == parent else (None if facts.parent is not None else _replaced(facts, parent=parent))
        )
    return _replaced(facts, parent=None) if facts.parent == parent else facts


def _refs_of(value: object) -> tuple[ItemRef, ...]:
    """The refs a marker key's value names: one, several, or none"""
    if isinstance(value, ItemRef):
        return (value,)
    if isinstance(value, tuple):
        return tuple(v for v in value if isinstance(v, ItemRef))
    return ()


def created_facts(change: Created, extract: Extract) -> ItemFacts | None:
    """S-158-32: the facts a full read extracts of an issue right after the write filed it, from
    the change alone: none where GitHub's answer lacked one of them (its body, author or times),
    for a pull request, and for a body that records a wait (`depends`), which a read follows"""
    if change.kind is not Kind.ISSUE or change.body is None or change.author is None or change.at is None:
        return None
    if change.updated is None:
        return None
    own, marks, malformed = extract(change.ref, change.body, change.author, change.at)
    if any("depends" in m.values for m in marks):
        return None
    body = TextFacts(CommentRef(None), change.author, change.at, None, own, marks, malformed)
    return ItemFacts(
        change.ref,
        Kind.ISSUE,
        title=change.title,
        updated_at=github_time(change.updated),
        labels=change.labels,
        author=change.author,
        assignees=change.assignees,
        child_count=0,
        body=body,
    )


def _replaced(facts: ItemFacts, **moved: object) -> ItemFacts:
    """facts with the fields moved, checked again as a new ItemFacts"""
    return dataclasses.replace(facts, **moved)  # type: ignore[arg-type]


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
            _moment(self.until, "a walk reading's until")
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
            _moment(self.at, "a tick's time")
        for at in self.handed.values():
            _moment(at, "a hand's time")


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


class Rules(Protocol):
    """S-158-21: the rules a reader derives with, its own version's: the triage state rule over
    an issue's facts and a pull request's waiting row, each given every fact the reader holds and
    its clock, and the hand's retry. Two readers with different rules derive different holders
    from the same facts"""

    @property
    def retry(self) -> dt.timedelta:
        """A hand's retry_hours: a hand older than this no longer holds its item"""
        ...

    def issue(self, facts: ItemFacts, known: Mapping[ItemRef, ItemFacts], now: dt.datetime) -> Triaged:
        """An open issue's reading from its facts and the facts of the items they name"""
        ...

    def pull(self, facts: ItemFacts, known: Mapping[ItemRef, ItemFacts], now: dt.datetime) -> PullRow:
        """An open pull request's waiting row from its facts"""
        ...


def lapsed(walked: WalkReading, handed: dt.datetime | None, retry: dt.timedelta, now: dt.datetime) -> str | None:
    """S-158-20: why the gate's walk reading no longer holds at now, or None while it holds: its
    `until` passed (an idle hand past idle_days, a claim's or a backoff's end), or the hand it
    names is older than the retry"""
    if walked.until is not None and walked.until <= now:
        return f"{walked.walk.value} lapsed at {walked.until.strftime('%Y-%m-%d %H:%M')} UTC"
    if walked.walk in (Walk.HANDED, Walk.RUNNING) and handed is not None and handed + retry <= now:
        return f"hand lapsed at {(handed + retry).strftime('%Y-%m-%d %H:%M')} UTC"
    return None


def derive(
    facts: Sequence[ItemFacts], gate: GateRecord, now: dt.datetime, rules: Rules
) -> tuple[tuple[Reading, ...], dict[ItemRef, Triaged]]:
    """S-158-5, S-158-20, S-158-21: the readings of the open items among facts, ascending by ref,
    from their facts, the gate's own state and the clock, with the reader's rules: an issue's
    state from `rules.issue`, its walk reading from the last tick unless it lapsed by now (then
    it reads as one the tick didn't walk), and an unwalked item's own holder by
    `waiting_holder`. No GitHub read: whatever changes with the clock alone is applied here, so
    facts read a week ago give today's reading. Also each issue's triage reading, by ref.
    S-160-25: an open goal plan the rules read PLAN_OPEN or PLAN_OVERDUE carries its answer date"""
    _moment(now, "a derivation's clock")
    known = {f.ref: f for f in facts}
    if len(known) != len(facts):
        raise ValueError("derive reads one facts record per item")
    readings: list[Reading] = []
    triaged: dict[ItemRef, Triaged] = {}
    for ref in sorted(known):
        item_facts = known[ref]
        if not item_facts.open:
            continue
        reading = rules.issue(item_facts, known, now) if item_facts.kind is Kind.ISSUE else None
        pull = rules.pull(item_facts, known, now) if item_facts.kind is Kind.PULL else None
        if reading is not None:
            triaged[ref] = reading
        note = reading.note if reading is not None else None
        condition = None if reading is None else NOTE_LISTS.get(reading.state)
        places = condition if condition is not None else note or ""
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


# Spec 160: the markers shipmill writes on GitHub, one registry of their kinds and typed keys.
# The registry is the model's (D-195): every writer, every reader and the cache see it. The text
# grammar that spells a marker and its visible line is the codec's, `shipmill.marker_text`, which
# holds no kind, key or template of its own


class KeyType(StrEnum):
    """S-160-1: the type of a marker key's value, each read into a value object"""

    REF = "ref"  # an item, #N in the item's repo or owner/name#N: ItemRef
    INT = "int"  # a whole number, 0 or more
    TIME = "time"  # YYYY-MM-DDTHH:MM:SSZ: a datetime in UTC
    DATE = "date"  # YYYY-MM-DD
    SHA = "sha"  # a commit's 40 hex digits
    LOGIN = "login"  # a GitHub login
    SESSION = "session"  # a session's id, in a commit trailer's shape
    DIGEST = "digest"  # 8 hex digits, the start of a sha256: the digest of what a run read
    GOAL = "goal"  # G-n: GoalRef
    NONGOAL = "nongoal"  # N-n, a non-goal of the direction
    DIRECTION = "direction"  # G-n or N-n, a goal or a non-goal
    WORK = "work"  # W-n, a plan's work item
    PATH = "path"  # a path, a branch, a tag or a version: no control character
    NAME = "name"  # an id the config or the host names, such as a zone, a lane or an environment
    WORD = "word"  # one of the words the registry lists for the key
    COMMENT = "comment"  # a comment's databaseId, or body for the item's own body: CommentRef
    YES = "yes"  # the key present means true; its only value is yes
    TEXT = "text"  # one line a person or a command gave, carried and never read (spec 160 section 1)


_TOKEN_SHAPES: Mapping[KeyType, re.Pattern[str]] = MappingProxyType(
    {
        KeyType.SHA: SHA,
        KeyType.LOGIN: LOGIN,
        # the shape of the commit trailer a session id is matched against (spec 160, part 3d)
        KeyType.SESSION: re.compile(r"[A-Za-z0-9-]{1,64}"),
        KeyType.DIGEST: re.compile(r"[0-9a-f]{8}"),
        KeyType.NONGOAL: NON_GOAL_ID,
        KeyType.DIRECTION: re.compile(f"{GOAL_ID.pattern}|{NON_GOAL_ID.pattern}"),
        KeyType.WORK: re.compile(r"W-[1-9]\d*"),
        # no whitespace but the plain space, which a marker line escapes, and no `<!--`, so neither
        # the marker line nor its visible line can break or open another marker
        KeyType.PATH: re.compile(r"(?:(?!<!--)[^\s\x00-\x1f\x7f]| )+"),
        KeyType.NAME: re.compile(r"[A-Za-z0-9._+/-]+"),
        KeyType.WORD: re.compile(r"[a-z][a-z0-9-]*"),
        # as a path: one line, no control character and no `<!--`; a reader passes it through
        KeyType.TEXT: re.compile(r"(?:(?!<!--)[^\s\x00-\x1f\x7f]| )+"),
    }
)


@dataclass(frozen=True, slots=True)
class Token:
    """S-160-1: a marker value of a type its text alone says, checked against the type's shape"""

    type: KeyType
    text: str

    def __post_init__(self) -> None:
        shape = _TOKEN_SHAPES.get(self.type)
        if shape is None:
            raise ReleaseError(f"a {self.type} value is no token")
        if not isinstance(self.text, str) or shape.fullmatch(self.text) is None:
            raise ReleaseError(f"{self.text!r} is no {self.type}")

    def __str__(self) -> str:
        return self.text


BODY = "body"  # a reading or a key that names the item's own body, not a comment
_COMMENT_ID = re.compile(r"[1-9]\d*")


@dataclass(frozen=True, slots=True)
class CommentRef:
    """S-160-1: a comment of the item by its databaseId, or the item's body when id is None"""

    id: int | None

    def __post_init__(self) -> None:
        if self.id is not None and (isinstance(self.id, bool) or not isinstance(self.id, int) or self.id < 1):
            raise ReleaseError(f"{self.id!r} is no comment id")

    @classmethod
    def parse(cls, text: str) -> CommentRef:
        """`body`, or a comment's databaseId"""
        if text == BODY:
            return cls(None)
        if _COMMENT_ID.fullmatch(text) is None:
            raise ReleaseError(f"{text!r} is no comment id or {BODY}")
        return cls(int(text))

    def __str__(self) -> str:
        return BODY if self.id is None else str(self.id)

    @property
    def shown(self) -> str:
        """The text as a line names it: `comment 3141592653`, or `body`"""
        return BODY if self.id is None else f"comment {self.id}"


type MarkScalar = ItemRef | GoalRef | CommentRef | Token | int | dt.datetime | dt.date | bool
type MarkValue = MarkScalar | tuple[MarkScalar, ...]

_SCALAR_TYPES: Mapping[KeyType, tuple[type, ...]] = MappingProxyType(
    {
        KeyType.REF: (ItemRef,),
        KeyType.INT: (int,),
        KeyType.TIME: (dt.datetime,),
        KeyType.DATE: (dt.date,),
        KeyType.GOAL: (GoalRef,),
        KeyType.COMMENT: (CommentRef,),
        KeyType.YES: (bool,),
    }
)


@dataclass(frozen=True, slots=True)
class MarkKey:
    """S-160-4: one key of a marker kind: its name, its type, whether a marker must hold it,
    whether it holds a list, and for a word the words it may be"""

    name: str
    type: KeyType
    required: bool = False
    many: bool = False
    words: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if re.fullmatch(r"[a-z][a-z0-9_]*", self.name) is None:
            raise ReleaseError(f"{self.name!r} is no marker key name")
        if (self.type is KeyType.WORD) != bool(self.words):
            raise ReleaseError(f"key {self.name}: a word key lists its words, and only a word key does")
        for word in self.words:
            Token(KeyType.WORD, word)
        if self.type is KeyType.YES and (self.required or self.many):
            raise ReleaseError(f"key {self.name}: a yes key is optional and holds one value")

    def check(self, value: object) -> None:
        """Refuse a value this key can't hold: of another type, a word it doesn't list, a list
        for one value, an empty list or one naming a value twice"""
        if self.many:
            if not isinstance(value, tuple) or not value:
                raise ReleaseError(f"key {self.name} holds a non-empty tuple, got {value!r}")
            if len(set(value)) != len(value):
                raise ReleaseError(f"key {self.name} names a value twice: {value!r}")
            for one in value:
                self._check_one(one)
        else:
            self._check_one(value)

    def _check_one(self, value: object) -> None:
        types = _SCALAR_TYPES.get(self.type)
        if types is not None:
            if isinstance(value, bool) and bool not in types:
                raise ReleaseError(f"key {self.name} holds a {self.type}, got {value!r}")
            if self.type is KeyType.DATE and isinstance(value, dt.datetime):
                raise ReleaseError(f"key {self.name} holds a date, got the time {value!r}")
            if not isinstance(value, types):
                raise ReleaseError(f"key {self.name} holds a {self.type}, got {value!r}")
            if self.type is KeyType.INT and isinstance(value, int) and value < 0:
                raise ReleaseError(f"key {self.name} holds a whole number, 0 or more, got {value}")
            if self.type is KeyType.TIME:
                _moment(value, f"key {self.name}")
                if isinstance(value, dt.datetime) and value.microsecond:
                    raise ReleaseError(f"key {self.name} holds a time to the second, got {value!r}")
            if self.type is KeyType.YES and value is not True:
                raise ReleaseError(f"key {self.name} is present only as yes, got {value!r}")
            return
        if not isinstance(value, Token) or value.type is not self.type:
            raise ReleaseError(f"key {self.name} holds a {self.type} token, got {value!r}")
        if self.type is KeyType.WORD and value.text not in self.words:
            raise ReleaseError(f"key {self.name} is one of {', '.join(self.words)}, got {value.text!r}")

    def coerce(self, value: object, repo: str) -> MarkValue:
        """A writer's value as this key's type: a typed value as it is, or its text read as the
        type reads it (a list from a sequence of either)"""
        if self.many:
            if isinstance(value, (str, bytes)) or not isinstance(value, Sequence):
                raise ReleaseError(f"key {self.name} holds a list, got {value!r}")
            many = tuple(self._coerce_one(one, repo) for one in value)
            self.check(many)
            return many
        one = self._coerce_one(value, repo)
        self.check(one)
        return one

    def _coerce_one(self, value: object, repo: str) -> MarkScalar:
        if not isinstance(value, str):
            self._check_one(value)
            return value  # type: ignore[return-value]  # _check_one proved it a MarkScalar
        return self.read(value, repo)

    def read(self, text: str, repo: str) -> MarkScalar:
        """One value's text, decoded, as this key's type, or ReleaseError naming why not"""
        match self.type:
            case KeyType.REF:
                return ItemRef.parse(text, home=repo)
            case KeyType.INT:
                if re.fullmatch(r"0|[1-9]\d*", text) is None:
                    raise ReleaseError(f"{text!r} is no whole number")
                return int(text)
            case KeyType.TIME:
                if re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z", text) is None:
                    raise ReleaseError(f"{text!r} is no time YYYY-MM-DDTHH:MM:SSZ")
                try:
                    return dt.datetime.strptime(text, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=dt.UTC)
                except ValueError as error:
                    raise ReleaseError(f"{text!r} is no time: {error}") from error
            case KeyType.DATE:
                if re.fullmatch(r"\d{4}-\d{2}-\d{2}", text) is None:
                    raise ReleaseError(f"{text!r} is no date YYYY-MM-DD")
                try:
                    return dt.date.fromisoformat(text)
                except ValueError as error:
                    raise ReleaseError(f"{text!r} is no date: {error}") from error
            case KeyType.GOAL:
                return GoalRef.parse(text)
            case KeyType.COMMENT:
                return CommentRef.parse(text)
            case KeyType.YES:
                if text != "yes":
                    raise ReleaseError(f"{text!r} is not yes")
                return True
            case _:
                token = Token(self.type, text)
                self._check_one(token)
                return token

    def text(self, value: MarkScalar) -> str:
        """One value as the marker line spells it, before escaping; read gives it back"""
        if isinstance(value, ItemRef):
            return str(value)
        if isinstance(value, bool):
            return "yes"
        if isinstance(value, dt.datetime):
            return value.strftime("%Y-%m-%dT%H:%M:%SZ")
        if isinstance(value, dt.date):
            return value.isoformat()
        return str(value)

    def shown(self, value: MarkScalar, repo: str) -> str:
        """One value as the visible line says it: an item as #N in the marker's repo, a time to
        the minute, a comment by its id"""
        if isinstance(value, ItemRef):
            return value.shown(repo)
        if isinstance(value, bool):
            return ""
        if isinstance(value, dt.datetime):
            return value.strftime("%Y-%m-%d %H:%M")
        if isinstance(value, CommentRef):
            return "the body" if value.id is None else f"comment {value.id}"
        return self.text(value)

    @property
    def spelled(self) -> str:
        """How the Foundation's Markers list names the key: key=<type>, its words, `,…` for a
        list and `?` when optional"""
        value = "|".join(self.words) if self.words else f"<{self.type}>"
        return f"{self.name}={value}{',…' if self.many else ''}{'' if self.required else '?'}"


class Writer(StrEnum):
    """S-160-9: who may write a marker kind"""

    APP = "the App's operations"
    SESSION = "a session through shipmill gh"
    RELEASE = "the release workflow"


@dataclass(frozen=True, slots=True)
class KeyRule:
    """S-160-3: a word key's value that decides a kind's optional keys: while `key` holds `word`,
    a marker holds each of `needs`, and each of `only` goes with that word alone (`check`'s
    state=after needs `after`; `who` goes only with state=waiting)"""

    key: str
    word: str
    needs: tuple[str, ...] = ()
    only: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if not self.needs and not self.only:
            raise ReleaseError(f"the rule on {self.key}={self.word} needs or allows a key")

    def broken(self, kind: str, values: Mapping[str, MarkValue]) -> str | None:
        """Why values break this rule, or None"""
        value = values.get(self.key)
        holds = isinstance(value, Token) and value.text == self.word
        if holds:
            missing = [name for name in self.needs if name not in values]
            if missing:
                return f"kind {kind} with {self.key}={self.word} holds {', '.join(missing)}"
            return None
        stray = [name for name in self.only if name in values]
        if stray:
            return f"kind {kind} holds {', '.join(stray)} only with {self.key}={self.word}"
        return None


_TEMPLATE_PART = re.compile(r"\[[^\[\]]*\]|[^\[\]]+")
_TEMPLATE_KEY = re.compile(r"\{([a-z][a-z0-9_]*)\}")


@dataclass(frozen=True, slots=True)
class MarkKind:
    """S-160-9: one kind of marker: its name, its keys, who may write it, what it means in one
    sentence, and its visible line's template. A template is text with `{key}` for a key's
    value, and `[...]` around a part shown only when every key it names is present. A kind with
    a `joint` (spec 160 part 2, the `read` kind) shows its `[...]` parts, which stand together,
    joined by it, and `none` in their place when none shows. `one_of` names optional keys of
    which a marker holds exactly one (`goal-overdue`'s `by` and `release`), and `rules` the
    optional keys a word key's value needs or alone allows (`check`'s `after` and `who`)"""

    name: str
    keys: tuple[MarkKey, ...]
    writers: tuple[Writer, ...]
    meaning: str
    template: str
    joint: str = ""
    none: str = ""
    one_of: tuple[str, ...] = ()
    rules: tuple[KeyRule, ...] = ()

    def __post_init__(self) -> None:
        if re.fullmatch(r"[a-z][a-z0-9-]*", self.name) is None:
            raise ReleaseError(f"{self.name!r} is no marker kind name")
        names = [key.name for key in self.keys]
        if len(set(names)) != len(names):
            raise ReleaseError(f"kind {self.name} names a key twice")
        if not self.writers or len(set(self.writers)) != len(self.writers):
            raise ReleaseError(f"kind {self.name} names each of its writers once")
        if not self.meaning or "\n" in self.meaning:
            raise ReleaseError(f"kind {self.name}'s meaning is one sentence on one line")
        if "".join(_TEMPLATE_PART.findall(self.template)) != self.template or "\n" in self.template:
            raise ReleaseError(f"kind {self.name}'s template has an unclosed or nested [")
        if "<!--" in self.template or not self.template.strip():
            raise ReleaseError(f"kind {self.name}'s template is a visible line")
        known = set(names)
        for part in _TEMPLATE_PART.findall(self.template):
            used = set(_TEMPLATE_KEY.findall(part))
            if not used <= known:
                raise ReleaseError(f"kind {self.name}'s template names unknown keys {sorted(used - known)}")
            if not part.startswith("["):
                optional = [k for k in self.keys if k.name in used and not k.required]
                if optional:
                    raise ReleaseError(f"kind {self.name}'s template shows optional {optional[0].name} outside [...]")
        if any(k.required for k in self.keys if k.name not in set(_TEMPLATE_KEY.findall(self.template))):
            raise ReleaseError(f"kind {self.name}'s template leaves out a required key")
        if self.none and not self.joint:
            raise ReleaseError(f"kind {self.name} says none only of parts it joins")
        unrequired = {key.name for key in self.keys if not key.required}
        if self.one_of and (len(self.one_of) < 2 or not set(self.one_of) <= unrequired):
            raise ReleaseError(f"kind {self.name}'s one_of names two or more of its optional keys")
        for rule in self.rules:
            decider = self.key(rule.key)
            if decider is None or decider.type is not KeyType.WORD or rule.word not in decider.words:
                raise ReleaseError(f"kind {self.name}'s rule names {rule.key}={rule.word}, no word of its word keys")
            if not set(rule.needs) | set(rule.only) <= unrequired:
                raise ReleaseError(f"kind {self.name}'s rule on {rule.key}={rule.word} names keys not optional in it")
        if self.joint:
            shape = "".join("[" if part.startswith("[") else "t" for part in _TEMPLATE_PART.findall(self.template))
            if re.fullmatch(r"t?\[+t?", shape) is None:
                raise ReleaseError(f"kind {self.name} joins its [...] parts, which stand together")

    def key(self, name: str) -> MarkKey | None:
        return next((key for key in self.keys if key.name == name), None)

    def visible(self, values: Mapping[str, MarkValue], repo: str) -> str:
        """S-160-8: the visible line of a marker of this kind with these values"""
        shown: dict[str, str] = {}
        for name, value in values.items():
            key = self.key(name)
            if key is None:
                raise ReleaseError(f"kind {self.name} has no key {name}")
            many = value if isinstance(value, tuple) else (value,)
            shown[name] = ", ".join(key.shown(one, repo) for one in many)

        def fill(part: str) -> str:
            return _TEMPLATE_KEY.sub(lambda found: shown[found[1]], part)

        parts = _TEMPLATE_PART.findall(self.template)
        shows = [
            not part.startswith("[") or all(name in shown for name in _TEMPLATE_KEY.findall(part)) for part in parts
        ]
        if not self.joint:
            return "".join(
                fill(part[1:-1] if part.startswith("[") else part) for part, on in zip(parts, shows, strict=True) if on
            )
        # the joined [...] parts stand together (checked above): the text before them, they, the text after
        first = next(n for n, part in enumerate(parts) if part.startswith("["))
        last = max(n for n, part in enumerate(parts) if part.startswith("["))
        said = [fill(parts[n][1:-1]) for n in range(first, last + 1) if shows[n]]
        before = "".join(fill(part) for part in parts[:first])
        after = "".join(fill(part) for part in parts[last + 1 :])
        return before + (self.joint.join(said) or self.none) + after


def _key(name: str, type: KeyType, required: bool = False, *, many: bool = False, words: str = "") -> MarkKey:
    return MarkKey(name, type, required, many, tuple(words.split()) if words else ())


_APP = (Writer.APP,)
_SESSION = (Writer.SESSION,)
_RELEASE = (Writer.RELEASE,)
_ANY = (Writer.APP, Writer.SESSION, Writer.RELEASE)
_APP_SESSION = (Writer.APP, Writer.SESSION)
_APP_RELEASE = (Writer.APP, Writer.RELEASE)
_R = True  # a required key
_K = KeyType
_VERDICTS = "implement opportunity feature clarify needs-decision plan postponed wont-fix duplicate upstream"

AGENT_KIND = "agent"  # D-62: the kind whose marker tells shipmill's own text from a person's
READINGS_KIND = "readings"  # S-160-10: the kind that opens an item's readings comment
READ_KIND = "read"  # S-160-10: one reading of a person's text
READ_VERSION = 1  # S-160-12: the readings' version; a reading of an older v is owed again

_KINDS = (
    MarkKind(AGENT_KIND, (), _ANY, "The text is shipmill's own, written by an agent (D-62)", "Written by shipmill."),
    MarkKind(
        "needs-decision",
        (
            _key("zone", _K.NAME),
            _key("to", _K.LOGIN, _R),
            _key("head", _K.SHA),
            _key("recheck", _K.DIRECTION),
            _key("asks", _K.WORD, words="approve"),
            _key("spec", _K.PATH),
            _key("answer", _K.WORD, words="recommended other"),
        ),
        _APP,
        "A question that waits on a person's decision in a zone",
        "Asks @{to} to decide[ in zone {zone}][ at {head}][, rechecking {recheck}][; asks to {asks}][ {spec}]"
        "[; answered with the {answer} option].",
    ),
    MarkKind(
        "relay-refused",
        (_key("reason", _K.WORD, _R, words="format zone"),),
        _APP,
        "A relayed answer shipmill refused, and why",
        "Relay refused: {reason}.",
    ),
    MarkKind(
        "decided",
        (_key("zone", _K.NAME, _R), _key("until", _K.TIME, _R), _key("head", _K.SHA)),
        _APP,
        "A decision shipmill took at notify in a zone, open to a veto until a time",
        "Decided in zone {zone}[ at {head}], open to a veto until {until}.",
    ),
    MarkKind(
        "withdrawn",
        (_key("question", _K.COMMENT),),
        _SESSION,
        "A question withdrawn",
        "Question withdrawn[: {question}].",
    ),
    MarkKind(
        "answers",
        (_key("question", _K.COMMENT, _R),),
        _APP,
        "A comment that answers a question",
        "Answers {question}.",
    ),
    MarkKind(
        "relay",
        (
            _key("by", _K.LOGIN, _R),
            _key("question", _K.COMMENT),
            _key("option", _K.INT),
            _key("own", _K.YES),
            _key("veto", _K.YES),
            _key("basis", _K.WORD, words="item round standing"),
            _key("refused", _K.WORD, words="format zone"),
            _key("answer", _K.WORD, words="accept decline hold edit continue stop"),
            _key("works", _K.WORK, many=True),
            _key("except", _K.WORK, many=True),
            _key("until", _K.DATE),
            _key("item", _K.REF),
            _key("release", _K.YES),
            _key("reason", _K.TEXT),
            _key("goal", _K.GOAL),
            _key("new_goal", _K.YES),
        ),
        _APP,
        "A person's decision relayed from a session, checked against the question's options or the plan's work once",
        "Decision by `@{by}`[ on {question}][: option {option}][: their own answer{own}][: a veto{veto}]"
        "[: {answer}][ {works}][ except {except}][ until {until}][ until {item} closes]"
        "[ until the next release{release}][ under {goal}][ under a new goal{new_goal}]"
        "[, basis {basis}][; refused: {refused}][: {reason}].",
    ),
    MarkKind(
        "decision-note",
        (_key("by", _K.LOGIN, _R), _key("choice", _K.TEXT, _R), _key("until", _K.TEXT)),
        _APP,
        "A note of a decision a person took, its choice and condition as the command was given them",
        "Decision note by `@{by}`: {choice}[, until {until}].",
    ),
    MarkKind(
        "handoff",
        (_key("check", _K.YES), _key("step", _K.TEXT), _key("waits", _K.REF, many=True)),
        _SESSION,
        "A hand-off of the item to a person, its step and the items it waits on, with or without a check that "
        "must hold when it's done",
        "Hand-off[ with a check{check}][: {step}][; waits on {waits}].",
    ),
    MarkKind("status", (), _APP, "A status comment shipmill keeps on the item", "Status."),
    MarkKind("still-waits", (), _SESSION, "A reminder that the item still waits", "Still waits."),
    MarkKind("verified", (), _APP_SESSION, "The item's check was verified", "Verified."),
    MarkKind("close-confirmed", (), _SESSION, "A close of the item shipmill confirmed", "Close confirmed."),
    MarkKind(
        "reverted",
        (_key("pull", _K.REF, _R), _key("by", _K.REF, _R)),
        _APP,
        "A merged pull request reverted by another",
        "{pull} was reverted by {by}.",
    ),
    MarkKind(
        "check",
        (
            _key("state", _K.WORD, _R, words="failed waiting after"),
            _key("after", _K.TIME),
            _key("who", _K.LOGIN),
        ),
        _SESSION,
        "The state of the item's check: failed, waiting on a person, or due after the time state=after holds",
        "Check {state}[ {after}][ on `@{who}`].",
        rules=(KeyRule("state", "after", needs=("after",)), KeyRule("state", "waiting", only=("who",))),
    ),
    MarkKind(
        "veto-handled",
        (_key("zone", _K.NAME, _R),),
        _SESSION,
        "A veto taken up, in the zone of the decision it reverses",
        "Veto handled in zone {zone}.",
    ),
    MarkKind(
        "waits-on",
        (_key("item", _K.REF, _R), _key("turn", _K.YES)),
        _APP,
        "The item waits on another, or only its turn behind it, which is no hold",
        "Waits[ its turn{turn}] on {item}.",
    ),
    MarkKind(
        "review",
        (_key("verdict", _K.WORD, _R, words="merge refuse"),),
        _APP,
        "A review record's verdict",
        "Review verdict: {verdict}.",
    ),
    MarkKind(
        "findings",
        (_key("confirmed", _K.INT, _R), _key("rejected", _K.INT, _R), _key("minor", _K.INT, _R)),
        _APP,
        "A review's counts of findings",
        "Findings: {confirmed} confirmed, {rejected} rejected, {minor} minor.",
    ),
    MarkKind(
        "writer",
        (_key("session", _K.SESSION, _R),),
        _APP,
        "The session that wrote a pull request's commits",
        "Written by session {session}.",
    ),
    MarkKind(
        "base-red", (_key("branch", _K.PATH, _R),), _SESSION, "The base branch is red", "Base branch {branch} is red."
    ),
    MarkKind(
        "propose",
        (_key("lane", _K.NAME), _key("deploy", _K.NAME)),
        _RELEASE,
        "A release proposal on a lane, or a deploy proposal to an environment",
        "Proposes[ a release on {lane}][ a deploy to {deploy}].",
    ),
    MarkKind("tag", (_key("name", _K.PATH, _R),), _RELEASE, "The tag a proposal releases", "Tag {name}."),
    MarkKind(
        "incident",
        (
            _key("env", _K.NAME, _R),
            _key("tag", _K.PATH),
            _key("commit", _K.SHA),
            _key("to", _K.PATH),
            _key("state", _K.WORD, _R, words="failing proposed rolled-back stopped healthy"),
            _key("cause", _K.WORD, words="health compare"),
            _key("to_commit", _K.SHA),
        ),
        _RELEASE,
        "An incident in an environment, at a tag or a commit, and the tag or commit it rolls back to",
        "Incident in {env}[ at {tag}][ at {commit}][, to {to}][, to {to_commit}], state {state}[, cause {cause}].",
        one_of=("tag", "commit"),
    ),
    MarkKind(
        "project-stopped",
        (_key("reason", _K.TEXT, _R),),
        _SESSION,
        "The project was stopped, for the reason its stop gave",
        "Project stopped: {reason}.",
    ),
    MarkKind("intake-held", (), _SESSION, "Product intake is held", "Intake held."),
    MarkKind(
        "plan",
        (_key("goal", _K.GOAL, _R), _key("rev", _K.INT, _R), _key("work", _K.WORK, _R, many=True)),
        _SESSION,
        "A plan of work for a goal, at a revision, with its work items",
        "Plan for {goal}, revision {rev}: {work}.",
    ),
    MarkKind(
        "plan-item",
        (_key("plan", _K.REF, _R), _key("work", _K.WORK, _R)),
        _SESSION,
        "An issue filed for one work item of a plan",
        "{work} of plan {plan}.",
    ),
    MarkKind(
        "plan-revised", (_key("rev", _K.INT, _R),), _SESSION, "A plan's new revision", "Plan revised: revision {rev}."
    ),
    MarkKind(
        "plan-replaced", (_key("by", _K.REF, _R),), _SESSION, "A plan replaced by another", "Plan replaced by {by}."
    ),
    MarkKind("plan-recheck", (), _SESSION, "A plan asked to be checked again", "Plan recheck."),
    MarkKind(
        "plan-outcome",
        (_key("goal_check", _K.WORD, words="holds fails unknown"),),
        _SESSION,
        "A plan's outcome, by its goal's check, none for a goal with no check",
        "Plan outcome[: goal check {goal_check}].",
    ),
    MarkKind(
        "goal-overdue",
        (_key("goal", _K.GOAL, _R), _key("by", _K.DATE), _key("release", _K.YES)),
        _SESSION,
        "A goal past its horizon, a date or the next release, exactly one of them",
        "{goal} is overdue[: due by {by}][: due by the next release{release}].",
        one_of=("by", "release"),
    ),
    MarkKind(
        "rule-proposal",
        (_key("pulls", _K.INT, _R, many=True), _key("place", _K.WORD, _R, words="lint type import test prose")),
        _SESSION,
        "A proposed rule drawn from pull requests, and where it goes",
        "Rule proposal from pull requests {pulls}, for {place}.",
    ),
    MarkKind("pool-review", (), _APP, "A pool review's issue", "Pool review."),
    MarkKind("pool-run", (_key("at", _K.TIME, _R),), _APP, "One run of the pool review", "Pool run at {at}."),
    MarkKind(
        "pool-state",
        (_key("open", _K.DIGEST, _R), _key("direction", _K.DIGEST)),
        _APP,
        "The digests of the open items and the direction a pool run read, none for a repo with no direction",
        "Pool state: open {open}[, direction {direction}].",
    ),
    MarkKind(
        "upgrade",
        (_key("id", _K.NAME, _R), _key("version", _K.PATH, _R)),
        _APP_RELEASE,
        "A config upgrade's issue, by the upgrade's id and the version that brings it",
        "Upgrade {id} from {version}.",
    ),
    MarkKind("direction", (), _SESSION, "The repo's direction issue", "The direction."),
    MarkKind(
        "permission",
        (_key("key", _K.NAME, _R), _key("access", _K.WORD, _R, words="read write")),
        _APP,
        "A permission shipmill asks the App to be granted",
        "Permission {key}: {access}.",
    ),
    MarkKind(
        "verdict",
        (
            _key("word", _K.WORD, _R, words=_VERDICTS),
            _key("serves", _K.GOAL, many=True),
            _key("lead", _K.GOAL, many=True),
            _key("plan", _K.YES),
            _key("hits", _K.NONGOAL),
            _key("grouped", _K.REF, many=True),
            _key("revisit", _K.PATH, many=True),
            _key("kept", _K.TEXT),
        ),
        _APP_SESSION,
        "A triage verdict and what its wording says",
        "Triage verdict: {word}[; serves {serves}][; leads {lead}][; a plan{plan}][; hits {hits}]"
        "[; grouped into {grouped}][; revisit on {revisit}][; kept open until {kept}].",
    ),
    MarkKind(
        "item",
        (
            _key("builds", _K.PATH),
            _key("spec_for", _K.REF),
            _key("serves", _K.GOAL, many=True),
            _key("evidence", _K.REF, many=True),
            _key("check", _K.YES),
            _key("repairs", _K.PATH),
            _key("part_of", _K.REF),
            _key("depends", _K.REF, many=True),
        ),
        _APP_SESSION,
        "What the body of an item shipmill files says",
        "Filed by shipmill[; builds {builds}][; spec for {spec_for}][; serves {serves}][; evidence {evidence}]"
        "[; has a check{check}][; repairs {repairs}][; part of {part_of}][; depends on {depends}].",
    ),
    # Spec 160 part 2: a person's prose is read once (D-198). The readings comment, one per item by
    # the App, holds a `read` pair per text it read, bound to the text by its id and edited time
    MarkKind(
        READINGS_KIND,
        (),
        _APP,
        "The item's one readings comment, which holds a read marker per text of a person it read",
        "How shipmill read this item's prose:",
    ),
    MarkKind(
        READ_KIND,
        (
            _key("of", _K.COMMENT, _R),
            _key("edited", _K.TIME, _R),
            _key("v", _K.INT, _R),
            _key("holds", _K.REF, many=True),
            _key("until", _K.DATE),
            _key("release", _K.YES),
            _key("veto", _K.YES),
            _key("done", _K.YES),
            _key("question", _K.COMMENT),
            _key("option", _K.INT),
            _key("own", _K.YES),
            _key("answer", _K.WORD, words="accept decline hold edit propose continue stop"),
            _key("works", _K.WORK, many=True),
            _key("except", _K.WORK, many=True),
            _key("reason", _K.NONGOAL),
            _key("item", _K.REF),
            _key("answer_by", _K.DATE),
            _key("depends", _K.REF, many=True),
            _key("part_of", _K.REF),
            _key("check", _K.YES),
            _key("serves", _K.GOAL, many=True),
            _key("spec_for", _K.REF),
            _key("repairs", _K.PATH),
            _key("builds", _K.PATH),
            _key("goal", _K.GOAL),
            _key("new_goal", _K.YES),
            _key("why", _K.TEXT),
        ),
        _APP,
        "What a person's comment or body says that a reader acts on, read once at its edited time",
        "Read as ({of}, edited {edited}, readings v{v}): [holds on {holds}][until {until}]"
        "[until the next stable release{release}][a veto{veto}][a done report{done}][answers {question}]"
        "[with option {option}][with their own answer{own}][plan answer {answer}][work {works}][except {except}]"
        "[reason {reason}][on {item}][answer by {answer_by}][depends on {depends}][part of {part_of}]"
        "[has a check{check}][serves {serves}][spec for {spec_for}][repairs {repairs}][builds {builds}]"
        "[under {goal}]"
        "[under a new goal{new_goal}][why: {why}].",
        joint="; ",
        none="nothing shipmill acts on",
        # part 3e (#2960): an opportunity's accept names its goal, and only an accept does
        rules=(KeyRule("answer", "accept", only=("goal", "new_goal")),),
    ),
)

MARKS: Mapping[str, MarkKind] = MappingProxyType({kind.name: kind for kind in _KINDS})
if len(MARKS) != len(_KINDS):
    raise ReleaseError("model.MARKS names a kind twice")


@dataclass(frozen=True, slots=True)
class MarkSpot:
    """S-160-1: where a parsed marker stood: its line in its text, counted from 1, whether its
    pair opened the text, and its text's author and time"""

    line: int
    head: bool
    author: Author
    at: dt.datetime

    def __post_init__(self) -> None:
        if isinstance(self.line, bool) or not isinstance(self.line, int) or self.line < 1:
            raise ReleaseError(f"a marker's line counts from 1, got {self.line!r}")
        _moment(self.at, "a marker's time")


@dataclass(frozen=True, slots=True)
class Marker:
    """S-160-1, S-160-2: one marker: its kind, its keys' typed values, the repo its refs are
    read against, and where it stood when parsed. A kind or key the registry doesn't know, which
    a newer shipmill wrote, is kept by name in `unknown` and holds no value; for an unknown kind
    `known` is false. S-160-20: `raw` keeps such a key's value as its line spelled it, so the
    item cache stores it and a reader whose registry knows the key types it later"""

    kind: str
    values: Mapping[str, MarkValue]
    repo: str
    spot: MarkSpot | None = None
    unknown: tuple[str, ...] = ()
    raw: Mapping[str, str] = MappingProxyType({})

    def __post_init__(self) -> None:
        if not isinstance(self.repo, str) or REPO.fullmatch(self.repo) is None:
            raise ReleaseError(f"{self.repo!r} is no owner/name repo")
        object.__setattr__(self, "values", MappingProxyType(dict(self.values)))
        object.__setattr__(self, "raw", MappingProxyType(dict(self.raw)))
        if not set(self.raw) <= set(self.unknown) or not all(isinstance(v, str) and v for v in self.raw.values()):
            raise ReleaseError(f"a marker's raw values are the spellings of its unknown keys, got {dict(self.raw)!r}")
        kind = MARKS.get(self.kind)
        if kind is None:
            if self.values:
                raise ReleaseError(f"an unknown kind {self.kind!r} holds no value")
            return
        for name, value in self.values.items():
            key = kind.key(name)
            if key is None:
                raise ReleaseError(f"kind {self.kind} has no key {name}; an unknown key is named in unknown")
            key.check(value)
        missing = [k.name for k in kind.keys if k.required and k.name not in self.values]
        if missing:
            raise ReleaseError(f"kind {self.kind} misses its required keys {', '.join(missing)}")
        if kind.one_of and sum(name in self.values for name in kind.one_of) != 1:
            raise ReleaseError(f"kind {self.kind} holds exactly one of {', '.join(kind.one_of)}")
        for rule in kind.rules:
            why = rule.broken(self.kind, self.values)
            if why is not None:
                raise ReleaseError(why)
        clash = [name for name in self.unknown if kind.key(name) is not None]
        if clash:
            raise ReleaseError(f"kind {self.kind} knows the keys {', '.join(clash)} named as unknown")

    @classmethod
    def of(cls, kind: str, repo: str, **values: object) -> Marker:
        """A marker to write: each value typed, or its text read as its key's type"""
        found = MARKS.get(kind)
        if found is None:
            raise ReleaseError(f"{kind!r} is no marker kind model.MARKS lists")
        typed: dict[str, MarkValue] = {}
        for name, value in values.items():
            key = found.key(name)
            if key is None:
                raise ReleaseError(f"kind {kind} has no key {name}")
            typed[name] = key.coerce(value, repo)
        return cls(kind, typed, repo)

    @property
    def known(self) -> bool:
        return self.kind in MARKS

    @property
    def shown(self) -> str:
        """S-160-2: the marker in words, naming what of it a newer shipmill wrote"""
        kind = MARKS.get(self.kind)
        if kind is None:
            return f"unknown marker kind {self.kind}"
        line = kind.visible(self.values, self.repo)
        return f"{line} (unknown keys: {', '.join(self.unknown)})" if self.unknown else line


@dataclass(frozen=True, slots=True)
class Malformed:
    """S-160-1: a line of shipmill's own text that opens a marker and breaks the grammar, by
    its line number and why, never its text"""

    line: int
    why: str

    def __post_init__(self) -> None:
        if isinstance(self.line, bool) or not isinstance(self.line, int) or self.line < 1:
            raise ReleaseError(f"a malformed line counts from 1, got {self.line!r}")
        if not self.why or "\n" in self.why:
            raise ReleaseError("why a marker line is malformed is one line")


# Spec 160 part 2: a person's prose is read once (D-198). The rule below gives an item UNREAD for
# a text owed a reading that has none bound to it, and MARKER_MALFORMED for a malformed line of
# shipmill's own. It reads `TextFacts`, never a text: the codec parsed each one already. Dormant
# until the third pull request wires it into the triage read (spec 160, section 8)

UNREAD = "UNREAD"
MARKER_MALFORMED = "MARKER_MALFORMED"
LEGACY = "LEGACY"  # D-199: an open item with a legacy text, until triage reads it afresh
TRUSTED = frozenset({Association.OWNER, Association.MEMBER, Association.COLLABORATOR})  # D-16


@dataclass(frozen=True, slots=True)
class TextFacts:
    """S-160-11: one body or comment of an item as the prose rule reads it, never its text:
    which text it is (`of`), its author, `createdAt`, `lastEditedAt` (None when never edited),
    whether it is shipmill's own (D-62), and its markers and malformed lines, which only
    shipmill's own text holds"""

    of: CommentRef
    author: Author
    at: dt.datetime
    edited: dt.datetime | None = None
    own: bool = False
    marks: tuple[Marker, ...] = ()
    malformed: tuple[Malformed, ...] = ()

    def __post_init__(self) -> None:
        if not isinstance(self.of, CommentRef) or not isinstance(self.author, Author):
            raise ReleaseError(f"a text is a CommentRef by an Author, got {self.of!r} by {self.author!r}")
        _moment(self.at, f"{self.of}'s time")
        if self.edited is not None:
            _moment(self.edited, f"{self.of}'s edited time")
        if not isinstance(self.own, bool):
            raise ReleaseError(f"whether {self.of} is shipmill's own is true or false, got {self.own!r}")
        if not all(isinstance(m, Marker) for m in self.marks) or not all(
            isinstance(m, Malformed) for m in self.malformed
        ):
            raise ReleaseError(f"{self.of}'s marks are Markers and its malformed lines Malformed")
        if not self.own and (self.marks or self.malformed):
            raise ReleaseError(f"{self.of} is a person's prose, which holds no marker (S-160-6)")
        if self.legacy:  # D-199: a legacy text holds no marker and no malformed line, for every reader
            object.__setattr__(self, "marks", ())
            object.__setattr__(self, "malformed", ())

    @property
    def legacy(self) -> bool:
        """S-160-29 (D-199): whether the text is a legacy text of shipmill's own (`is_legacy`)"""
        return is_legacy(self.own, self.marks, self.at, self.edited)

    @property
    def stamp(self) -> dt.datetime:
        """S-160-12: the time a reading binds to: its last edit, else its creation, to the second"""
        return (self.edited or self.at).replace(microsecond=0)

    @property
    def named(self) -> str:
        """The text as a note names it: `@alice's comment of 2026-12-15`"""
        return f"@{self.author.login}'s {self.of.shown} of {self.stamp.date().isoformat()}"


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
            raise ReleaseError(f"an issue's assignees are GitHub logins, got {self.people!r}")
        _moment(self.at, "a hand-off's time")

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
    COLLABORATOR who is no bot"""
    if bot_login is not None and author.login.lower() == bot_login.lower():
        return True
    return not author.bot and author.association in TRUSTED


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


# Spec 161, D-201, D-205: the parts of the answer `items show N` builds; spec 162 (D-213) made that
# answer the item graph (`ItemGraph`, below). It is the model's (D-195): the reader builds it, and
# the presenter and every caller see it. It knows nothing of output: how it prints is
# `shipmill.present`'s

type Record = Mapping[str, object]  # a record as another reader gives it, such as pr_gate.py's verdict


@dataclass(frozen=True, slots=True)
class KeptDirection:
    """S-161 section 8: a repo's goal rows and the blob SHA of each direction file they were read
    from, by path, as the cache keeps them, and when they were read"""

    shas: Mapping[str, str]
    goals: tuple[GoalFacts, ...]
    read_at: dt.datetime


@dataclass(frozen=True, slots=True)
class DirectionTree:
    """S-161 section 8: the default branch's commit and the blob SHA of each direction file in it
    (docs/product.md and the Markdown files under docs/product/), by path: one tree read"""

    commit: str
    shas: Mapping[str, str]


class DirectionReads(Protocol):
    """S-161-28: the direction's reads of GitHub: the tree's blob SHAs, and a file's text at a commit"""

    def tree(self, repo: str) -> DirectionTree: ...

    def text(self, repo: str, commit: str, path: str) -> str | None: ...


def _typed(owner: object, name: str, value: object, kinds: type | tuple[type, ...], optional: bool = False) -> None:
    """Spec 161 (review F-5): an answer's field holds its declared type, or None where it may"""
    if optional and value is None:
        return
    if isinstance(value, bool) and bool not in (kinds if isinstance(kinds, tuple) else (kinds,)):
        raise ValueError(f"{owner}: {name} is no {kinds}, got {value!r}")
    if not isinstance(value, kinds):
        raise ValueError(f"{owner}: {name} is {'None or ' if optional else ''}a {kinds}, got {value!r}")


def _items(owner: object, name: str, value: object, kind: type) -> None:
    """A tuple field holds its declared items alone"""
    if not isinstance(value, tuple) or not all(isinstance(v, kind) and not isinstance(v, bool) for v in value):
        raise ValueError(f"{owner}: {name} is a tuple of {kind.__name__}, got {value!r}")


@dataclass(frozen=True, slots=True)
class GoalFacts:
    """S-161 section 8: a goal of kind goal of the repo's direction (spec 105), as product intake
    reads it (`intake.Goal`) from the default branch: its ref (`owner/name G-n`), its text, the
    `Met:` or `Dropped:` sentence that ended it (spec 106; None while open) and its horizon, `by`
    as written and whether a date horizon has passed (None for a release or no horizon)"""

    ref: ItemRef
    text: str
    end: str | None = None
    by: str | None = None
    past: bool | None = None

    def __post_init__(self) -> None:
        _typed("a goal", "ref", self.ref, ItemRef)
        if self.ref.goal is None:
            raise ValueError(f"{self.ref} is no goal: a goal's facts carry a goal's ref, owner/name G-n")
        _typed(self.ref, "text", self.text, str)
        for name in ("end", "by"):
            _typed(self.ref, name, getattr(self, name), str, optional=True)
        _typed(self.ref, "past", self.past, bool, optional=True)
        if self.end is not None and (
            "\n" in self.end
            or re.fullmatch(r"(?:Met: \d{4}-\d{2}-\d{2}|Dropped: \d{4}-\d{2}-\d{2}: \S.*)", self.end) is None
        ):
            raise ValueError(f"{self.ref}: a goal ends `Met: <date>` or `Dropped: <date>: <reason>`, got {self.end!r}")
        if self.past is not None and self.by is None:
            raise ValueError(f"{self.ref}: only a goal with a horizon has one that has passed")

    @property
    def state(self) -> str | None:
        """`met` or `dropped`, as `product show --json` gives it; None while the goal is open"""
        if self.end is None:
            return None
        return "met" if self.end.startswith("Met: ") else "dropped"


@dataclass(frozen=True, slots=True)
class GoalState:
    """S-161 section 8: a goal's derived state, who holds it (None when nobody does) and what
    clears it, `model.goal_state`'s answer"""

    state: str
    holder: Holder | None
    needs: str

    def __post_init__(self) -> None:
        if self.state not in GOAL_STATES:
            raise ValueError(f"a goal's state is one of {sorted(GOAL_STATES)}, got {self.state!r}")
        _typed("a goal's state", "holder", self.holder, Holder, optional=True)
        _typed("a goal's state", "needs", self.needs, str)


GOAL_STATES = frozenset({"GOAL_MET", "GOAL_DROPPED", "GOAL_PLANNED", "GOAL_WRITTEN", "GOAL_OVERDUE"})


def goal_state(
    goal: GoalFacts, plans: Mapping[ItemRef, Node], projects: Mapping[ItemRef, Node], *, tagged: bool, reviewed: bool
) -> GoalState:
    """S-161-29, section 8, S-162-15: a goal's state from the cache alone. Met or dropped from the
    direction, held by none; planned while one of its projects is open, held by the projects (an
    agent builds them, `GOAL_HOLDER`); written otherwise, held by its newest open plan's holder, or
    by none with no open plan. A written or planned goal whose date horizon has passed, or whose
    release horizon is tagged (`tagged`), reads overdue, held by the agent, until a goal review by
    the App names that goal and horizon (`reviewed`). plans and projects are the goal's open plans
    and open projects, the graph's nodes by ref (spec 162 section 3)"""
    for name, found_nodes in (("plans", plans), ("projects", projects)):
        if not all(isinstance(r, ItemRef) and isinstance(n, Node) for r, n in found_nodes.items()):
            raise ValueError(f"{goal.ref}: a goal's {name} are the graph's Nodes by ItemRef")
    if goal.state is not None:
        return GoalState(f"GOAL_{goal.state.upper()}", None, goal.state)
    if projects:
        project = min(projects)
        found = GoalState("GOAL_PLANNED", GOAL_HOLDER["projects"], f"project {project.shown(goal.ref)} open")
    elif plans:
        ref = max(plans)
        plan = plans[ref]
        reads = plan.state if plan.state is not None else "no state"
        found = GoalState("GOAL_WRITTEN", plan.holder, f"plan {ref.shown(goal.ref)} reads {reads}")
    else:
        found = GoalState("GOAL_WRITTEN", None, "no open plan")
    due = goal.past is True or (goal.by is not None and goal.past is None and tagged)
    if not due or reviewed:
        return found
    when = f"past {goal.by}" if goal.past else f"release {goal.by} tagged"
    return GoalState("GOAL_OVERDUE", Holder.AGENT, f"{when}; {found.needs}")


# -- Spec 159: pr_gate.py's verdicts kept for reuse, keyed by every input they read --------------

VERDICT_KEY_SCHEMA = 1  # S-159-1: a change of VerdictKey's parts raises it; a key of another matches none
# pr_gate.py's verdict words; QUEUED is the land window's, applied on read and never stored (section 2)
VERDICT_WORDS = frozenset(
    {"READY", "FAILED", "PENDING", "UNREVIEWED", "BLOCKED", "DRAFT", "NEEDS_DECISION", "MAINTAINER_ONLY", "REFUSED"}
)
QUEUED = "QUEUED"


def _utc(at: object, what: str) -> dt.datetime:
    """A time with a zone, in UTC, so two equal moments compare equal whatever zone read them"""
    if not isinstance(at, dt.datetime) or at.utcoffset() is None:
        raise ReleaseError(f"{what} is a time with a zone, got {at!r}")
    return at.astimezone(dt.UTC)


@dataclass(frozen=True, slots=True)
class BaseHead:
    """S-159-1: a base branch's head commit as a judgment read it, and that commit's check rollup
    state (None when no check ran on it)"""

    branch: str
    commit: str
    rollup: Rollup | None

    def __post_init__(self) -> None:
        if not self.branch or SHA.fullmatch(self.commit) is None:
            raise ReleaseError(f"a base head is a branch and its full commit, got {self.branch!r} {self.commit!r}")


@dataclass(frozen=True, slots=True)
class VerdictKey:
    """S-159-1: every input one judgment of a pull request read, each a named part: the pull
    request, its head and the head's check rollup, its updatedAt, the updatedAt of every issue or
    pull request whose thread or state it read, the base branch's head with its rollup (None when
    it read none: a draft, a closed pull request), the policy commit it read its files at (None
    outside a checkout), the rules (shipmill's version and `decide classify`'s command), the
    arguments that change a verdict, and the key's own schema. Two keys are equal only when every
    part is (`model.ItemRef` compares its repo case-blind, a time as its moment)"""

    pull: ItemRef
    head: str
    checks: Rollup | None
    updated: dt.datetime
    threads: tuple[tuple[ItemRef, dt.datetime], ...]
    base: BaseHead | None
    policy: str | None
    rules: tuple[str, ...]
    args: tuple[str, ...]
    schema: int = VERDICT_KEY_SCHEMA

    def __post_init__(self) -> None:
        if SHA.fullmatch(self.head) is None:
            raise ReleaseError(f"{self.pull}'s key names a full head commit, got {self.head!r}")
        if self.policy is not None and SHA.fullmatch(self.policy) is None:
            raise ReleaseError(f"{self.pull}'s key names a full policy commit, got {self.policy!r}")
        if not self.rules or not all(isinstance(r, str) and r for r in self.rules):
            raise ReleaseError(f"{self.pull}'s key names the rules that judged it, got {self.rules!r}")
        if not all(isinstance(a, str) for a in self.args):
            raise ReleaseError(f"{self.pull}'s key's arguments are words, got {self.args!r}")
        if isinstance(self.schema, bool) or not isinstance(self.schema, int) or self.schema < 1:
            raise ReleaseError(f"{self.pull}'s key schema is a whole number, got {self.schema!r}")
        object.__setattr__(self, "updated", _utc(self.updated, f"{self.pull}'s updatedAt"))
        threads = {ref: _utc(at, f"{ref}'s updatedAt") for ref, at in self.threads}
        if len(threads) != len(self.threads):
            raise ReleaseError(f"{self.pull}'s key names a thread twice: {self.threads!r}")
        object.__setattr__(self, "threads", tuple(sorted(threads.items())))


@dataclass(frozen=True, slots=True)
class StoredRefusal:
    """One refusal of a stored verdict as `pr_gate.py --json` printed it (spec 154)"""

    code: str
    rule: str | None
    message: str
    fix: str | None
    next: str


@dataclass(frozen=True, slots=True)
class StoredVerdict:
    """S-159-3: a verdict as its run reached it before the land window's step (section 2): its
    word, its lines and `--json` refusals as printed, the held labels and the window's
    `last_held_merge` it read, and when it was judged"""

    word: str
    lines: tuple[str, ...]
    refusals: tuple[StoredRefusal, ...]
    held: tuple[str, ...]
    last_held_merge: dt.datetime | None
    judged_at: dt.datetime

    def __post_init__(self) -> None:
        if self.word not in VERDICT_WORDS:
            raise ReleaseError(f"a stored verdict is one of {sorted(VERDICT_WORDS)}, got {self.word!r}")
        if not self.lines or not all(isinstance(line, str) and "\n" not in line for line in self.lines):
            raise ReleaseError(f"a stored verdict holds its lines, one a line, got {self.lines!r}")
        if self.held and self.word != "READY":
            raise ReleaseError(f"only a READY verdict is held by the land window, got {self.word} held {self.held}")
        if self.last_held_merge is not None:
            object.__setattr__(self, "last_held_merge", _utc(self.last_held_merge, "last_held_merge"))
        object.__setattr__(self, "judged_at", _utc(self.judged_at, "judged_at"))


class VerdictStore(Protocol):
    """S-159-15, section 6: where verdicts are kept for reuse. `item_cache.Cache` implements it
    over the cache's `verdicts` table; tests hand a fake. A reader or writer takes a
    `VerdictStore` and never imports `item_cache` or `sqlite3`"""

    def get(self, pull: ItemRef, key: VerdictKey) -> StoredVerdict | None:
        """The stored verdict of pull when its key equals key part for part; None otherwise, a
        mismatched key being no verdict, never an old one"""
        ...

    def put(self, pull: ItemRef, key: VerdictKey, verdict: StoredVerdict) -> bool:
        """Keep verdict under key, unless the stored one was judged later (S-159-6); whether it
        was written"""
        ...

    def forget(self, pulls: Iterable[ItemRef]) -> None:
        """Drop the verdicts of these pull requests"""
        ...

    def threads(self, pull: ItemRef) -> tuple[ItemRef, ...]:
        """The items the stored key of pull names as its threads, so a reader reads their facts to
        build its own key (section 5); none without a stored verdict of this key schema"""
        ...


@dataclass(frozen=True, slots=True)
class WindowNow:
    """Spec 056: the land window as one reader sees it at its clock: its zone, open or not, the
    next opening when closed, and when the spacing lets the next held merge through, each in the
    window's zone"""

    timezone: str
    open: bool
    opens: dt.datetime | None
    next_merge: dt.datetime


class Hold(StrEnum):
    """Why the land window holds a READY pull request"""

    CLOSED = "closed"  # S-056-4
    SPACING = "spacing"  # S-056-5


@dataclass(frozen=True, slots=True)
class QueuedLine:
    hold: Hold
    text: str


def queued(window: WindowNow, held: Sequence[str], now: dt.datetime) -> tuple[QueuedLine, ...]:
    """S-159-17, spec 056: the one window rule. The `queued:` line of a READY pull request with
    held labels at now, which makes it QUEUED: while the window is closed, and while it is open
    and the spacing's next held merge is later than now; none when nothing holds it, and it reads
    READY. `pr_gate.py`'s window step and every reader of a stored verdict apply it"""
    if not held:
        return ()
    if not window.open:
        opens = "doesn't open within a week" if window.opens is None else f"opens {window.opens:%Y-%m-%d %H:%M}"
        return (QueuedLine(Hold.CLOSED, f"held by the land window ({', '.join(held)}); {opens} {window.timezone}"),)
    if window.next_merge > now:
        spacing = f"spacing: the next held merge after {window.next_merge:%H:%M} {window.timezone}"
        return (QueuedLine(Hold.SPACING, spacing),)
    return ()


# -- Spec 162 (D-213): the item graph, `items show`'s one answer: nodes that carry the gate's take
# and typed, directed edges between them. `item_graph` builds it, and alone builds an `Edge`


class EdgeType(StrEnum):
    """S-162-1: an edge's type, in this order: six that block (`src` waits on `dst`), then
    membership (`src` is part of `dst`) and closing (`src`, a pull request, closes `dst`)"""

    WAITS_ON = "waits_on"
    STACK = "stack"
    SPEC = "spec"
    HOLD = "hold"
    REVERT = "revert"
    VETO = "veto"
    PART_OF = "part_of"
    CLOSES = "closes"

    @property
    def blocking(self) -> bool:
        """The six that hold their `src` until their `dst` moves; `part_of` and `closes` don't"""
        return self not in (EdgeType.PART_OF, EdgeType.CLOSES)

    @property
    def order(self) -> int:
        """Its place in the declared order, by which a graph's edges are sorted"""
        return tuple(EdgeType).index(self)


@dataclass(frozen=True, slots=True)
class Edge:
    """S-162-1, spec 162 section 1: one typed, directed relation between two items: `src` waits
    on, is part of, or closes `dst`. `clears` is set only on the edge that holds its node's take
    (section 4), and `cycle` only on the edge that closes a cycle (section 2)"""

    src: ItemRef
    dst: ItemRef
    type: EdgeType
    clears: str | None = None
    cycle: bool = False

    def __post_init__(self) -> None:
        _typed("an edge", "src", self.src, ItemRef)
        _typed("an edge", "dst", self.dst, ItemRef)
        _typed(self.src, "type", self.type, EdgeType)
        _typed(self.src, "clears", self.clears, str, optional=True)
        if type(self.cycle) is not bool:
            raise ValueError(f"{self.src}: an edge's cycle is true or false, got {self.cycle!r}")
        if self.src == self.dst:
            raise ValueError(f"{self.src}: an edge joins two items, never an item to itself")

    @property
    def key(self) -> tuple[int, tuple[str, int, int], tuple[str, int, int]]:
        """S-162-2: a graph's edges sort by type, then `src`, then `dst`"""
        return self.type.order, self.src.order, self.dst.order


class Answer(StrEnum):
    """Spec 162 section 3: whether the gate takes an item; `unknown` reads as no"""

    YES = "yes"
    NO = "no"
    UNKNOWN = "unknown"


class Action(StrEnum):
    """Spec 162 section 3: what the gate would do with an item it takes"""

    BUILD = "build"
    REVIEW = "review"
    LAND = "land"
    NONE = "none"


@dataclass(frozen=True, slots=True)
class Because:
    """Spec 162 section 3: one reason a take is not yes: its clause, the item it is on (None for
    a clause with no item), why, what clears it and who holds that step"""

    clause: str
    on: ItemRef | None
    reason: str
    clears: str
    who: Holder

    def __post_init__(self) -> None:
        for name in ("clause", "reason", "clears"):
            _typed("a because", name, getattr(self, name), str)
        _typed("a because", "on", self.on, ItemRef, optional=True)
        _typed("a because", "who", self.who, Holder)


@dataclass(frozen=True, slots=True)
class Take:
    """Spec 162 section 3: will the gate take this node: its answer, its action, when it changes
    on its own (None when nothing does) and why it is not yes, empty for yes alone"""

    answer: Answer
    action: Action
    when: dt.datetime | None
    because: tuple[Because, ...]

    def __post_init__(self) -> None:
        _typed("a take", "answer", self.answer, Answer)
        _typed("a take", "action", self.action, Action)
        if self.when is not None:
            _moment(self.when, "a take's when")
        _items("a take", "because", self.because, Because)
        if (self.answer is Answer.YES) == bool(self.because):
            raise ValueError("a take's because is empty for yes and holds at least one entry otherwise")


@dataclass(frozen=True, slots=True)
class Node:
    """Spec 162 section 1: one item of the graph. An unread one carries why, and no open, state or
    holder; a truncated one carries no take and is followed no further (section 2). `labels` are
    its cache row's, sorted (S-162-24); `needs` the `clears` of its take's `because`, in order"""

    kind: Kind | None
    title: str | None
    labels: tuple[str, ...]
    open: bool | None
    state: str | None
    holder: Holder | None
    needs: tuple[str, ...]
    take: Take | None
    truncated: bool
    unread: str | None = None

    def __post_init__(self) -> None:
        _typed("a node", "kind", self.kind, Kind, optional=True)
        for name in ("title", "state", "unread"):
            _typed("a node", name, getattr(self, name), str, optional=True)
        _typed("a node", "open", self.open, bool, optional=True)
        _typed("a node", "holder", self.holder, Holder, optional=True)
        _typed("a node", "take", self.take, Take, optional=True)
        _typed("a node", "truncated", self.truncated, bool)
        _items("a node", "labels", self.labels, str)
        _items("a node", "needs", self.needs, str)
        if self.labels != tuple(sorted(self.labels)):
            raise ValueError(f"a node's labels are sorted, got {self.labels!r}")
        if self.unread is not None and (
            self.open is not None or self.state is not None or self.holder is not None or self.labels
        ):
            raise ValueError("an unread node carries why, and no open, state, holder or labels")
        if self.unread is None and (self.kind is None or self.open is None):
            raise ValueError("a node read carries its kind and whether it is open")
        if self.kind is Kind.GOAL and self.labels:
            raise ValueError("a goal carries no labels")


@dataclass(frozen=True, slots=True)
class Detail:
    """Spec 162 section 1: the root's own fields that are no relation, carried over from spec
    161's answer: an issue's or a pull request's walk reading, step, verdict and markers, a goal's
    horizon (`by`), and the facts of each"""

    own: Holder | None = None
    step: str | None = None
    walk: Walk | None = None
    reason: str | None = None
    until: dt.datetime | None = None
    session: str | None = None
    walk_error: str | None = None
    tier: int | None = None
    verdict: Record | None = None
    verdict_error: str | None = None
    unknown: tuple[str, ...] = ()
    by: str | None = None
    facts: Record | GoalFacts | None = None

    def __post_init__(self) -> None:
        _typed("a detail", "own", self.own, Holder, optional=True)
        for name in ("step", "reason", "session", "walk_error", "verdict_error", "by"):
            _typed("a detail", name, getattr(self, name), str, optional=True)
        _typed("a detail", "walk", self.walk, Walk, optional=True)
        _typed("a detail", "tier", self.tier, int, optional=True)
        _typed("a detail", "verdict", self.verdict, Mapping, optional=True)
        _typed("a detail", "facts", self.facts, (Mapping, GoalFacts), optional=True)
        _items("a detail", "unknown", self.unknown, str)
        if self.until is not None:
            _moment(self.until, "a detail's until")


@dataclass(frozen=True, slots=True)
class ItemGraph:
    """S-162-2, D-213: `items show`'s answer: the root's ref, the clock it was derived at, its
    nodes keyed by ref in `ItemRef` order, its edges in `EdgeType` order then `src` then `dst`,
    and the root's detail (D-216: no cache ages). It refuses a graph whose parts don't fit: section 4's
    invariants of `needs` and `clears` are `item_graph.graph`'s, since a view may drop a node a
    take names"""

    root: ItemRef
    as_of: dt.datetime
    nodes: Mapping[ItemRef, Node]
    edges: tuple[Edge, ...]
    detail: Detail

    def __post_init__(self) -> None:
        _typed("a graph", "root", self.root, ItemRef)
        _moment(self.as_of, f"{self.root}'s graph's as_of")
        _typed(self.root, "nodes", self.nodes, Mapping)
        _items(self.root, "edges", self.edges, Edge)
        _typed(self.root, "detail", self.detail, Detail)
        refs = tuple(self.nodes)
        if not all(isinstance(r, ItemRef) for r in refs) or not all(isinstance(n, Node) for n in self.nodes.values()):
            raise ValueError(f"{self.root}: a graph's nodes are Nodes keyed by ItemRef")
        if self.root not in self.nodes:
            raise ValueError(f"{self.root}: a graph's root is one of its nodes")
        if any(a >= b for a, b in zip(refs, refs[1:], strict=False)):
            raise ValueError(f"{self.root}: a graph's nodes are in ItemRef order")
        for edge in self.edges:
            if edge.src not in self.nodes or edge.dst not in self.nodes:
                raise ValueError(f"{self.root}: the edge {edge.src} -> {edge.dst} ends at an item that is no node")
        keys = [e.key for e in self.edges]
        if len(set(keys)) != len(keys):
            raise ValueError(f"{self.root}: a graph holds one edge of a type from one item to another")
        if keys != sorted(keys):
            raise ValueError(f"{self.root}: a graph's edges are in EdgeType order, then src, then dst")
        for ref, node in self.nodes.items():
            if node.truncated and node.take is not None:
                raise ValueError(f"{ref}: a truncated node carries no take")
            if not node.truncated and node.take is None:
                raise ValueError(f"{ref}: an expanded node carries its take")
