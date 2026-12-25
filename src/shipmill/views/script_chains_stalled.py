"""`script chains stalled`'s view: `impact`'s line per head, then the notes"""

from shipmill.commands.script_chains_stalled import Outcome, Stalled
from shipmill.views.base import Exits, View
from shipmill.views.script_chains_impact import held_text


def lines(answer: Stalled, _: tuple[str, ...]) -> list[str]:
    return [*map(held_text, answer.rows), *(f"note: {note}" for note in answer.notes)]


VIEWS = (
    View(
        Stalled,
        text=("rows", "notes"),
        exception=lines,
        exits=Exits("outcome", {Outcome.CLEAR: 0, Outcome.ACTION: 1}),
    ),
)
