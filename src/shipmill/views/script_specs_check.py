"""`script specs check`'s view: a line per problem"""

from shipmill.commands.script_specs_check import Checked, Outcome
from shipmill.views.base import Exits, View


def lines(answer: Checked, _: tuple[str, ...]) -> list[str]:
    return ["no specs"] if answer.outcome is Outcome.NO_SPECS else list(answer.problems)


VIEWS = (
    View(
        Checked,
        text=("outcome", "problems"),
        exception=lines,
        exits=Exits("outcome", {Outcome.PASSED: 0, Outcome.NO_SPECS: 0, Outcome.PROBLEMS: 1}),
    ),
)
