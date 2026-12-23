"""`shipmill evals compare`'s view: exit 1 when the head is worse, or a run stopped at its budget"""

from shipmill.commands.evals_compare import EvalsCompare, Outcome
from shipmill.views.base import Exits, Rows, View

VIEWS = (
    View(
        EvalsCompare,
        text=("outcome", "budget", "base", "head", "tolerance", "suite_worse"),
        rows=Rows("moved", ("move", "case", "base", "head")),
        exits=Exits("outcome", {Outcome.PASSED: 0, Outcome.WORSE: 1, Outcome.BUDGET_REACHED: 1}),
    ),
)
