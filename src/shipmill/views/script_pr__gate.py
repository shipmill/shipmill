"""`script pr-gate`'s view: each pull request's lines, and the exit code of the worst verdict"""

from shipmill.commands.script_pr__gate import Exit, PrGate
from shipmill.views.base import Exits, View


def lines(found: PrGate, _asked: tuple[str, ...]) -> list[str]:
    return [line for pull in found.prs for line in pull.lines]


VIEWS = (View(PrGate, text=("prs",), exception=lines, exits=Exits("exit", {code: code.value for code in Exit})),)
