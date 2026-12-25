"""`script chains show`'s view: a line per item with who does it and what holds it, then the notes"""

from shipmill.commands.script_chains_show import Chain, Outcome
from shipmill.domain.items.chain import ChainRow
from shipmill.views.base import Exits, View


def row_text(row: ChainRow) -> str:
    if row.title is None or row.executor is None:  # nothing an untrusted or unreadable item says is shown
        return f"{row.ref} {row.state}"
    held = " -> ".join(map(str, row.cycle)) if row.cycle else " ".join(map(str, row.holds))
    state = f"{row.state} ({held})" if held else str(row.state)
    return "  ".join([str(row.ref), row.title, row.executor, state, *([row.gate] if row.gate else [])])


def lines(answer: Chain, _: tuple[str, ...]) -> list[str]:
    return [*map(row_text, answer.rows), *(f"note: {note}" for note in answer.notes)]


VIEWS = (
    View(
        Chain,
        text=("rows", "notes"),
        exception=lines,
        exits=Exits("outcome", {Outcome.CLEAR: 0, Outcome.ACTION: 1}),
    ),
)
