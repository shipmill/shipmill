"""`script landed`'s view: a line per commit; exit 1 when one didn't land"""

from shipmill.commands.script_landed import Fate, Landed, Looked
from shipmill.views.base import Exits, View


def said(looked: Looked, onto: str) -> str:
    copy = (looked.copy or "")[:7]
    match looked.fate:
        case Fate.ON_REF:
            return f"on {onto} itself"
        case Fate.COPIED:
            return f"landed as {copy}"
        case Fate.COPIED_BUT_CHANGELOG:
            return f"landed as {copy} (CHANGELOG.md differs)"
        case Fate.CHANGELOG_ALONE:
            return "changes only CHANGELOG.md; compare by hand"
        case Fate.NOT_LANDED:
            return "NOT LANDED"


def lines(found: Landed, _asked: tuple[str, ...]) -> list[str]:
    return [*found.notes, *(f"{one.commit[:7]} {said(one, found.onto)}: {one.subject}" for one in found.commits)]


VIEWS = (View(Landed, text=("onto", "commits", "notes"), exception=lines, exits=Exits("landed", {True: 0, False: 1})),)
