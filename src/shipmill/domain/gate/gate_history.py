"""Specs 113, 136 and 138: what a gate did, from its two journals: each tick with the ends of the
sessions it started, the waits its LAUNCH ticks recorded, and the sessions that ran at once. Lifted
from `history.py`. Pure: `commands.history` reads the files, `views.history` prints the lines"""

import datetime as dt
from abc import abstractmethod
from collections import Counter
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass
from itertools import pairwise

from shipmill.domain.gate.gate_records import Launched, SessionEnd, TickLine, Wait, WaitFrom, utc, within
from shipmill.domain.grammar import HOME_REF

RUNNING = "RUNNING"  # a tick that only found a session running


class Keyed(Mapping[str, object]):
    """A value that prints as the keys of its record, not as its fields: a journal's line keeps the
    keys it was written with, and a wait's `from` is no name a field can have"""

    __slots__ = ()

    @abstractmethod
    def record(self) -> dict[str, object]: ...

    def __getitem__(self, key: str) -> object:
        return self.record()[key]

    def __iter__(self) -> Iterator[str]:
        return iter(self.record())

    def __len__(self) -> int:
        return len(self.record())


@dataclass(frozen=True, slots=True)
class Entry(Keyed):
    """One tick of the history, and the end of the session it launched, if it ended; ends, the
    end of each session it started, in launch order (TickLine.started), None for one not ended
    (S-138-6)"""

    tick: TickLine
    end: SessionEnd | None
    ends: tuple[SessionEnd | None, ...] = ()

    def record(self) -> dict[str, object]:
        return dict(self.tick.record) | {
            "session_end": self.end,
            "session_ends": self.ends,
        }

    def lines(self) -> list[str]:
        """`09:15-09:16 QUIET no change since ...`; a LAUNCH names its item and the numbers its
        findings name (#1972), its session, and its end, with the numbers its session touched
        that it didn't hand (S-138-5); one line per session it started, each later one indented
        under the first, with its own item and end (S-138-6)"""
        span = f"{utc(self.tick.at)}-{utc(self.tick.ended)}"
        why = self.tick.why
        checked = f"; checked: {', '.join(why)}" if why else ""  # #2484: as the gate's decision line ends
        if self.tick.session is None:
            return [f"{span} {self.tick.action} {self.tick.reason}{checked}"]
        lead = f"{span} {self.tick.action} "
        found = []
        for k, launch in enumerate(self.tick.started()):
            end = self.ends[k] if k < len(self.ends) else (self.end if k == 0 else None)
            said = launched_line(launch, self.tick.numbers if k == 0 else (), end)
            found.append(f"{lead}{said}{checked}" if k == 0 else f"{' ' * len(lead)}{said}")
        return found


def launched_line(launch: Launched, numbers: Sequence[int], end: SessionEnd | None) -> str:
    """`ISSUES NEW #12 #14: session abc, ended ...; also #15`: a session's item and the numbers
    handed with it, its session, its end, and the numbers it touched that weren't handed"""
    named = launch.item or "an item"
    shown = [int(m["number"]) for m in HOME_REF.finditer(named)]  # a `#N` subject, as LAND_DUE's, is named once
    item = " ".join([named, *(f"#{n}" for n in numbers if n not in shown)])
    said = "still running or not read yet" if end is None else end.line()
    handed = {*shown, *numbers}
    more = [n for n in (end.touched or ()) if n not in handed] if end is not None else []
    also = f"; also {' '.join(f'#{n}' for n in more)}" if more else ""
    return f"{item}: session {launch.session}, {said}{also}"


def watched(tick: TickLine) -> str | None:
    """The session a RUNNING tick only waits on; None for another tick, and for one of a gate with
    several live sessions, which names none of them as the one it waits on"""
    running = tick.record.get("running")
    named = running.get("session") if tick.action == RUNNING and isinstance(running, dict) else None
    return named if isinstance(named, str) else None


def silent(tick: TickLine, before: TickLine) -> bool:
    """Whether the log of the session tick waits on hasn't grown since before started"""
    running = tick.record.get("running")
    grew = running.get("log_grew") if isinstance(running, dict) else None
    return isinstance(grew, int) and dt.timedelta(minutes=grew) >= tick.at - before.at


def runs(entries: Sequence[Entry]) -> list[tuple[Entry, ...]]:
    """#2861: the entries, in their order, with the consecutive RUNNING ticks of one session as one
    run, which ends where another tick comes between them and where its log stops growing, or grows
    again; every other entry alone"""
    found: list[tuple[Entry, ...]] = []
    still = False  # whether the open run's log has stopped growing
    for entry in entries:
        last = found[-1][-1].tick if found else None
        session = watched(entry.tick)
        if last is not None and session is not None and watched(last) == session:
            was, still = still, silent(entry.tick, last)
            if was == still:
                found[-1] = (*found[-1], entry)
                continue
        else:
            still = False
        found.append((entry,))
    return found


