"""Spec 056, S-159-17: the land window's one rule, lifted from `model.py` (spec 166 section 4),
which imports it back: whether the window holds a READY pull request now, and the `queued:` line
that says so. `policy.land_window.at` builds the window it reads; the clock is an argument.
"""

import datetime as dt
from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum


@dataclass(frozen=True, slots=True)
class WindowNow:
    """Spec 056: the land window as one reader sees it at its clock: its zone, open or not, the
    next opening when closed, and when the spacing lets the next held merge through, each in the
    window's zone"""

    timezone: str
    open: bool
    opens: dt.datetime | None
    next_merge: dt.datetime


class Hold(StrEnum):
    """Why the land window holds a READY pull request"""

    CLOSED = "closed"  # S-056-4
    SPACING = "spacing"  # S-056-5


@dataclass(frozen=True, slots=True)
class QueuedLine:
    hold: Hold
    text: str


def queued(window: WindowNow, held: Sequence[str], now: dt.datetime) -> tuple[QueuedLine, ...]:
    """S-159-17, spec 056: the one window rule. The `queued:` line of a READY pull request with
    held labels at now, which makes it QUEUED: while the window is closed, and while it is open
    and the spacing's next held merge is later than now; none when nothing holds it, and it reads
    READY. `pr_gate.py`'s window step and every reader of a stored verdict apply it"""
    if not held:
        return ()
    if not window.open:
        opens = "doesn't open within a week" if window.opens is None else f"opens {window.opens:%Y-%m-%d %H:%M}"
        return (QueuedLine(Hold.CLOSED, f"held by the land window ({', '.join(held)}); {opens} {window.timezone}"),)
    if window.next_merge > now:
        spacing = f"spacing: the next held merge after {window.next_merge:%H:%M} {window.timezone}"
        return (QueuedLine(Hold.SPACING, spacing),)
    return ()
