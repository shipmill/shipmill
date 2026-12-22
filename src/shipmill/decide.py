"""The decision policy (spec 030, D-48): every decision an agent meets falls in a zone, and
each zone has one level, from the config's [decisions] section or the zone's default.

The settings and their parser are `policy.decide`'s since spec 166 section 1; every name is
imported back, so its importers keep working. This module keeps `decide levels`' rows and the
D-n candidates of a change."""

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from shipmill.errors import ReleaseError
from shipmill.policy.autonomy import Autonomy, AutonomyPolicy
from shipmill.policy.decide import _CLEAN_DEFAULT as _CLEAN_DEFAULT
from shipmill.policy.decide import _CLEAN_HIGH as _CLEAN_HIGH
from shipmill.policy.decide import _CLEAN_LOW as _CLEAN_LOW
from shipmill.policy.decide import _DIRECTION_DIR as _DIRECTION_DIR
from shipmill.policy.decide import _DIRECTION_FILE as _DIRECTION_FILE
from shipmill.policy.decide import _FIXED as _FIXED
from shipmill.policy.decide import _LINES_DEFAULT as _LINES_DEFAULT
from shipmill.policy.decide import _LINES_HIGH as _LINES_HIGH
from shipmill.policy.decide import _LINES_LOW as _LINES_LOW
from shipmill.policy.decide import _PART_ZONE_NAMES as _PART_ZONE_NAMES
from shipmill.policy.decide import _RANK as _RANK
from shipmill.policy.decide import _SECURITY_DIR as _SECURITY_DIR
from shipmill.policy.decide import _TAKES_EARNED as _TAKES_EARNED
from shipmill.policy.decide import _VETO_DEFAULT as _VETO_DEFAULT
from shipmill.policy.decide import _VETO_HIGH as _VETO_HIGH
from shipmill.policy.decide import _VETO_LOW as _VETO_LOW
from shipmill.policy.decide import _WHY as _WHY
from shipmill.policy.decide import CLEAN_RELEASES_KEY as CLEAN_RELEASES_KEY
from shipmill.policy.decide import EARNED_KEY as EARNED_KEY
from shipmill.policy.decide import EARNED_ZONES as EARNED_ZONES
from shipmill.policy.decide import MAX_LINES_KEY as MAX_LINES_KEY
from shipmill.policy.decide import PART_ZONES as PART_ZONES
from shipmill.policy.decide import PATHS_KEY as PATHS_KEY
from shipmill.policy.decide import VETO_HOURS_KEY as VETO_HOURS_KEY
from shipmill.policy.decide import CleanReleases as CleanReleases
from shipmill.policy.decide import DecisionPolicy as DecisionPolicy
from shipmill.policy.decide import Earned as Earned
from shipmill.policy.decide import Level as Level
from shipmill.policy.decide import Part as Part
from shipmill.policy.decide import ReleaseZone as ReleaseZone
from shipmill.policy.decide import Source as Source
from shipmill.policy.decide import VetoHours as VetoHours
from shipmill.policy.decide import Zone as Zone
from shipmill.policy.decide import ZoneRule as ZoneRule
from shipmill.policy.decide import _check_floor as _check_floor
from shipmill.policy.decide import _glob_problem as _glob_problem
from shipmill.policy.decide import _level as _level
from shipmill.policy.decide import _log as _log
from shipmill.policy.decide import _part_floor_problem as _part_floor_problem
from shipmill.policy.decide import _part_key as _part_key
from shipmill.policy.decide import _part_zone as _part_zone
from shipmill.policy.decide import _parts as _parts
from shipmill.policy.decide import _zone as _zone
from shipmill.policy.decide import zones as zones

