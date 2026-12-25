"""The view of `link`, `unlink` and their `script chains` forms: a line for each thing the command did"""

from shipmill.ops.link import Linking
from shipmill.views.base import View


def _lines(answer: Linking, asked: tuple[str, ...]) -> list[str]:
    return list(answer.lines)


VIEWS = (View(Linking, ("item", "other", "link", "error", "lines"), _lines),)
