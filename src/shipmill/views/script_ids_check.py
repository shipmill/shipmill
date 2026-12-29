"""`script ids check`'s view: a line per id nobody reserved, and the command that reserves them"""

from shipmill.commands.script_ids_check import IdsChecked, Outcome
from shipmill.views.base import Exits, View

VIEWS = (
    View(
        IdsChecked,
        text=("unreserved", "fix"),
        exception=lambda answer, _: [
            *(f"{id}: nobody reserved it" for id in answer.unreserved),
            *([] if answer.fix is None else [f"run `{answer.fix}`; renumber an id it reads as taken"]),
        ],
        exits=Exits("outcome", {Outcome.PASSED: 0, Outcome.UNRESERVED: 1}),
    ),
)
