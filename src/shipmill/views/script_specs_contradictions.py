"""`script specs contradictions`' view: a line per finding"""

from shipmill.commands.script_specs_contradictions import Contradictions, Outcome
from shipmill.views.base import Exits, View


def lines(answer: Contradictions, _: tuple[str, ...]) -> list[str]:
    return [finding.at(answer.spec) for finding in answer.findings] or ["no contradictions found"]


VIEWS = (
    View(
        Contradictions,
        text=("spec", "findings"),
        exception=lines,
        exits=Exits("outcome", {Outcome.NONE: 0, Outcome.FOUND: 1}),
    ),
)
