"""`script specs find`'s view: a line per spec"""

from shipmill.commands.script_specs_find import Matches, Outcome
from shipmill.views.base import Exits, View

VIEWS = (
    View(
        Matches,
        text=("specs",),
        exception=lambda answer, _: [f"{spec.id}: {spec.title}  ({spec.path})" for spec in answer.specs],
        exits=Exits("outcome", {Outcome.FOUND: 0, Outcome.NONE: 1}),
    ),
)
