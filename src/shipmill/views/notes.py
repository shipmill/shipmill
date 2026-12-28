"""`notes`' view: the Markdown alone, on a terminal or off one"""

from shipmill.commands.notes import Notes
from shipmill.views.base import View


def lines(answer: Notes, _: tuple[str, ...]) -> list[str]:
    return answer.notes.removesuffix("\n").split("\n")


VIEWS = (View(Notes, text=("notes",), exception=lines, record="notes"),)
