"""`script specs criteria`'s view: a line per criterion, then the file's problems"""

from shipmill.commands.script_specs_criteria import Criteria, Outcome
from shipmill.views.base import Exits, View

VIEWS = (
    View(
        Criteria,
        text=("criteria", "problems"),
        exception=lambda answer, _: [*(f"{c.id}: {c.text}" for c in answer.criteria), *answer.problems],
        exits=Exits("outcome", {Outcome.READ: 0, Outcome.PROBLEMS: 1}),
    ),
)
