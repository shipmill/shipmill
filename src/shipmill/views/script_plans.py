"""`script plans`' views: exit 2 when the plan breaks a rule, a line per break or per Work item"""

from shipmill.commands.script_plans import Outcome, PlanCheck, PlanItems
from shipmill.views.base import Exits, Rows, View

VIEWS = (
    View(
        PlanCheck,
        text=("outcome",),
        rows=Rows("problems", ("file", "line", "rule")),
        exits=Exits("outcome", {Outcome.WELL_FORMED: 0, Outcome.BROKEN: 2}),
    ),
    View(PlanItems, text=("plan",), rows=Rows("items", ("id", "kind", "issue", "linked", "after", "text"))),
)
