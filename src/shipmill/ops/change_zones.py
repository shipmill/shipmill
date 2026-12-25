"""The zones found in a change (spec 030), each at its level with why, and what a classification reads of
GitHub"""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Protocol

from shipmill.domain.gate.decision_log import Candidate, candidates
from shipmill.domain.gate.pull_change import IssueParent, PullChange, RunAttempt, RunJob, SpecIssue
from shipmill.policy.change_base import ChangeBase, PathLevel
from shipmill.policy.decide import Level, Zone


class Pulls(Protocol):
    """What classify reads of a pull request, and of the runs its Proof: lines name; every read
    is a GET (spec 063)"""

    def pull_change(self, number: int) -> PullChange: ...

    def text_at(self, sha: str, path: str) -> str: ...

    def run_attempt(self, run: int, attempt: int | None) -> RunAttempt: ...

    def attempt_jobs(self, run: int, attempt: int) -> tuple[RunJob, ...]: ...

    def blob_at(self, sha: str, path: str) -> str: ...

    def spec_issue(self, number: int) -> SpecIssue: ...

    def issue_parent(self, number: int) -> IssueParent | None: ...

    def plan_state(self, repo: str, number: int, maintainers: frozenset[str]) -> str | None: ...


@dataclass(frozen=True, slots=True)
class Detected:
    """A zone code detects in a change, at the base's level, with why, and the changed paths
    that put it in, each at its own level (none for a zone detected without a path rule); floor
    is the least a rule holds it at whatever [decisions] sets, which no earned bound lowers
    (spec 087's widening of [agents.sandbox], D-110)"""

    zone: Zone
    level: Level
    reason: str
    paths: tuple[PathLevel, ...] = ()
    floor: Level | None = None


@dataclass(frozen=True, slots=True)
class Classification:
    zones: tuple[Detected, ...]
    candidates: tuple[Candidate, ...]

    @property
    def level(self) -> Level | None:
        """The strictest level among the zones; None when code detects none"""
        return Level.strictest(z.level for z in self.zones) if self.zones else None


class Found:
    """The reasons found per zone, kept in the zone table's order, with the changed paths that
    put each zone in. A part only sets a path's level: it never adds a zone (S-057-7)"""

    def __init__(self, base: ChangeBase) -> None:
        self.base = base
        self._reasons: dict[Zone, list[str]] = {}
        self._paths: dict[Zone, dict[str, PathLevel]] = {}
        self._pathless: set[Zone] = set()  # zones a rule put in without a path, at the zone's level
        self._floors: dict[Zone, Level] = {}  # the least a rule holds a zone at, whatever the base sets

    def at_least(self, zone: Zone, level: Level) -> None:
        """Hold the zone at level or stricter, whatever [decisions] sets it to (spec 087); a
        floor is no path's, so an earned bound (spec 083) never lowers it"""
        self._floors[zone] = Level.strictest([level, self._floors.get(zone, level)])

    def add(self, zone: Zone, reason: str, path: str | None = None) -> None:
        if path is None:
            self._pathless.add(zone)
        else:
            at = self._paths.setdefault(zone, {}).setdefault(path, self.base.path_level(zone, path))
            reason += at.note()
        listed = self._reasons.setdefault(zone, [])
        if reason not in listed:
            listed.append(reason)

    def _level(self, zone: Zone) -> Level:
        """The strictest among the zone's paths' levels, and the zone's own when a rule without
        a path put it in"""
        levels = [p.level for p in self._paths.get(zone, {}).values()]
        if zone in self._pathless:
            levels.append(self.base.level(zone))
        if zone in self._floors:
            levels.append(self._floors[zone])
        return Level.strictest(levels)

    def result(self, paths: Sequence[str]) -> Classification:
        detected = tuple(
            Detected(
                zone,
                self._level(zone),
                "; ".join(self._reasons[zone]),
                tuple(self._paths.get(zone, {}).values()),
                self._floors.get(zone),
            )
            for zone in Zone
            if zone in self._reasons
        )
        return Classification(detected, () if self.base.log is None else candidates(self.base.log, paths))
