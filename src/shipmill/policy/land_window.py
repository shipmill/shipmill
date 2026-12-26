"""The land window, `[land.window]` in .github/shipmill.toml (spec 056): the hours, in one
zone, when a pull request of a held class may merge, and the spacing between such merges.

`read` parses the section and `at` gives the window at a moment, which `domain.items.window.queued`
applies. The code of each hold is `ops.HOLD_CODES`, the last held merge `forge.held_merges`'.
`window_change` tells the gate's change check that the window opened or its spacing passed (S-056-11)"""

import datetime as dt
import re
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from shipmill.domain import ShipmillError
from shipmill.domain.items.label import QUEUED, LabelName, Labels
from shipmill.domain.items.window import WindowNow
from shipmill.policy.schedule import weekdays
from shipmill.policy.table import Table

SECTION = "[land.window]"
DEFAULT_QUEUED_LABEL = QUEUED
_ENTRY = re.compile(r"(?:(?P<days>\S+)\s+)?(?P<start>\d\d:\d\d)-(?P<end>\d\d:\d\d)")
_DAY = 24 * 60  # minutes
# how far ahead `opens` and `closes` look: a week holds every entry's days, and one more day
# covers an entry that ends at 24:00
_HORIZON_DAYS = 9


def _minutes(text: str) -> int:
    hour, minute = int(text[:2]), int(text[3:])
    return hour * 60 + minute if minute < 60 else -1


@dataclass(frozen=True, slots=True)
class Span:
    """One `open` or `closed` entry: its days, read in the window's zone, and a start and an
    end on the same day, the start inside and the end not"""

    text: str
    days: frozenset[int]  # 0 = Monday
    start: int  # minutes after midnight
    end: int  # minutes after midnight, up to 24:00

    @classmethod
    def parse(cls, text: str, where: str) -> Span:
        """where names the key, as '<file> [land.window] open'"""
        fix = f"{where}: an entry is '[<days> ]HH:MM-HH:MM', such as 'Mon-Fri 10:00-18:00' or '08:00-08:30'"
        m = _ENTRY.fullmatch(text.strip())
        if m is None:
            raise ShipmillError(f"{fix}; got {text!r}")
        start, end = _minutes(m["start"]), _minutes(m["end"])
        if not 0 <= start < _DAY or not 0 <= end <= _DAY:
            raise ShipmillError(f"{fix}; {text!r} holds a time that isn't a time of day (00:00 to 24:00)")
        if end <= start:
            raise ShipmillError(
                f"{fix}, its end after its start; {text!r} doesn't end after it starts: write a window across"
                " midnight as two entries, such as 'Fri 22:00-24:00' and 'Sat 00:00-02:00'"
            )
        try:
            days = frozenset(range(7)) if m["days"] is None else weekdays(m["days"], text)
        except ShipmillError as exc:
            raise ShipmillError(f"{where}: {exc}") from None
        return cls(text, days, start, end)

    def holds(self, local: dt.datetime) -> bool:
        """Whether the wall-clock moment, in the window's zone, falls inside the entry"""
        minute = local.hour * 60 + local.minute
        return local.weekday() in self.days and self.start <= minute < self.end


