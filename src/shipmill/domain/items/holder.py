"""Spec 166 section 4: who holds an open item, lifted from `model.py` (spec 146, spec 094):
`Holder`, `Who` and the condition that places an item, and the rules that fill its holder and its
chain. `model.py` imports each back.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum

from shipmill.domain.items.step import Step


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
