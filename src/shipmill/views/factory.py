"""`factory`'s view: exit 1 when a check finds a problem or fails to run (S-169-33, S-044-9). The text is
each check's line, its fixes and its details, in order"""

from shipmill.commands.factory import Factory
from shipmill.views.base import Exits, View


def checks(answer: Factory, _: tuple[str, ...]) -> list[str]:
    return list(answer.lines)


VIEWS = (View(Factory, text=("lines",), exception=checks, exits=Exits("passed", {True: 0, False: 1})),)