@dataclass(frozen=True, slots=True)
class LandWindow:
    zone_name: str
    zone: ZoneInfo
    open: tuple[Span, ...] | None  # None: open at any moment outside closed
    closed: tuple[Span, ...]
    labels: tuple[str, ...]
    queued_label: str
    spacing_minutes: int
    bypass_labels: tuple[str, ...]

    @classmethod
    def parse(cls, t: Table) -> LandWindow:
        t.allow("timezone", "open", "closed", "labels", "queued_label", "spacing_minutes", "bypass_labels")
        name = t.string("timezone")
        try:
            zone = ZoneInfo(name)
        except ZoneInfoNotFoundError, ValueError:
            raise ShipmillError(
                f"{t.where}: timezone {name!r} is not a known time zone; use an IANA name, such as 'Europe/Berlin'"
            ) from None
        opened = None
        if "open" in t.raw:
            opened = tuple(Span.parse(e, f"{t.where} open") for e in t.strings("open"))
            if not opened:
                raise ShipmillError(
                    f"{t.where}: open lists no entry; leave it out to be open at any moment outside closed"
                )
        closed = tuple(Span.parse(e, f"{t.where} closed") for e in t.strings("closed", default=()))
        labels = t.strings("labels")
        if not labels:
            raise ShipmillError(f"{t.where}: labels lists no label; name the held classes, such as ['rollout:high']")
        queued = t.string("queued_label", default=DEFAULT_QUEUED_LABEL)
        if not queued.strip():
            raise ShipmillError(f"{t.where}: queued_label must not be empty; leave it out for {DEFAULT_QUEUED_LABEL!r}")
        spacing = t.integer("spacing_minutes", default=0, low=0, high=None)
        bypass = t.strings("bypass_labels", default=())
        if both := sorted(set(labels) & set(bypass)):
            raise ShipmillError(
                f"{t.where}: {both} in both labels and bypass_labels; a label holds a pull request or lets it"
                " through, so keep it in one"
            )
        return cls(name, zone, opened, closed, labels, queued, spacing or 0, bypass)

    def is_open(self, moment: dt.datetime) -> bool:
        """Open at the moment: inside an `open` entry (any moment without `open`) and inside
        no `closed` entry, read on the wall clock of the window's zone"""
        local = moment.astimezone(self.zone)
        opened = self.open is None or any(s.holds(local) for s in self.open)
        return opened and not any(s.holds(local) for s in self.closed)

    def state(self, now: dt.datetime) -> WindowState:
        """Open or closed at now, with the next moment that changes it: `opens` when closed,
        `closes` when open; None when nothing changes it within a week"""
        current = self.is_open(now)
        change = next((c for c in self._changes(now) if self.is_open(c) is not current), None)
        return WindowState(current, None if current else change, change if current else None)

    def _changes(self, now: dt.datetime) -> list[dt.datetime]:
        """The moments after now, in order, where the window may open or close: each entry's
        start and end on each day, in either reading of a wall-clock time a fall-back
        repeats, and each change of the zone's offset, where the wall clock jumps"""
        today = now.astimezone(self.zone).date()
        spans = (*(self.open or ()), *self.closed)
        found: set[dt.datetime] = set()
        for back in range(-1, _HORIZON_DAYS):
            day = today + dt.timedelta(days=back)
            for span in spans:
                for minute in (span.start, span.end):
                    on = day + dt.timedelta(days=minute // _DAY)
                    wall = dt.datetime.combine(on, dt.time((minute % _DAY) // 60, minute % 60), tzinfo=self.zone)
                    found.update(wall.replace(fold=f).astimezone(dt.UTC) for f in (0, 1))
            found.update(self._offset_changes(day))
        return sorted(c for c in found if c > now)

    def _offset_changes(self, day: dt.date) -> list[dt.datetime]:
        """The moment, in UTC, the zone's offset changes during the day, found to the second"""
        low = dt.datetime.combine(day, dt.time(), tzinfo=self.zone).astimezone(dt.UTC)
        high = low + dt.timedelta(days=1)
        if low.astimezone(self.zone).utcoffset() == high.astimezone(self.zone).utcoffset():
            return []
        before = low.astimezone(self.zone).utcoffset()
        while high - low > dt.timedelta(seconds=1):
            middle = low + (high - low) / 2
            if middle.astimezone(self.zone).utcoffset() == before:
                low = middle
            else:
                high = middle
        return [high.replace(microsecond=0)]

    def held(self, labels: Iterable[str | LabelName]) -> tuple[str, ...]:
        """A pull request's held labels: those of `labels` it carries, none when it carries a
        bypass label; compared case-blind, as the config spells them (S-151-8)"""
        carried = Labels.of(labels)
        if any(label in carried for label in self.bypass_labels):
            return ()
        return tuple(label for label in self.labels if label in carried)

    def next_merge(self, last_held_merge: dt.datetime | None, now: dt.datetime) -> dt.datetime:
        """When the spacing allows the next held merge: the last one plus spacing_minutes, or
        now when that has passed, the spacing is 0, or no held merge happened"""
        if last_held_merge is None or self.spacing_minutes == 0:
            return now
        return max(now, last_held_merge + dt.timedelta(minutes=self.spacing_minutes))


@dataclass(frozen=True, slots=True)
class WindowState:
    open: bool
    opens: dt.datetime | None  # when closed: the next opening
    closes: dt.datetime | None  # when open: the next closing


def read(top: Table) -> LandWindow | None:
    """The config's [land.window], or None without it; [land] holds only the window"""
    if "land" not in top.raw:
        return None
    land = top.table("land")
    land.allow("window")
    if "window" not in land.raw:
        return None
    return LandWindow.parse(Table(land.table("window").raw, f"{top.where} {SECTION}"))


def at(window: LandWindow, last_held_merge: dt.datetime | None, now: dt.datetime) -> WindowNow:
    """S-159-8: the window as a reader sees it at its own clock, from the config and the
    `last_held_merge` a stored verdict holds, each time in the window's zone as `shipmill window
    --json` prints it"""
    state = window.state(now)
    zone = window.zone
    opens = None if state.opens is None else state.opens.astimezone(zone)
    return WindowNow(window.zone_name, state.open, opens, window.next_merge(last_held_merge, now).astimezone(zone))


def window_change(
    window: LandWindow,
    queued: bool,
    since: dt.datetime | None,
    now: dt.datetime,
    last_held_merge: Callable[[], dt.datetime | None],
) -> bool:
    """S-056-11: with a pull request queued, a change when the window is open now and it opened
    after since, or its spacing let the next held merge through after since (last_held_merge plus
    spacing_minutes, read only then: the one GitHub read of `shipmill window`'s). since is the
    last walk's start: the window runs on the gate's clock, so no tick after that walk reads the
    same opening again, and an open window is no change by itself"""
    if not queued or since is None or since >= now or not window.is_open(now):
        return False
    before = window.state(since)
    if not before.open or (before.closes is not None and before.closes <= now):
        return True  # closed at since, or closed and opened again since
    if window.spacing_minutes == 0:
        return False
    last = last_held_merge()
    if last is None:
        return False
    return since < last + dt.timedelta(minutes=window.spacing_minutes) <= now
