"""`doctor`'s view: exit 1 when a row is FAIL; its text is a line per row"""

from shipmill.commands.doctor import Doctor
from shipmill.views.base import Exits, View


def lines(answer: Doctor, _: tuple[str, ...]) -> list[str]:
    return [f"{row.status} {row.name}: {row.detail}" for row in answer.rows]


VIEWS = (View(Doctor, text=("rows",), exception=lines, exits=Exits("failed", {True: 1, False: 0})),)
