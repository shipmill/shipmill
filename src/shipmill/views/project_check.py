"""`project check`'s view: the check issue's URL, or on a dry run what it would write"""

from shipmill.ops.project_check import Checked
from shipmill.views.base import View


def _lines(answer: Checked, asked: tuple[str, ...]) -> list[str]:
    if answer.dry_run:
        return [line for text in answer.lines for line in text.split("\n")]
    return [f"already filed: {answer.url}" if answer.already else str(answer.url)]


VIEWS = (View(Checked, ("item", "issue", "url", "dry_run", "already", "lines"), _lines),)
