"""`shipmill evals check`'s view: exit 1 when a case breaks a rule, or, with `--gate`, while the
suite is short of the gate's counts"""

from shipmill.commands.evals_check import EvalsCheck, Outcome
from shipmill.views.base import Exits, Rows, View

VIEWS = (
    View(
        EvalsCheck,
        text=("outcome", "cases", "gate"),
        rows=Rows("violations", ("path", "rule")),
        exits=Exits("outcome", {Outcome.WELL_FORMED: 0, Outcome.EMPTY: 0, Outcome.BROKEN: 1, Outcome.SHORT: 1}),
    ),
)
