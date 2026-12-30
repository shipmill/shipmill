"""`script ids reserve`'s view: a line per id"""

from shipmill.commands.script_ids_reserve import IdsReserved, Outcome
from shipmill.views.base import Exits, View

VIEWS = (
    View(
        IdsReserved,
        text=("reserved", "taken"),
        exception=lambda answer, _: [
            *(f"{id}: reserved" for id in answer.reserved),
            *(f"{id}: taken, so renumber it" for id in answer.taken),
        ],
        exits=Exits("outcome", {Outcome.RESERVED: 0, Outcome.TAKEN: 1}),
    ),
)