# -- `shipmill decide levels` ------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class ZoneLevel:
    """One row of `decide levels`: a zone, its level (None: agents take no part, as under
    [autonomy] observe), its floor, where the level comes from, its parts (spec 057), and the
    bound [decisions.earned] sets it (spec 083; None: a pull request earns nothing there)"""

    zone: Zone | ReleaseZone
    level: Level | None
    floor: Level | None
    source: Source
    parts: tuple[Part, ...] = ()
    earned: Level | None = None

    def record(self) -> dict[str, object]:
        return {
            "zone": self.zone.value,
            "level": None if self.level is None else self.level.value,
            "floor": None if self.floor is None else self.floor.value,
            "source": self.source.value,
            "paths": [part.record() for part in self.parts],  # S-057-1: [] for a zone without parts
            "earned": None if self.earned is None else self.earned.value,  # S-083-1: null without a bound
        }

    def text(self) -> str:
        """The zone's line, its bound's line, then one line per part under it"""
        level = "none" if self.level is None else self.level.value
        floor = "none" if self.floor is None else self.floor.value
        lines = [f"{self.zone.value:<18} {level:<7} floor {floor:<7} {self.source.value}"]
        if self.earned is not None:
            lines.append(f"  earned {self.earned.value}  {Source.CONFIG.value} [decisions.{EARNED_KEY}]")
        return "\n".join(lines + [part.text() for part in self.parts])


# The level an agent has at a release-side stage: under propose the proposal issue is the question
_AUTONOMY: Mapping[Autonomy, Level | None] = {
    Autonomy.ACT: Level.ACT,
    Autonomy.PROPOSE: Level.ASK,
    Autonomy.OBSERVE: None,
}
# From the least to the most held back, to pick the stage the deploy row shows
_HELD = (Autonomy.ACT, Autonomy.PROPOSE, Autonomy.OBSERVE)


def agent_level(autonomy: Autonomy) -> Level | None:
    """A release-side stage's level for agents: act for act, ask for propose, none for observe"""
    return _AUTONOMY[autonomy]


def levels(decisions: DecisionPolicy, autonomy: AutonomyPolicy) -> tuple[ZoneLevel, ...]:
    """Every zone, the agent zones in the zone table's order, then the release side's. Deploy
    shows its most held-back environment, act when [autonomy] lists none (D-7)"""
    rows = []
    for zone, rule in zones().items():
        if zone is Zone.DECISION_POLICY:
            source = Source.FIXED
        else:
            source = Source.CONFIG if decisions.is_configured(zone) else Source.DEFAULT
        row = ZoneLevel(
            zone, decisions.level(zone), rule.floor, source, decisions.parts_of(zone), decisions.bound(zone)
        )
        rows.append(row)
    deploy = max(autonomy.deploy.values(), key=_HELD.index, default=Autonomy.ACT)
    stages = {
        ReleaseZone.RELEASE: autonomy.release,
        ReleaseZone.DEPLOY: deploy,
        ReleaseZone.ROLLBACK: autonomy.rollback,
        ReleaseZone.INTAKE: autonomy.intake,
        ReleaseZone.UPGRADE: autonomy.upgrade,
        ReleaseZone.TRIAGE: autonomy.triage,
        ReleaseZone.FIX: autonomy.fix,
        ReleaseZone.LAND: autonomy.land,
    }
    for release_zone in ReleaseZone:
        if release_zone is ReleaseZone.BREAKING_RELEASE:  # D-39: a trigger only proposes
            rows.append(ZoneLevel(release_zone, Level.ASK, None, Source.FIXED))
        else:
            rows.append(ZoneLevel(release_zone, agent_level(stages[release_zone]), None, Source.AUTONOMY))
    return tuple(rows)


# -- the D-n candidates of a change ------------------------------------------------------------

_DECISION_ID = re.compile(r"D-[1-9][0-9]*")


@dataclass(frozen=True, slots=True)
class Candidate:
    """An active D-n whose "Applies to" covers a changed path: the session checks whether the
    change departs from it (rule-departure); code can't tell, so it is never a zone"""

    decision: str
    title: str

    def __post_init__(self) -> None:
        if not _DECISION_ID.fullmatch(self.decision):
            raise ReleaseError(f"a decision's id is D-n, got {self.decision!r}")

    def record(self) -> dict[str, str]:
        return {"decision": self.decision, "title": self.title}


def candidates(log: str, paths: Sequence[str]) -> tuple[Candidate, ...]:
    """The active entries of a decisions log that `decisions.py find` gives for paths, by id"""
    module = _log()
    entries: list[Any] = module.parse(log)[0]
    found = [e for e in entries if e.active and any(module.matches(e, path) for path in paths)]
    return tuple(Candidate(f"D-{e.number}", str(e.title)) for e in sorted(found, key=lambda e: e.number))
