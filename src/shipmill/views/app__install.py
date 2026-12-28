"""`app-install`'s views: each repo and whether the App covers it, or what `--check` found"""

from shipmill.commands.app__install import AppChecked, AppInstalled, Row
from shipmill.views.base import Exits, View


def _line(row: Row, page: str) -> str:
    if not row.installed:
        return f"not installed on {row.repo}; install it at {page}"
    return f"{'already ' if row.action == 'none' else ''}installed on {row.repo}"


def lines(found: AppInstalled, asked: tuple[str, ...]) -> list[str]:
    return [_line(row, found.page) for row in found.repos]


def checked(found: AppChecked, asked: tuple[str, ...]) -> list[str]:
    return [found.summary]


VIEWS = (
    View(AppInstalled, ("repos", "page"), exception=lines, exits=Exits("complete", {True: 0, False: 1})),
    View(AppChecked, ("summary",), exception=checked, exits=Exits("reads", {True: 0, False: 1})),
)
