"""`budget spend`'s view: when the count starts, its buckets, and a line per row"""

from shipmill.commands.budget_spend import BudgetSpend
from shipmill.views.base import Rows, View

VIEWS = (
    View(
        BudgetSpend,
        text=("since", "buckets"),
        rows=Rows("rows", ("name", "calls", "points", "unpriced", "requests", "refusals", "waited_s")),
    ),
)
