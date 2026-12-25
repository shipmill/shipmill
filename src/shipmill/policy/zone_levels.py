"""Every zone at its level (spec 030): the zones an agent decides in by [decisions], then the release
side's and the agent stages by [autonomy]"""

from collections.abc import Mapping
from dataclasses import dataclass

from shipmill.policy.autonomy import Autonomy, AutonomyPolicy
from shipmill.policy.decide import ZONES, DecisionPolicy, Level, Part, ReleaseZone, Source, Zone


@dataclass(frozen=True, slots=True)
class ZoneLevel:
    """A zone, its level (None: agents take no part, as under [autonomy] observe), its floor, where the
    level comes from, its parts (spec 057), and the bound [decisions.earned] sets it (spec 083; None: a
    pull request earns nothing there)"""

    zone: Zone | ReleaseZone
    level: Level | None
    floor: Level | None
    source: Source
    parts: tuple[Part, ...] = ()
    earned: Level | None = None


# Under propose the proposal issue is the question, so an agent asks
_AGENT: Mapping[Autonomy, Level | None] = {
    Autonomy.ACT: Level.ACT,
    Autonomy.PROPOSE: Level.ASK,
    Autonomy.OBSERVE: None,
}
# From the least to the most held back, to pick the environment the deploy row shows
_HELD = (Autonomy.ACT, Autonomy.PROPOSE, Autonomy.OBSERVE)


def levels(decisions: DecisionPolicy, autonomy: AutonomyPolicy) -> tuple[ZoneLevel, ...]:
    """Every zone, the zone table's in its order, then the release side's. Deploy shows its most
    held-back environment, act when [autonomy] lists none (D-7)"""
    rows = []
    for zone, rule in ZONES.items():
        source = Source.CONFIG if decisions.is_configured(zone) else Source.DEFAULT
        source = Source.FIXED if zone is Zone.DECISION_POLICY else source
        parts, bound = decisions.parts_of(zone), decisions.bound(zone)
        rows.append(ZoneLevel(zone, decisions.level(zone), rule.floor, source, parts, bound))
    stages = {
        ReleaseZone.RELEASE: autonomy.release,
        ReleaseZone.DEPLOY: max(autonomy.deploy.values(), key=_HELD.index, default=Autonomy.ACT),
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
            rows.append(ZoneLevel(release_zone, _AGENT[stages[release_zone]], None, Source.AUTONOMY))
    return tuple(rows)
