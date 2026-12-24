"""`state triage`'s views: exit 1 when a row needs action, a line per issue, or per state with
`--states`"""

from shipmill.commands.state_triage import StateTable, Triage
from shipmill.views.base import Exits, Rows, View

VIEWS = (
    View(
        Triage,
        text=("notes", "room"),
        rows=Rows("rows", ("number", "state", "title", "note", "decided")),
        exits=Exits("action", {True: 1, False: 0}),
    ),
    View(
        StateTable,
        rows=Rows("rows", ("name", "tier", "place", "row", "holder", "step", "refined", "writer", "fact")),
    ),
)
