"""`script specs coverage`'s view: each spec, its problems, and a line per criterion with its proofs under it"""

from shipmill.commands.script_specs_coverage import Coverage, Outcome
from shipmill.domain.gate.spec_proofs import CoveredCriterion, CoveredSpec
from shipmill.views.base import Exits, View

NOTES = {Outcome.NO_SPECS: ["no specs"], Outcome.NONE_BUILT: ["no built specs"]}


def criterion(one: CoveredCriterion) -> list[str]:
    unproven = "dropped, no test needed" if one.dropped else "no test proves it"
    return [f"  {one.id}: {one.text}", *(f"    {place}" for place in one.proofs or (unproven,))]


def spec_lines(spec: CoveredSpec) -> list[str]:
    return [
        f"{spec.id}: {spec.title} ({spec.status or 'no status'})",
        *(f"  {problem}" for problem in spec.problems),
        *(line for one in spec.criteria for line in criterion(one)),
        *(f"  {one.id}: no such criterion, yet named by {', '.join(one.proofs)}" for one in spec.unknown),
    ]


def lines(answer: Coverage, _: tuple[str, ...]) -> list[str]:
    return NOTES.get(answer.outcome) or [line for spec in answer.specs for line in spec_lines(spec)]


VIEWS = (
    View(
        Coverage,
        text=("outcome", "specs"),
        exception=lines,
        exits=Exits("outcome", {Outcome.COVERED: 0, Outcome.NO_SPECS: 0, Outcome.NONE_BUILT: 0, Outcome.MISSING: 1}),
    ),
)
