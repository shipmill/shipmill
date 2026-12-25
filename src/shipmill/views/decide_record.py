"""`decide record`'s view: a line per area, such as
`RAISED  src/app  v1.4.0 failed in production (#212), 1 of 3 clean releases since (v1.4.1)`"""

from shipmill.commands.decide_record import AreaRow, DecideRecord
from shipmill.views.base import View

NO_RECORD = "no failed release on record"


def line(row: AreaRow, needed: int) -> str:
    named = f" ({', '.join(row.clean)})" if row.clean else ""
    clean = f"{len(row.clean)} of {needed} clean releases since{named}"
    return f"{row.state.upper():<7} {row.area}  {row.tag} failed in {row.env} (#{row.incident}), {clean}"


def lines(answer: DecideRecord, asked: tuple[str, ...]) -> list[str]:
    return [line(row, answer.clean_releases) for row in answer.areas] or [NO_RECORD]


VIEWS = (View(DecideRecord, ("clean_releases", "areas"), lines),)
