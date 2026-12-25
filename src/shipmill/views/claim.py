"""`shipmill claim`'s view: its lines are sentences, a declared text exception (P-3)"""

from shipmill.ops.claim import Claimed, ClaimList, Outcome
from shipmill.views.base import Exits, View
from shipmill.views.items_show import take_lines


def claimed_lines(found: Claimed, asked: tuple[str, ...] = ()) -> list[str]:
    number = f"#{found.item.number}"
    if found.outcome is Outcome.NOT_READY and found.take is not None:
        take = found.take
        said = f"{found.item} is not claimed to build: its start's take is {take.answer.value}/{take.action.value}"
        return [said, *take_lines(take, found.item)]
    if found.outcome is Outcome.HELD:
        who = "another holder meanwhile" if found.holder is None else f"{found.holder} until {found.until}"
        return [f"{number} claimed by {who}"]
    if found.outcome is Outcome.CLAIMED:
        return [f"claimed {number} until {found.until} as {found.holder}"]
    if found.outcome is Outcome.RELEASED:
        return [f"released {number} as {found.holder}"]
    return [f"{number} not claimed"]


def list_lines(found: ClaimList, asked: tuple[str, ...] = ()) -> list[str]:
    rows = [
        f"#{c.number} unreadable" if c.unreadable else f"#{c.number} {c.holder} until {c.until}" for c in found.claims
    ]
    return rows if found.unread is None else [*rows, f"can't tell which of these items are closed: {found.unread}"]


CLAIMED = View(
    Claimed,
    text=("item", "outcome", "holder", "until", "take"),
    exception=claimed_lines,
    exits=Exits("outcome", {o: int(o in (Outcome.HELD, Outcome.NOT_READY)) for o in Outcome}),
)

LISTED = View(ClaimList, text=("claims", "unread"), exception=list_lines)

VIEWS = (CLAIMED, LISTED)
