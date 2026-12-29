"""`script decisions split`'s view: where the entries are now"""

from shipmill.commands.script_decisions_split import LogSplit
from shipmill.views.base import View

VIEWS = (
    View(
        LogSplit,
        text=("folder", "page", "decisions", "update_first"),
        exception=lambda answer, _: [
            f"{len(answer.decisions)} decisions in {answer.folder}/, a file each; {answer.page} keeps the page",
            answer.update_first,
        ],
    ),
)
