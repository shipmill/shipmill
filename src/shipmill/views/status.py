"""`status`'s views: exit 1 when a row needs action (S-169-31). The picture's text is the heading with
the verdict, then the summary's lines, after what the reads had to say; `--rows` prints the watch's rows
as `state watch` does"""

from shipmill.commands.status import Status, StatusRows
from shipmill.views.base import Exits, View
from shipmill.views.state_watch import text_of


def picture(answer: Status, _: tuple[str, ...]) -> list[str]:
    return [*answer.notes, answer.heading, *answer.lines]


def rows(answer: StatusRows, _: tuple[str, ...]) -> list[str]:
    return [*answer.notes, *(line for row in answer.rows for line in text_of(row))]


ACTION = Exits("action", {True: 1, False: 0})

VIEWS = (
    View(Status, text=("repo", "verdict", "notes", "lines"), exception=picture, exits=ACTION),
    View(StatusRows, text=("notes", "rows"), exception=rows, exits=ACTION),
)
