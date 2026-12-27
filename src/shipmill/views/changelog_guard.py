"""`script changelog-guard`'s view: what it found or did, a line each; exit 1 for a problem found and for
nothing to do"""

from shipmill.ops.changelog_guard import Guarded
from shipmill.views.base import Exits, View


def lines(answer: Guarded, _: tuple[str, ...]) -> list[str]:
    return list(answer.said)


VIEWS = (View(Guarded, text=("said",), exception=lines, exits=Exits("done", {True: 0, False: 1}), record="said"),)
