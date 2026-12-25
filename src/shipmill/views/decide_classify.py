"""`decide classify`'s view: the strictest level, a line per zone and per candidate, and for a pull request
the level it lands at with a line per piece of evidence"""

from shipmill.commands.decide_classify import DecideClassify, DecideClassifyPull, LandingLevel
from shipmill.views.base import View

NONE = "none, no zone detected"


def lines(answer: DecideClassify, asked: tuple[str, ...]) -> list[str]:
    return [
        f"level: {answer.level or NONE}",
        *(f"zone: {z.zone} at {z.level}: {z.reason}" for z in answer.zones),
        *(f"candidate: {c.decision}: {c.title}" for c in answer.candidates),
        *(f"refused: {key['key']} {key['why']}; {key['fix']}" for key in answer.refused),
    ]


def landing_lines(landing: LandingLevel) -> list[str]:
    """The landing level, then its evidence, in the evidence table's order; `review record` writes them too"""
    return [f"landing: {landing.level or NONE}", *(e.text() for e in landing.evidence)]


def pull_lines(answer: DecideClassifyPull, asked: tuple[str, ...]) -> list[str]:
    return [*lines(answer, asked), *landing_lines(answer.landing)]


FIELDS = ("level", "zones", "candidates", "refused")
VIEWS = (View(DecideClassify, FIELDS, lines), View(DecideClassifyPull, (*FIELDS, "landing"), pull_lines))
