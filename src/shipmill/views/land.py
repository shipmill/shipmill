"""`land`'s view: its outputs as one JSON object, on a terminal or off one. `land.yml` searches it for an empty
`"tag"`, so its spacing is part of what the workflow reads"""

import json

from shipmill.commands.land import ReleaseLanded
from shipmill.views.base import View


def lines(answer: ReleaseLanded, _: tuple[str, ...]) -> list[str]:
    return json.dumps(answer.outputs, indent=2).split("\n")


VIEWS = (View(ReleaseLanded, text=("outputs",), exception=lines, record="outputs"),)
