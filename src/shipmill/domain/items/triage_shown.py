"""The rows `state triage` shows (specs 046, 127 and 130), as another command reads them: an issue with
its state, and the room left under a limit.

Lifted from `commands/state_triage.py` (spec 169, slice 19), so the watch's rules take a row and never
its printed line.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True, slots=True)
class TriageRow:
    """One issue as triage reads it: its state with the state's tier, place, holder and step (spec
    127), and what the state or the issue adds, each null, or false for a flag, where it doesn't
    apply. An empty list is an answer: `assignees` empty is a hand-off to nobody yet"""

    number: int
    state: str
    title: str
    note: str
    tier: int | None
    place: int | None
    holder: str
    step: str | None
    start: Mapping[str, object] | None = None
    verdict: str | None = None
    proposal: bool = False
    grouped: tuple[int, ...] | None = None
    parked: str | None = None
    direction: bool = False
    decided: Mapping[str, object] | None = None
    parent: str | None = None
    specs: tuple[str, ...] | None = None
    assignees: tuple[str, ...] | None = None
    assign: tuple[str, ...] | None = None
    teams: tuple[str, ...] | None = None
    closed: bool = False
    in_flight: bool = False
    # S-094-18 (D-245): the not-closed targets of its blocked-by relations and marks, and its open sub-issues
    blocked_by: tuple[str, ...] | None = None
    depends: tuple[str, ...] | None = None
    sub_issues: tuple[str, ...] | None = None

    @classmethod
    def of(cls, row: Mapping[str, Any]) -> TriageRow:
        """The row of a rule's line; a key no field holds is a TypeError"""
        given: dict[str, Any] = {k: tuple(v) if isinstance(v, list) else v for k, v in row.items()}
        return cls(**given)


@dataclass(frozen=True, slots=True)
class Room:
    """With --wip: the limit, how many issues are in progress, the room left, and the issues ready to
    start in the order to start them"""

    wip: int
    in_progress: int
    room: int
    ready: tuple[int, ...]
