"""`state intake`'s view: exit 1 when a row needs action; its text is the autonomy, each limit's count,
and a line per row"""

from shipmill.commands.state_intake import Intake
from shipmill.domain.items.intake_shown import GoalStateShown, HeadShown, IntakeRow, PlanShown
from shipmill.views.base import Exits, View


def request(row: IntakeRow) -> str:
    detail = [f"{len(row.members)} requests, +1 {row.thumbs}" if row.kind == "opportunity" else f"+1 {row.thumbs}"]
    if row.note:
        detail.append(row.note)
    if row.decided is not None:  # S-144-4
        until = row.decided.get("until")
        detail.append(f"decided: {row.decided['choice']}" + (f"; until {until}" if until else ""))
    return f"#{row.number:<5} {row.state:<16} {row.title[:70]}  [{'; '.join(detail)}]"


def plan(row: PlanShown) -> str:
    if row.kind == "plan":
        note = "; ".join(part for part in (row.goal, row.note) if part)
        return f"#{row.number:<5} {row.state:<16} {row.title[:70]}  [{note}]"
    return f"{row.goal:<6} {row.state:<16} {row.title[:70]}  [{row.note}]"


def head(row: HeadShown) -> str:
    return f"{row.state:<17} #{row.number:<6} {row.note}  {row.title}"


def goal(row: GoalStateShown) -> str:
    where = row.goal if row.goal is not None else f"#{row.number}"
    return f"{row.state:<16} {where:<7} {row.note}  {row.title}"


def lines(found: Intake, _headings: tuple[str, ...]) -> list[str]:
    said = [*found.notes, f"intake autonomy: {found.autonomy}"]
    if (flight := found.outcomes) is not None:
        said.append(f"outcomes in flight: {flight.in_flight} of {flight.limit} (product {flight.home})")
    if (active := found.projects) is not None:
        said.append(f"projects active: {active.active} of {active.limit} (product {active.home})")
    said += [request(row) for row in found.rows]
    said += [plan(row) for row in found.plans or ()]
    said += [head(row) for row in found.heads or ()]
    said += [goal(row) for row in found.goals or ()]
    return said


SHOWN = ("notes", "autonomy", "outcomes", "projects", "rows", "plans", "heads", "goals")

VIEWS = (
    View(
        Intake,
        text=SHOWN,
        exception=lines,
        exits=Exits("action", {True: 1, False: 0}),
    ),
)
