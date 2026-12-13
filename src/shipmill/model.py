"""Spec 146: the model layer's module (`docs/domain-inventory.md`, Layers). One declaration of who
holds an open item, of the open item's record, and of the rules that fill its holder and chain.

It reads and never writes: it imports nothing that reads GitHub, git or the host, and nothing
from the modules that build the record from the repo's facts (`item_status`, `queue`). An issue
line's holder rule, `held_by`, stays in `triage_state.py`, which computes it for its JSON line;
the package reads its value as a `Holder` (S-094-4, #2485), as spec 127 reads the state table.
"""

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum

from shipmill.errors import ReleaseError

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


@dataclass(frozen=True, slots=True, order=True)
class ItemRef:
    """An issue or pull request as owner/name#N; compared case-blind on its repo"""

    repo: str
    number: int

    @classmethod
    def parse(cls, text: str) -> ItemRef:
        found = REF.fullmatch(text)
        if found is None:
            raise ReleaseError(f"{text!r} is no owner/name#N reference")
        return cls(found["repo"], int(found["number"]))

    @property
    def key(self) -> tuple[str, int]:
        return self.repo.casefold(), self.number

    def __str__(self) -> str:
        return f"{self.repo}#{self.number}"

    def shown(self, home: ItemRef) -> str:
        """#N in home's repo, else owner/name#N"""
        return f"#{self.number}" if self.repo.casefold() == home.repo.casefold() else str(self)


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
    waits_on: tuple[str, ...]
    conditions: tuple[Condition, ...]
    blocks: tuple[Waiter, ...] = ()
    parent: str | None = None
    answer_by: str | None = None  # S-094-17: an open goal plan's answer date, from its PLAN_STATE row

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
            "waits_on": list(self.waits_on),
            "parent": self.parent,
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
