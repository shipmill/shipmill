"""`autonomy`'s view: the open holds, then a line per stage: its level, its level now and its source"""

from shipmill.commands.autonomy import Autonomy
from shipmill.views.base import View


def lines(answer: Autonomy, asked: tuple[str, ...]) -> list[str]:
    width = max(18, *(len(row.stage) for row in answer.stages))
    return [
        *(f"hold: {issue}" for issue in answer.hold),
        *(row.text(width) for row in answer.stages),
        *(f"refused: {key['key']} {key['why']}; {key['fix']}" for key in answer.refused),
    ]


VIEWS = (View(Autonomy, ("hold", "stages", "refused"), lines),)
