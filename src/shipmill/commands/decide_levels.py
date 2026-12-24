"""`shipmill decide levels` (specs 030, 057, 083): the level of each decision zone, from the working tree's
config or from the one committed at `--ref`"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from shipmill import ops, policy
from shipmill.commands import arguments
from shipmill.decide import ZoneLevel, levels
from shipmill.policy.decide import Level, ReleaseZone, Source, Zone
from shipmill.store import checkout

NAME = "decide levels"
HELP = "each decision zone's level, its floor and where the level comes from (spec 030)"


@dataclass(frozen=True, slots=True)
class PartLevel:
    """S-057-1: the level of a zone's paths that a glob matches"""

    glob: str
    level: Level
    source: Source


@dataclass(frozen=True, slots=True)
class ZoneRow:
    """A zone, its level (null where agents take no part), its floor, where the level comes from, its
    parts, and the level a change earns there (S-083-1; null where it earns nothing)"""

    zone: Zone | ReleaseZone
    level: Level | None
    floor: Level | None
    source: Source
    paths: tuple[PartLevel, ...]
    earned: Level | None

    @classmethod
    def of(cls, row: ZoneLevel) -> ZoneRow:
        parts = tuple(PartLevel(part.glob, part.level, Source.CONFIG) for part in row.parts)
        return cls(row.zone, row.level, row.floor, row.source, parts, row.earned)


@dataclass(frozen=True, slots=True)
class DecideLevels(ops.Result):
    """How long a veto may come, every zone's level, and the config's refused keys (S-052-11)"""

    veto_hours: int
    zones: tuple[ZoneRow, ...]
    refused: tuple[Mapping[str, str], ...]


def read(settings: policy.Settings) -> DecideLevels:
    decisions = settings.decisions
    rows = tuple(ZoneRow.of(row) for row in levels(decisions, settings.autonomy))
    return DecideLevels(NAME, int(decisions.veto_hours), rows, tuple(key.record() for key in settings.refused))


def run(argv: Sequence[str]) -> DecideLevels:
    parser = arguments(NAME, f"Print {HELP}.")
    parser.add_argument("--ref", help="read the config committed at this ref, such as origin/HEAD, not the checkout's")
    args = parser.parse_args(argv)
    root: Path = args.repo
    return read(checkout.required(root) if args.ref is None else checkout.settings_at(root, args.ref))
