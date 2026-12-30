"""`zone levels`' view: the veto hours, then a line per zone with its earned level and parts under it"""

from shipmill.commands.zone_levels import ZoneLevels, ZoneRow
from shipmill.views.base import View, refused_lines


def zone_lines(row: ZoneRow) -> list[str]:
    level, floor = row.level or "none", row.floor or "none"
    lines = [f"{row.zone:<18} {level:<7} floor {floor:<7} {row.source}"]
    if row.earned is not None:
        lines.append(f"  earned {row.earned}  config [decisions.earned]")
    return lines + [f'  part "{p.glob}"  {p.level}  {p.source} [decisions.paths.{row.zone}]' for p in row.paths]


def lines(answer: ZoneLevels, asked: tuple[str, ...]) -> list[str]:
    zones = [line for row in answer.zones for line in zone_lines(row)]
    return [
        f"veto_hours: {answer.veto_hours}",
        *zones,
        *refused_lines(answer.refused),
    ]


VIEWS = (View(ZoneLevels, ("veto_hours", "zones", "refused"), lines),)
