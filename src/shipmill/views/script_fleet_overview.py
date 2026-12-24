"""`script fleet overview`'s view: the report's table, a blank line, then the queue's lines"""

from shipmill.commands.script_fleet_overview import Outcome, Overview
from shipmill.views import script_fleet_queue, script_fleet_report
from shipmill.views.base import Exits, View


def lines(answer: Overview, asked: tuple[str, ...]) -> list[str]:
    return [*script_fleet_report.table(answer.report), "", *script_fleet_queue.lines(answer.queue, asked)]


VIEWS = (
    View(
        Overview,
        text=("report", "queue"),
        exception=lines,
        exits=Exits("outcome", {Outcome.CLEAR: 0, Outcome.ACTION: 1, Outcome.FAILED: 2}),
    ),
)
