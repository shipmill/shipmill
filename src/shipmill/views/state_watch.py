"""`state watch`'s view: exit 1 when a row needs action; its text is a line per row, its fix on a line of its
own, after what the read has to say"""

from collections.abc import Mapping

from shipmill.commands.state_watch import Watched
from shipmill.domain.gate.watch_row import row_text
from shipmill.views.base import Exits, View


def text_of(row: Mapping[str, object]) -> list[str]:
    fix = row["fix"]
    said = row_text(str(row["state"]), str(row["subject"]), str(row["detail"]), None if fix is None else str(fix))
    return said.split("\n")


def lines(answer: Watched, _: tuple[str, ...]) -> list[str]:
    return [*answer.notes, *(line for row in answer.rows for line in text_of(row))]


VIEWS = (View(Watched, text=("notes", "rows"), exception=lines, exits=Exits("action", {True: 1, False: 0})),)
