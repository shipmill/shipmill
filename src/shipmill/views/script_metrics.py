"""`script metrics`' views: the window and a line per measure, or the markdown table as it is"""

from shipmill.commands.script_metrics import Metrics, MetricsTable
from shipmill.views.base import Rows, View

VIEWS = (
    View(Metrics, text=("repo", "days", "start", "end"), rows=Rows("measures", ("measure", "text", "detail"))),
    View(MetricsTable, bare="markdown"),
)
