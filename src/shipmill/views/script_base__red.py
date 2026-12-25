"""`script base-red`'s view: the state and the head, then a line per run, merge and open item. Any reading
exits 0"""

from shipmill.commands.script_base__red import BaseRed
from shipmill.domain.gate.red_base import BlamedMerge
from shipmill.views.base import View


def merge(found: BlamedMerge) -> str:
    parts = [f"candidate: {found.sha[:7]} " + (f"#{found.pull}" if found.pull is not None else "no pull request")]
    parts.append("revertable" if found.revertable else f"not revertable: {found.reason}")
    if found.unjudged:
        parts.append("unjudged" + "".join(f", rerun: {url}" for url in found.rerun))
    return "; ".join(parts)


def lines(found: BaseRed, _asked: tuple[str, ...]) -> list[str]:
    return [
        f"{found.state} {found.branch}@{found.sha[:7]}",
        *(f"pending: {one.url}" for one in found.pending),
        *(f"rerun: {url}" for url in found.rerun),
        *map(merge, found.candidates),
        *(f"repair: #{n}" for n in found.repair),
        *(f"asked: #{n}" for n in found.asked),
    ]


SHOWN = ("state", "branch", "sha", "pending", "rerun", "candidates", "repair", "asked")
VIEWS = (View(BaseRed, text=SHOWN, exception=lines),)
