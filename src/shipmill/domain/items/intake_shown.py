"""The rows `state intake` shows (specs 028, 074, 101, 106 and 110), as another command reads them: a
request or an opportunity, a goal's plan, a project's head, a goal's state and what spec 027's report
reads of a goal, with the two limits a product counts under.

Lifted from `commands/state_intake.py` (spec 169, slice 19), so the watch's rules take a row and never
its printed line.
"""

from collections.abc import Mapping
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class IntakeRow:
    """A request, or an opportunity with its members; `author`, `association` and `handed` are null in a
    state that places no opener, and `decided` without a decision note"""

    number: int
    kind: str
    state: str
    title: str
    thumbs: int
    members: tuple[int, ...]
    note: str
    author: str | None = None
    association: str | None = None
    handed: str | None = None
    decided: Mapping[str, object] | None = None


@dataclass(frozen=True, slots=True)
class PlanShown:
    """A goal's plan that is due or waits (`kind` goal), or a plan issue (`kind` plan); what a state
    doesn't have is null"""

    goal: str | None
    kind: str
    number: int | None
    state: str
    title: str
    note: str
    author: str | None
    association: str | None
    kept: tuple[str, ...] | None = None
    dropped: tuple[object, ...] | None = None
    follows: int | None = None
    missing: tuple[str, ...] | None = None
    hold: Mapping[str, object] | None = None
    answer_by: str | None = None


@dataclass(frozen=True, slots=True)
class HeadShown:
    """A project's head"""

    number: int
    state: str
    title: str
    note: str
    holder: str | None
    check: int | None
    parts: Mapping[str, int]


@dataclass(frozen=True, slots=True)
class GoalStateShown:
    """A goal's state; a goal proposal's row has its issue's number and no goal"""

    goal: str | None
    number: int | None
    state: str
    title: str
    note: str
    holder: str | None
    by: str | None


@dataclass(frozen=True, slots=True)
class GoalReportShown:
    """What spec 027's report reads of one goal"""

    goal: str
    goal_kind: str | None
    status: str
    value_text: str | None
    met_weeks: int
    stalled: bool
    weeks_unserved: int
    ended: str | None


@dataclass(frozen=True, slots=True)
class InFlight:
    """The product's outcomes in flight under [agents] outcomes"""

    home: str
    limit: int
    in_flight: int
    room: int


@dataclass(frozen=True, slots=True)
class Active:
    """The product's active projects under [agents] projects"""

    home: str
    limit: int
    active: int
    room: int
