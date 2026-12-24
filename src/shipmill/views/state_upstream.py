"""`state upstream`'s view: exit 1 when a report needs the coordinator, a line per open report"""

from shipmill.commands.state_upstream import UpstreamReports
from shipmill.views.base import Exits, Rows, View

VIEWS = (
    View(
        UpstreamReports,
        text=("home",),
        rows=Rows("rows", ("ref", "state", "note")),
        exits=Exits("action", {True: 1, False: 0}),
    ),
)
