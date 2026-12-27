"""`plan`'s view: its outputs as one JSON object, on a terminal or off one"""

import json

from shipmill.commands.plan import Planned
from shipmill.views.base import View


def lines(answer: Planned, _: tuple[str, ...]) -> list[str]:
    return json.dumps(answer.outputs, indent=2).split("\n")


VIEWS = (View(Planned, text=("outputs",), exception=lines, record="outputs"),)