def run_lines(run: Sequence[Entry]) -> list[str]:
    """A run's one line, its first tick's start to its last's end and what the last one said; an
    entry alone its own lines"""
    if len(run) == 1:
        return run[0].lines()
    return [f"{utc(run[0].tick.at)}-{utc(run[-1].tick.ended)} {RUNNING} {run[-1].tick.reason}"]


def history(
    ticks: Sequence[TickLine], ends: Mapping[str, SessionEnd], since: dt.datetime, until: dt.datetime | None = None
) -> list[Entry]:
    """The ticks that started at since or later, and before until when given, in time order, each
    LAUNCH with its session's end and the end of each session it started (S-138-6)"""
    found = [t for t in ticks if within(t.at, since, until)]
    found.sort(key=lambda t: t.at)
    return [entry_of(t, ends) for t in found]


def entry_of(tick: TickLine, ends: Mapping[str, SessionEnd]) -> Entry:
    """A tick with its session's end and the end of each session it started, those that ended"""
    first = None if tick.session is None else ends.get(tick.session)
    return Entry(tick, first, tuple(ends.get(o.session) for o in tick.started()))


# -- the waits and the sessions at once (spec 136) --------------------------------------------------

NO_DATA_GAP = dt.timedelta(hours=1)  # a gap between ticks over this reads no data (S-115-12)
NO_WAIT = "no wait recorded in that window"
Span = tuple[dt.datetime, dt.datetime]


def uncovered(ticks: Sequence[TickLine], since: dt.datetime, until: dt.datetime) -> list[Span]:
    """S-115-12: the spans of since to until no journal covers: before the gate's first journalled
    tick (the whole window without one), and each gap over NO_DATA_GAP between one tick's end and
    the next tick's start; clipped to the window"""
    ordered = sorted(ticks, key=lambda t: t.at)
    if not ordered:
        return [(since, until)] if since < until else []
    found: list[Span] = [(since, ordered[0].at)]
    reached = ordered[0].ended
    for tick in ordered[1:]:
        if tick.at - reached > NO_DATA_GAP:
            found.append((reached, tick.at))
        reached = max(reached, tick.ended)
    clipped = [(max(s, since), min(e, until)) for s, e in found]
    return [(s, e) for s, e in clipped if s < e]


def minutes(seconds: int) -> str:
    """A wait as `3 min 5 s`"""
    return f"{seconds // 60} min {seconds % 60} s"


def hours(seconds: int) -> str:
    """A time at a count of sessions as `3 h 10 min`"""
    return f"{seconds // 3600} h {seconds % 3600 // 60} min"


