"""`ruleset`'s view: the body alone, the JSON document `gh api --input -` reads"""

import json

from shipmill.commands.ruleset import Ruleset
from shipmill.views.base import View


def lines(answer: Ruleset, _: tuple[str, ...]) -> list[str]:
    return json.dumps(answer.body, indent=2).split("\n")


VIEWS = (View(Ruleset, text=("body",), exception=lines, record="body"),)
