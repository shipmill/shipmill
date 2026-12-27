"""`script decisions find`'s view: each decision with its rule"""

from shipmill.commands.script_decisions_find import Applying, Outcome
from shipmill.domain.gate.decision_log import LOGS
from shipmill.views.base import Exits, View


def lines(answer: Applying, _: tuple[str, ...]) -> list[str]:
    if answer.outcome is Outcome.NO_LOG:
        return [f"none: no {' or '.join(LOGS)}, so nothing has been decided yet"]
    return [line for one in answer.decisions for line in (f"{one.id}: {one.title}", f"  Rule: {one.rule}")]


VIEWS = (
    View(
        Applying,
        text=("outcome", "decisions"),
        exception=lines,
        exits=Exits("outcome", {Outcome.FOUND: 0, Outcome.NO_LOG: 0, Outcome.NONE: 1}),
    ),
)
