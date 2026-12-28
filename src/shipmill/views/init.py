"""`init`'s view: each file it wrote and what is left to a person"""

from shipmill.commands.init import Initialized
from shipmill.domain.release.caller import CALLER
from shipmill.views.base import View


def lines(found: Initialized, asked: tuple[str, ...]) -> list[str]:
    said = [f"wrote {path}" for path in found.written]
    if found.left is not None:  # S-121-6
        said.append(f"left {found.left} as it is: {CALLER} no longer calls it, so it can be deleted")
    said.append(f"next: {found.next}")
    return said if found.later is None else [*said, found.later]


VIEWS = (View(Initialized, ("written", "left", "next", "later"), exception=lines),)
