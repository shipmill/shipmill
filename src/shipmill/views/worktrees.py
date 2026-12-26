"""`worktrees`' view: a table, one line per worktree under a header"""

from shipmill.commands.worktrees import Row, Worktrees
from shipmill.views.base import View

COLUMNS = ("verdict", "path", "branch", "age", "reason")


def age(hours: int | None) -> str:
    """Whole hours under two days, then days"""
    if hours is None:
        return "-"
    return f"{hours}h" if hours < 48 else f"{hours // 24}d"


def cells(row: Row) -> tuple[str, ...]:
    return row.verdict.value, row.path, row.branch or "-", age(row.age_hours), row.reason or ""


def lines(found: Worktrees, _asked: tuple[str, ...]) -> list[str]:
    rows = [COLUMNS, *(cells(row) for row in found.worktrees)]
    widths = [max(len(row[i]) for row in rows) for i in range(len(COLUMNS) - 1)]
    return ["  ".join([*(c.ljust(w) for c, w in zip(r, widths, strict=False)), r[-1]]).rstrip() for r in rows]


VIEWS = (View(Worktrees, text=("worktrees",), exception=lines),)
