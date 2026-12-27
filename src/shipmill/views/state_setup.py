"""`state setup`'s view: exit 1 when a row needs action; its text is a line per row"""

from shipmill.commands.state_setup import Setup
from shipmill.views.base import Exits, View


def lines(answer: Setup, _: tuple[str, ...]) -> list[str]:
    return [f"{row.state:<17} {row.detail}" for row in answer.rows]


VIEWS = (View(Setup, text=("rows",), exception=lines, exits=Exits("action", {True: 1, False: 0})),)
