"""`milestones`' view: a line each, its fix under it"""

from shipmill.commands.milestones import Milestones
from shipmill.views.base import View


def lines(answer: Milestones, _: tuple[str, ...]) -> list[str]:
    found = [line for row in answer.milestones for line in row.text().split("\n")]
    if answer.error is not None:
        return [*found, f"not read: {answer.error}"]
    return found or ["no milestone waits or was overtaken"]


VIEWS = (View(Milestones, ("milestones", "error"), lines),)
