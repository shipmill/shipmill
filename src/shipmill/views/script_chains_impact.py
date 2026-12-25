"""`script chains impact`'s view: a line per item with what it holds and waits for, then the notes"""

from shipmill.commands.script_chains_impact import Impact
from shipmill.domain.items.chain import ChainRow
from shipmill.views.base import View


def idle_text(row: ChainRow) -> str:
    return "idle -" if row.idle_days is None else f"idle {row.idle_days}d"


def titled(line: str, row: ChainRow) -> str:
    return line if row.title is None else f"{line}  {row.title}"


def held_text(row: ChainRow) -> str:
    aims = f" milestones: {', '.join(row.milestones)}" if row.milestones else ""
    holds = f"{row.ref} holds {row.held} ({row.held_direct} directly)"
    return titled(f"{holds}, waits for {row.waiting_for or '-'}, {idle_text(row)}{aims}", row)


def lines(answer: Impact, _: tuple[str, ...]) -> list[str]:
    return [*map(held_text, answer.rows), *(f"note: {note}" for note in answer.notes)]


VIEWS = (View(Impact, text=("rows", "notes"), exception=lines),)
