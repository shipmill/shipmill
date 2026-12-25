"""`script chains path`'s view: a line per item with what it waits for and holds in the path, then the notes"""

from shipmill.commands.script_chains_path import MilestonePath
from shipmill.domain.items.chain import PathRow
from shipmill.views.base import View
from shipmill.views.script_chains_impact import idle_text, titled


def row_text(row: PathRow) -> str:
    waits = f"{row.ref} waits for {row.waiting_for or '-'}"
    return titled(f"{waits}, holds {row.held_in_path} in the path, {idle_text(row)}", row)


def lines(answer: MilestonePath, _: tuple[str, ...]) -> list[str]:
    found = [row_text(row) for row in answer.rows] or [f"milestone {answer.milestone}: nothing open"]
    return [*found, *(f"note: {note}" for note in answer.notes)]


VIEWS = (View(MilestonePath, text=("milestone", "rows", "notes"), exception=lines),)
