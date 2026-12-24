"""The weekly retro's windows (spec 112), and what it says of a week beside the week before: each
measure's text, and the pull requests refused or reworked in it"""

import datetime as dt
from collections.abc import Sequence
from dataclasses import dataclass

from shipmill.domain.errors import ShipmillError
from shipmill.domain.measures.measured import Node, Window, timestamp
from shipmill.domain.measures.weekly import Measure


@dataclass(frozen=True, slots=True)
class Week:
    """One week: after start, up to and including end, so a moment is in one week alone"""

    start: dt.datetime
    end: dt.datetime

    def __contains__(self, moment: dt.datetime) -> bool:
        return self.start < moment <= self.end


@dataclass(frozen=True, slots=True)
class WeekReport:
    """`script metrics`' answer over a window: its bounds and each measure"""

    start: dt.datetime
    end: dt.datetime
    measures: tuple[Measure, ...]

    def measure(self, name: str) -> Measure:
        found = [m for m in self.measures if m.measure == name]
        if len(found) != 1:
            raise ShipmillError(f"script metrics gave {len(found)} {name!r} measures, not one")
        return found[0]


@dataclass(frozen=True, slots=True)
class Change:
    """A measure's text in the week before and in this one"""

    measure: str
    previous: str
    current: str


@dataclass(frozen=True, slots=True)
class PullWhy:
    """A pull request the retro lists, and why"""

    number: int
    title: str
    url: str
    why: str


def open_window(now: dt.datetime, days: int) -> Window:
    """This week: from the UTC midnight days before today's to now"""
    midnight = now.astimezone(dt.UTC).replace(hour=0, minute=0, second=0, microsecond=0)
    return Window(midnight - dt.timedelta(days=days), now)


def window_before(start: dt.datetime, days: int) -> Window:
    """The days before a window's start, so it ends where the window starts"""
    return Window(start - dt.timedelta(days=days), start)


def weeks(end: dt.datetime, days: int, count: int) -> list[Week]:
    """count weeks of days, back from end: this week first"""
    length = dt.timedelta(days=days)
    return [Week(end - (k + 1) * length, end - k * length) for k in range(count)]


def compare(previous: WeekReport, current: WeekReport) -> tuple[Change, ...]:
    """Each measure of the current window beside the previous window's, in `script metrics`' order"""
    before = {m.measure: m.text for m in previous.measures}
    missing = [m.measure for m in current.measures if m.measure not in before]
    if missing:
        raise ShipmillError(f"the earlier window has no {', '.join(missing)}")
    return tuple(Change(m.measure, before[m.measure], m.text) for m in current.measures)


def classify(pulls: Sequence[Node], window: Window) -> tuple[tuple[PullWhy, ...], tuple[PullWhy, ...]]:
    """The window's refused pull requests (closed unmerged) and reworked ones (merged after a
    review requested changes), each newest first as gh lists them"""
    refused: list[PullWhy] = []
    reworked: list[PullWhy] = []
    for p in pulls:
        if p["mergedAt"] is None:
            if p["closedAt"] is not None and timestamp(p["closedAt"]) in window:
                refused.append(PullWhy(p["number"], p["title"], p["url"], "closed without a merge"))
            continue
        if timestamp(p["mergedAt"]) not in window:
            continue
        asked = sorted(
            {(r["author"] or {}).get("login", "ghost") for r in p["reviews"] if r["state"] == "CHANGES_REQUESTED"}
        )
        if asked:
            why = "changes requested by @" + ", @".join(asked)
            reworked.append(PullWhy(p["number"], p["title"], p["url"], why))
    return tuple(refused), tuple(reworked)
