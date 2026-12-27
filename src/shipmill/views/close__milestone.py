"""`close-milestone`'s view: its lines, off a terminal too, since the workflow's summary keeps them. A read or a
write that failed exits 1"""

from shipmill.commands.close__milestone import MilestoneClosed
from shipmill.views.base import Exits, View


def lines(answer: MilestoneClosed, _: tuple[str, ...]) -> list[str]:
    return answer.said.split("\n") if answer.said else []


VIEWS = (
    View(
        MilestoneClosed,
        text=("said",),
        exception=lines,
        record="said",
        exits=Exits("failed", {False: 0, True: 1}),
    ),
)
