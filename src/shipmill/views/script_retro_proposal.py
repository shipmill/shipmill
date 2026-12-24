"""`script retro proposal`'s view: the title of a new proposal, the earlier one a duplicate repeats, or
how many wait on an answer; exit 1 for a duplicate and for a full pool (S-077-8)"""

from shipmill.commands.script_retro_proposal import Outcome, ProposalCheck
from shipmill.views.base import Exits, View


def lines(found: ProposalCheck, _asked: tuple[str, ...]) -> list[str]:
    if found.duplicate is not None:
        earlier = found.duplicate
        return [f"DUPLICATE #{earlier.number} ({earlier.state}): {earlier.title}"]
    if found.outcome is Outcome.FULL:
        return [f"FULL: {found.waiting} proposals wait on an answer"]
    return [found.title]


VIEWS = (
    View(
        ProposalCheck,
        text=("outcome", "title", "duplicate", "waiting"),
        exception=lines,
        exits=Exits("outcome", {Outcome.NEW: 0, Outcome.DUPLICATE: 1, Outcome.FULL: 1}),
    ),
)
