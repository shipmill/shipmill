"""`merge-checks`' view: a line per required check, then the summing line, as doctor's rows read. The exit
code is 0 whatever the reading says"""

from shipmill.commands.merge__checks import MergeChecks
from shipmill.views.base import View


def lines(answer: MergeChecks, asked: tuple[str, ...]) -> list[str]:
    return [
        *(f"PASS merge-checks: {check['line']}" for check in answer.required),
        f"{answer.status} merge-checks: {answer.summary}",
    ]


VIEWS = (View(MergeChecks, ("required", "status", "summary"), lines),)
