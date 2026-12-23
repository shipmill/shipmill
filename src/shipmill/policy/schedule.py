"""Release windows such as "Mon-Fri 07:00 Europe/Kyiv": a lane's schedule is due once a
window has opened and the lane has not released since. Lifted from `schedule.py` (spec 166
section 1), which imports each name back"""

import datetime as dt
import re
from dataclasses import dataclass
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from shipmill.domain import ShipmillError

_DAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
_WINDOW = re.compile(r"(?P<days>\S+)\s+(?P<hour>\d\d):(?P<minute>\d\d)\s+(?P<zone>\S+)")


@dataclass(frozen=True, slots=True)
class Window:
    text: str
    weekdays: frozenset[int]  # 0 = Monday
    time: dt.time
    zone: ZoneInfo

    @classmethod
    def parse(cls, text: str) -> Window:
        m = _WINDOW.fullmatch(text.strip())
        if m is None:
            raise ShipmillError(f"a window is '<days> HH:MM <zone>', such as 'Mon-Fri 07:00 UTC', got {text!r}")
        hour, minute = int(m["hour"]), int(m["minute"])
        if hour > 23 or minute > 59:
            raise ShipmillError(f"window {text!r}: {hour:02}:{minute:02} is not a time of day")
        try:
            zone = ZoneInfo(m["zone"])
        except ZoneInfoNotFoundError, ValueError, OSError:  # no such zone, a path, or a name too long
            raise ShipmillError(f"window {text!r}: unknown time zone {m['zone']!r}") from None
        return cls(text, weekdays(m["days"], text), dt.time(hour, minute), zone)

    def latest_start(self, now: dt.datetime) -> dt.datetime | None:
        """The newest window start at or before now, within the last week"""
        local = now.astimezone(self.zone)
        for back in range(8):
            start = self.start_on(local.date() - dt.timedelta(days=back))
            if start is not None and start <= local:
                return start
        return None

    def start_on(self, day: dt.date) -> dt.datetime | None:
        """The window's start, in UTC, on a day of its own zone; None on a day it doesn't open"""
        if day.weekday() not in self.weekdays:
            return None
        return dt.datetime.combine(day, self.time, tzinfo=self.zone).astimezone(dt.UTC)


def weekdays(spec: str, text: str) -> frozenset[int]:
    if spec.lower() == "daily":
        return frozenset(range(7))
    days: set[int] = set()
    for part in spec.lower().split(","):
        ends = part.split("-")
        if len(ends) > 2 or not all(e in _DAYS for e in ends):
            raise ShipmillError(f"window {text!r}: days are 'daily', 'Mon', 'Mon-Fri', or 'Mon,Wed', got {spec!r}")
        first, last = _DAYS.index(ends[0]), _DAYS.index(ends[-1])
        if last < first:
            raise ShipmillError(f"window {text!r}: day range {part!r} runs backwards")
        days.update(range(first, last + 1))
    return frozenset(days)


@dataclass(frozen=True, slots=True)
class Freeze:
    """An inclusive range of UTC dates, 'YYYY-MM-DD..YYYY-MM-DD', when a lane holds"""

    first: dt.date
    last: dt.date

    @classmethod
    def parse(cls, text: str) -> Freeze:
        ends = text.split("..")
        if len(ends) != 2:
            raise ShipmillError(f"a freeze is 'YYYY-MM-DD..YYYY-MM-DD', got {text!r}")
        try:
            first, last = (dt.date.fromisoformat(e.strip()) for e in ends)
        except ValueError:
            raise ShipmillError(f"freeze {text!r}: not YYYY-MM-DD dates") from None
        if last < first:
            raise ShipmillError(f"freeze {text!r} ends before it starts")
        return cls(first, last)

    def holds(self, now: dt.datetime) -> bool:
        return self.first <= now.astimezone(dt.UTC).date() <= self.last
