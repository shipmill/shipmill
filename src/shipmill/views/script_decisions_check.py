"""`script decisions check`'s view: a line per problem"""

from shipmill.commands.script_decisions_check import LogChecked, Outcome
from shipmill.views.base import Exits, View

VIEWS = (
    View(
        LogChecked,
        text=("file", "problems"),
        exception=lambda answer, _: [f"{answer.file}: {problem}" for problem in answer.problems],
        exits=Exits("outcome", {Outcome.PASSED: 0, Outcome.PROBLEMS: 1}),
    ),
)