def nearest_rank(ordered: Sequence[int], percent: int) -> int:
    """S-136-8: the percent-th of the waits sorted ascending, the one at rank ceil(p × n / 100)"""
    if not ordered:
        raise ValueError("a percentile needs a wait")
    if not 0 < percent <= 100:
        raise ValueError(f"a percentile is above 0 and at most 100, got {percent}")
    return ordered[-(-percent * len(ordered) // 100) - 1]


@dataclass(frozen=True, slots=True)
class TimedWait(Keyed):
    """One wait of the window: its LAUNCH tick's start, the journal's wait, and the item its
    session was handed (None: the line named none)"""

    at: dt.datetime
    wait: Wait
    item: str | None

    def record(self) -> dict[str, object]:
        return self.wait.record() | {"at": self.at.isoformat()}

    def line(self) -> str:
        """`  12-01 09:20 #12 waited 3 min 5 s (updated), session 1a2b3c4d`, in UTC (S-138-9)"""
        subject = self.wait.subject
        what = f"#{subject}" if subject is not None else (self.item or "an item")
        when = self.at.astimezone(dt.UTC).strftime("%m-%d %H:%M")
        said = f"waited {minutes(self.wait.seconds)} ({self.wait.source}), session {self.wait.session[:8]}"
        return f"  {when} {what} {said}"


@dataclass(frozen=True, slots=True)
class AtOnce(Keyed):
    """S-136-9: the most sessions running at once, and the whole seconds the gate ran each count
    of them, from 0 up to the peak"""

    peak: int
    seconds: tuple[int, ...]

    def __post_init__(self) -> None:
        if len(self.seconds) != self.peak + 1 or any(s < 0 for s in self.seconds):
            raise ValueError("at once keeps the seconds of each count from 0 to its peak, each 0 or more")

    def record(self) -> dict[str, object]:
        return {"peak": self.peak, "seconds": {str(n): s for n, s in enumerate(self.seconds)}}

    def text(self) -> str:
        """`sessions at once: peak 2, 2 for 3 h 10 min, 1 for 40 h 5 min, 0 for 124 h 45 min`"""
        counts = ", ".join(f"{n} for {hours(self.seconds[n])}" for n in range(self.peak, -1, -1))
        return f"sessions at once: peak {self.peak}, {counts}"


def session_spans(ticks: Sequence[TickLine], ends: Mapping[str, SessionEnd]) -> list[Span]:
    """S-136-9: each session's run: from sessions.jsonl's launched to its ended, one with a null
    ended left out; a session a LAUNCH tick started that sessions.jsonl doesn't end yet from that
    tick's ended to the newest journalled tick's ended"""
    found = [(e.launched, e.ended) for e in ends.values() if e.ended is not None]
    newest = max((t.ended for t in ticks), default=None)
    seen: set[str] = set()
    for tick in ticks:
        for launch in tick.started():
            if launch.session in ends or launch.session in seen or newest is None:
                continue
            seen.add(launch.session)
            found.append((tick.ended, newest))
    return [(s, e) for s, e in found if s < e]


def at_once(spans: Sequence[Span], since: dt.datetime, until: dt.datetime, gaps: Sequence[Span]) -> AtOnce:
    """S-136-9: the sessions running at once over since to until, each span clipped to the window,
    the gaps (no data, S-115-12) counted in no count"""
    delta: Counter[dt.datetime] = Counter()
    for start, end in spans:
        s, e = max(start, since), min(end, until)
        if s < e:
            delta[s] += 1
            delta[e] -= 1
    points = sorted({since, until, *delta, *(p for gap in gaps for p in gap)})
    spent: dict[int, dt.timedelta] = {}
    running = 0
    for a, b in pairwise(points):
        running += delta[a]
        if a < since or b > until or any(gs <= a and b <= ge for gs, ge in gaps):
            continue
        spent[running] = spent.get(running, dt.timedelta()) + (b - a)
    peak = max((n for n, s in spent.items() if s > dt.timedelta()), default=0)
    whole = dt.timedelta(seconds=1)
    return AtOnce(peak, tuple(spent.get(n, dt.timedelta()) // whole for n in range(peak + 1)))


@dataclass(frozen=True, slots=True)
class WaitReport:
    """S-136-8, S-136-9: a gate's waits whose LAUNCH tick started in the window, in time order,
    and its sessions at once over that window"""

    waits: tuple[TimedWait, ...]
    at_once: AtOnce

    def summary(self) -> dict[str, object]:
        """The count, the nearest-rank p50 and p90 and the max in seconds (null with no wait), and
        the count by from, every from named"""
        ordered = sorted(w.wait.seconds for w in self.waits)
        by = Counter(w.wait.source for w in self.waits)
        return {
            "count": len(ordered),
            "p50": nearest_rank(ordered, 50) if ordered else None,
            "p90": nearest_rank(ordered, 90) if ordered else None,
            "max": ordered[-1] if ordered else None,
            "from": {source.value: by[source] for source in WaitFrom},
        }

    def lines(self, repo: str | None = None) -> list[str]:
        """The summary line, starting with repo when given, then one indented line per wait"""
        lead = "" if repo is None else f"{repo}: "
        if not self.waits:
            return [f"{lead}{NO_WAIT}; {self.at_once.text()}"]
        ordered = sorted(w.wait.seconds for w in self.waits)
        n = len(ordered)
        by = Counter(w.wait.source for w in self.waits)
        named = ", ".join(f"{source} {by[source]}" for source in WaitFrom if by[source])
        said = (
            f"{n} wait{'' if n == 1 else 's'}, p50 {minutes(nearest_rank(ordered, 50))},"
            f" p90 {minutes(nearest_rank(ordered, 90))}, max {minutes(ordered[-1])} ({named})"
        )
        return [f"{lead}{said}; {self.at_once.text()}", *(w.line() for w in self.waits)]


def waits_report(
    ticks: Sequence[TickLine], ends: Mapping[str, SessionEnd], since: dt.datetime, until: dt.datetime
) -> WaitReport:
    """S-136-8, S-136-9: the waits of the LAUNCH ticks that started at since or later and before
    until, in time order (a tick's in launch order), and the sessions at once over that window
    and the journalled span"""
    found: list[TimedWait] = []
    for tick in sorted((t for t in ticks if within(t.at, since, until)), key=lambda t: t.at):
        items = {o.session: o.item for o in tick.started()}
        found.extend(TimedWait(tick.at, w, items.get(w.session)) for w in tick.waits)
    spans = session_spans(ticks, ends)
    return WaitReport(tuple(found), at_once(spans, since, until, uncovered(ticks, since, until)))
