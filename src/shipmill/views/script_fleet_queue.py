"""`script fleet queue`'s view: a line per row in the queue's order, then one per repo whose read failed, and
the failed walk of --order impact"""

from shipmill.commands.script_fleet_queue import Kind, Outcome, Queue, Waiting
from shipmill.views.base import Exits, View

KIND_WIDTH = max(len(kind) for kind in Kind)


def waited_text(minutes: int) -> str:
    """How long a row has waited: 3d 4h, 5h, or 12m"""
    days, rest = divmod(minutes, 24 * 60)
    if days:
        return f"{days}d {rest // 60}h"
    return f"{rest // 60}h" if rest >= 60 else f"{rest}m"


def row_text(row: Waiting, width: int) -> str:
    holds = "" if row.holds is None else f" holds {row.holds}"
    placed = f"{row.repo:<{width}} {row.kind:<{KIND_WIDTH}} {f'#{row.number}':<6}"
    return f"{placed} {row.asked}: {row.title}{holds} ({waited_text(row.waited_minutes)})"


def lines(answer: Queue, _: tuple[str, ...]) -> list[str]:
    width = max(map(len, (*(row.repo for row in answer.items), *(e.repo for e in answer.errors))), default=0)
    found = [row_text(row, width) for row in answer.items] or ["nothing waits on the maintainer"]
    found += [f"{failed.repo:<{width}} REPO_ERROR {failed.step}: {failed.error}" for failed in answer.errors]
    if answer.impact_error is not None:
        found.append(f"IMPACT_ERROR chains.py impact: {answer.impact_error}")
    return found


VIEWS = (
    View(
        Queue,
        text=("items", "errors", "impact_error"),
        exception=lines,
        exits=Exits("outcome", {Outcome.CLEAR: 0, Outcome.ACTION: 1, Outcome.FAILED: 2}),
    ),
)
