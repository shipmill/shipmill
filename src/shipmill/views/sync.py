"""`sync`'s view: a line per file it changed, on a terminal or off one"""

from shipmill.commands.sync import Synced
from shipmill.views.base import View


def lines(answer: Synced, _: tuple[str, ...]) -> list[str]:
    return [f"synced {path}" for path in answer.changed]


VIEWS = (View(Synced, text=("changed",), exception=lines, record="changed"),)
