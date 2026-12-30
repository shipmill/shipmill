"""`zone classify`'s view: the strictest level, a line per zone and per candidate, and for a pull request
the level it lands at with a line per piece of evidence"""

from shipmill.commands.zone_classify import ZoneClassify, ZoneClassifyPull
from shipmill.views.base import View, refused_lines

NONE = "none, no zone detected"


def lines(answer: ZoneClassify, asked: tuple[str, ...]) -> list[str]:
    return [
        f"level: {answer.level or NONE}",
        *(f"zone: {z.zone} at {z.level}: {z.reason}" for z in answer.zones),
        *(f"candidate: {c.decision}: {c.title}" for c in answer.candidates),
        *refused_lines(answer.refused),
    ]


def pull_lines(answer: ZoneClassifyPull, asked: tuple[str, ...]) -> list[str]:
    return [*lines(answer, asked), *answer.landing.lines()]


FIELDS = ("level", "zones", "candidates", "refused")
VIEWS = (View(ZoneClassify, FIELDS, lines), View(ZoneClassifyPull, (*FIELDS, "landing"), pull_lines))
