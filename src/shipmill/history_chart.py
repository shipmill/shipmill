"""Spec 115: `shipmill history --chart FILE`, a gate's load as one SVG from the journals spec 113
keeps. Every mark is coloured by its state (reading, session, error, paused), never by the item a
session works on; the call picks the view: A, three lanes for one gate up to 2 days; B, one row
per gate with --fleet; C, a heatmap of days by hours over 2 days. Times are in the zone the
caller passes, or with None the host's local one at each instant, so a window across a change of
the clock shows each time at its own offset; the axis names the zone. No script, no external reference: a
`<title>` on every mark is its tooltip, and CSS in the file sets the light and dark fills. A span
no journal covers, before the first tick or in a gap over an hour between ticks, reads no data,
never idle, and counts in no share (S-115-12, S-115-13)."""

import dataclasses
import datetime as dt
import enum
import math
import re
from collections import Counter
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass
from xml.sax.saxutils import escape, quoteattr

from shipmill.history import Launched, PauseSpan, SessionEnd, TickLine

CHART_SPAN = dt.timedelta(days=2)  # up to this, lanes (A) or rows (B); over it, the heatmap (C)
ERRORS = ("ERROR", "SESSION_DEAD")  # a tick that reads error (S-115-4)
RUNNING = "RUNNING"  # a tick that only found a session running: a thin mark (S-115-2)
PAUSED = "PAUSED"
HEAT_STEPS = 5  # the heatmap's fills, one hue light to dark (S-115-8)
LEFT = 110  # the row labels' column at its narrowest; svg widens it to the longest gate's name
RIGHT = 390  # view B's shares column, its shares in words (S-115-14)
PLOT = 640  # the time axis's width
LANE = 22
GAP = 6
CELL = 18
LABEL_MIN = 80  # a session bar this wide or wider carries its item as a label
CHAR = 6.5  # the width of a label's character at 11px, to fit a label to its bar
NOT_XML = re.compile("[^\t\n\r\x20-\ud7ff\ue000-\ufffd\U00010000-\U0010ffff]")  # no XML 1.0 character


class State(enum.Enum):
    """The five states of S-115-4, in the order the legend names them; precedence picks the one
    an instant in two counts as (S-115-6)"""

    READING = "reading"
    SESSION = "session"
    ERROR = "error"
    PAUSED = "paused"
    IDLE = "idle"


PRECEDENCE = (State.ERROR, State.PAUSED, State.SESSION, State.READING)
LEGEND = {
    State.READING: "tick read",
    State.SESSION: "session",
    State.ERROR: "error",
    State.PAUSED: "paused",
    State.IDLE: "idle",
}
BUSY = (State.READING, State.SESSION, State.ERROR)  # what the heatmap's share counts (S-115-8)
STOPPED = "stopped"  # view B's class for a gate whose job isn't loaded (S-115-7)
NO_DATA = "nodata"  # the class of a span no journal covers (S-115-12)
NO_DATA_GAP = dt.timedelta(hours=1)  # a gap between ticks over this reads no data (S-115-12)
QUICK = dt.timedelta(seconds=60)  # a no-op tick shorter than this is drawn faint in view B (S-115-14)
FAINT = "faint"


class Uncovered(enum.Enum):
    """A stretch no state covers that isn't idle: the gate stopped (S-115-7), or no journal
    covers it (S-115-12); neither counts in a share but stopped's own"""

    STOPPED = STOPPED
    NO_DATA = NO_DATA


UNCOVERED_NAMES = {Uncovered.STOPPED: "stopped", Uncovered.NO_DATA: "no data"}


class Lane(enum.Enum):
    READ = "tick read"
    SESSION = "session"
    PAUSE = "pause"


@dataclass(frozen=True, slots=True)
class Mark:
    """One bar: its lane, its span, its state, its tooltip, and its label when it carries one"""

    lane: Lane
    start: dt.datetime
    end: dt.datetime
    state: State
    title: str
    label: str | None = None
    thin: bool = False  # a RUNNING tick's read, a third of the lane's height
    quick: bool = False  # a tick under QUICK that launched nothing and read no error (S-115-14)


@dataclass(frozen=True, slots=True)
class Gate:
    """One gate's journals as the chart reads them: its name, its ticks and sessions' ends,
    whether its launchd job is loaded (False reads stopped from its last tick's end, S-115-7), and
    the journalled host pauses that hold it (S-115-10)"""

    name: str
    ticks: Sequence[TickLine]
    ends: Mapping[str, SessionEnd]
    loaded: bool = True
    pauses: Sequence[PauseSpan] = ()


@dataclass(frozen=True, slots=True)
class Window:
    """The chart's span, since to now, the zone its times are shown in (None: the host's local
    zone, read at each instant as `astimezone()` reads it, so daylight saving holds), and where
    its plot starts"""

    since: dt.datetime
    now: dt.datetime
    zone: dt.tzinfo | None
    left: float = LEFT  # where the plot starts, right of the row labels

    def __post_init__(self) -> None:
        if self.since.tzinfo is None or self.now.tzinfo is None:
            raise ValueError("a window's ends must carry their offset")
        if self.since >= self.now:
            raise ValueError("a window must start before it ends")

    @property
    def span(self) -> dt.timedelta:
        return self.now - self.since

    def local(self, when: dt.datetime, form: str = "%H:%M") -> str:
        return when.astimezone(self.zone).strftime(form)

    def range(self, start: dt.datetime, end: dt.datetime) -> str:
        """`12-02 02:15-02:35`; one time when both fall in the same minute (S-115-14)"""
        first = self.local(start, "%m-%d %H:%M")
        return first if self.local(end, "%m-%d %H:%M") == first else f"{first}-{self.local(end)}"

    def moment(self, when: dt.datetime) -> str:
        """`2026-12-01 18:39`, or `now` at the window's end (S-115-13)"""
        return "now" if when == self.now else self.local(when, "%Y-%m-%d %H:%M")

    def zone_name(self) -> str:
        """`times in CET, UTC+01:00` (S-115-5); a window the clock changes in names both, `times in
        EEST, UTC+03:00, then EET, UTC+02:00`"""
        names: list[str] = []
        for when in (self.since, self.now):
            named = _offset_name(when.astimezone(self.zone))
            if named not in names:
                names.append(named)
        return f"times in {', then '.join(names)}"


def _offset_name(here: dt.datetime) -> str:
    offset = here.utcoffset() or dt.timedelta()
    sign = "-" if offset < dt.timedelta() else "+"
    minutes = abs(int(offset.total_seconds())) // 60
    return f"{here.tzname()}, UTC{sign}{minutes // 60:02d}:{minutes % 60:02d}"


# -- the marks ---------------------------------------------------------------------------------


def _session_title(
    window: Window, tick: TickLine, launch: Launched, start: dt.datetime, end: dt.datetime, why: str
) -> str:
    """The tooltip of one session the tick started; the numbers its findings name go with the
    tick's own session, the item it read them for"""
    named = launch.item or "an item"
    own = launch.session == tick.session
    numbers = " ".join(f"#{n}" for n in tick.numbers) if own else ""
    return f"{window.range(start, end)} session {launch.session} on {named}{f' {numbers}' if numbers else ''}: {why}"


def _ended(end: SessionEnd) -> str:
    parts = [end.how()]  # #2484: the gate's reading of its end, a line written before it its subtype
    if end.seconds is not None:
        parts.append(f"{end.seconds // 60} min")
    parts.append("cost unknown" if end.cost_usd is None else f"${end.cost_usd:.2f}")
    return ", ".join(parts)


def marks(gate: Gate, window: Window) -> list[Mark]:
    """Every mark of a gate (S-115-2): each tick on the read lane from at to ended, a RUNNING one
    thin, ERROR and SESSION_DEAD reading error; each session on its lane from its LAUNCH tick's end
    (the launch, after the tick's read) to its own end, an
    unended one to the newest tick's end, one that left no log a mark at its launch; each PAUSED
    tick on the pause lane up to the next tick's start, and each journalled pause that holds the
    gate (S-115-10). Those outside the window are left out, the rest clipped to it"""
    found = _pause_marks(gate, window)
    ticks = sorted(gate.ticks, key=lambda t: t.at)
    if not ticks:
        return [_clip(m, window) for m in found if m.end >= window.since and m.start <= window.now]
    newest = max(t.ended for t in ticks)
    for i, tick in enumerate(ticks):
        state = State.ERROR if tick.action in ERRORS else State.READING
        tier = tick.record.get("tier")
        said = f"{tick.action}{f' tier {tier}' if isinstance(tier, int) else ''}: {tick.reason}"
        quick = state is State.READING and tick.session is None and tick.ended - tick.at < QUICK
        found.append(
            Mark(
                Lane.READ,
                tick.at,
                tick.ended,
                state,
                f"{window.range(tick.at, tick.ended)} {said}",
                None,
                tick.action == RUNNING,
                quick,
            )
        )
        if tick.action == PAUSED:
            until = ticks[i + 1].at if i + 1 < len(ticks) else tick.ended
            found.append(
                Mark(Lane.PAUSE, tick.at, until, State.PAUSED, f"{window.range(tick.at, until)} paused: {tick.reason}")
            )
        for launch in tick.started():  # each session the tick started, its launches key's too (#2361)
            start = tick.ended  # the session starts as its LAUNCH tick ends, after the tick's read
            end = gate.ends.get(launch.session)
            if end is None:
                until, why = max(newest, start), "still running or its end not read yet"
            elif end.ended is None:
                until, why = start, "its end is unknown: it left no log"
            else:
                until, why = max(end.ended, start), _ended(end)
            title = _session_title(window, tick, launch, start, until, why)
            found.append(Mark(Lane.SESSION, start, until, State.SESSION, title, launch.item))
    return [_clip(m, window) for m in found if m.end >= window.since and m.start <= window.now]


def _pause_marks(gate: Gate, window: Window) -> list[Mark]:
    """S-115-10: each journalled host pause that holds the gate, on the pause lane from its start
    to its lift, an unlifted one to now; where it overlaps a PAUSED tick, segments counts the
    instant once"""
    found = []
    for span in gate.pauses:
        end = window.now if span.end is None else span.end
        said = span.start.reason if span.lift is None else f"{span.start.reason}; lifted: {span.lift.reason}"
        held = "" if span.lift is not None else ", still holding"
        title = f"{window.range(span.start.at, end)} paused: {span.start.what()}{held}: {said}"
        found.append(Mark(Lane.PAUSE, span.start.at, max(end, span.start.at), State.PAUSED, title))
    return found


def _clip(mark: Mark, window: Window) -> Mark:
    start, end = max(mark.start, window.since), min(mark.end, window.now)
    return dataclasses.replace(mark, start=start, end=end)


def _stopped_from(gate: Gate, window: Window) -> dt.datetime | None:
    """When a gate whose job isn't loaded stopped: its last tick's end, or the window's start
    when it has none in it (S-115-7); None for a loaded gate"""
    if gate.loaded or not gate.ticks:  # with no tick, no journal: no data, not stopped (S-115-12)
        return None
    last = max(t.ended for t in gate.ticks)
    return min(max(last, window.since), window.now)


Span = tuple[dt.datetime, dt.datetime]


def missing(gate: Gate, window: Window) -> list[Span]:
    """S-115-12: the spans of the window no journal covers: before the gate's first journalled
    tick (the whole window without one), and each gap over NO_DATA_GAP between one tick's end
    and the next tick's start; clipped to the window"""
    ticks = sorted(gate.ticks, key=lambda t: t.at)
    if not ticks:
        return [(window.since, window.now)]
    found: list[Span] = [(window.since, ticks[0].at)]
    reached = ticks[0].ended
    for tick in ticks[1:]:
        if tick.at - reached > NO_DATA_GAP:
            found.append((reached, tick.at))
        reached = max(reached, tick.ended)
    clipped = [(max(s, window.since), min(e, window.now)) for s, e in found]
    return [(s, e) for s, e in clipped if s < e]


@dataclass(frozen=True, slots=True)
class Segment:
    """A stretch of time in one state, an instant in two counted once by PRECEDENCE"""

    start: dt.datetime
    end: dt.datetime
    state: State | Uncovered


def segments(
    found: Sequence[Mark], window: Window, stopped: dt.datetime | None = None, absent: Sequence[Span] = ()
) -> list[Segment]:
    """The window cut where any mark starts or ends, each piece in its highest state, adjacent
    pieces of one state joined; from stopped on, an idle piece reads stopped, and within a span
    of absent, no data (S-115-12)"""
    cuts = {window.since, window.now} | {m.start for m in found} | {m.end for m in found}
    if stopped is not None:
        cuts.add(stopped)
    cuts |= {s for s, _ in absent} | {e for _, e in absent}
    points = sorted(c for c in cuts if window.since <= c <= window.now)
    changes: dict[dt.datetime, Counter[State]] = {}
    for m in found:
        if m.end > m.start:
            changes.setdefault(m.start, Counter())[m.state] += 1
            changes.setdefault(m.end, Counter())[m.state] -= 1
    active: Counter[State] = Counter()
    pieces: list[Segment] = []
    for start, end in zip(points, points[1:], strict=False):
        active.update(changes.get(start, Counter()))
        state = next((s for s in PRECEDENCE if active[s] > 0), State.IDLE)
        top: State | Uncovered = state
        if state is State.IDLE and stopped is not None and start >= stopped:
            top = Uncovered.STOPPED
        elif state is State.IDLE and any(s <= start and end <= e for s, e in absent):
            top = Uncovered.NO_DATA
        if pieces and pieces[-1].state == top and pieces[-1].end == start:
            pieces[-1] = Segment(pieces[-1].start, end, top)
        else:
            pieces.append(Segment(start, end, top))
    return pieces


# -- the totals --------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Totals:
    """A gate's shares of the journalled part of the window, whole percents summing to 100
    (S-115-6, S-115-13), its sessions in the window and their known cost, when it stopped, if it
    did, and the journalled span, from its first covered instant to its last (a gap inside it
    counts in no share but doesn't shorten it), None when no journal covers any of the window;
    partial when that span is shorter than the window"""

    shares: Mapping[str, int]
    sessions: int
    cost_usd: float
    stopped: dt.datetime | None
    covered: Span | None = None
    partial: bool = False

    def shares_said(self) -> str:
        """`reading 3%, session 25%, paused 0%, errors 0%`, view B's row end (S-115-14), with a
        stopped gate's stopped share"""
        said = ", ".join(f"{SHARE_NAMES[k]} {self.shares[k]}%" for k in ("reading", "session", "paused", "error"))
        return said + (f", stopped {self.shares[STOPPED]}%" if self.stopped is not None else "")

    def line(self, name: str, window: Window) -> str:
        if self.covered is None:
            return f"{name}: no journal in this window"
        parts = [f"{SHARE_NAMES[k]} {self.shares[k]}%" for k in SHARE_NAMES]
        if self.stopped is not None:
            parts.append(f"stopped {self.shares[STOPPED]}%")
        text = f"{name}: {', '.join(parts)}; {self.sessions} session{'' if self.sessions == 1 else 's'}, "
        text += f"${self.cost_usd:.2f}"
        if self.stopped is not None:
            text += f"; stopped since {window.local(self.stopped)}"
        if self.partial:
            text += f"; shares over {window.moment(self.covered[0])} to {window.moment(self.covered[1])}"
        return text


SHARE_NAMES = {"reading": "reading", "session": "session", "paused": "paused", "error": "errors", "idle": "idle"}


def percents(seconds: Mapping[str, float]) -> dict[str, int]:
    """Whole percents summing to 100, by the largest remainder; all zero for an empty total"""
    total = sum(seconds.values())
    if total <= 0:
        return dict.fromkeys(seconds, 0)
    exact = {k: v * 100 / total for k, v in seconds.items()}
    found = {k: math.floor(v) for k, v in exact.items()}
    short = 100 - sum(found.values())
    for k in sorted(exact, key=lambda k: exact[k] - found[k], reverse=True)[:short]:
        found[k] += 1
    return found


def pieces_of(gate: Gate, window: Window) -> list[Segment]:
    """The gate's segments with its stopped time and its spans of no data"""
    return segments(marks(gate, window), window, _stopped_from(gate, window), missing(gate, window))


def totals(gate: Gate, window: Window) -> Totals:
    """S-115-6, S-115-13: the shares of the window's journalled part, no data in none of them"""
    stopped = _stopped_from(gate, window)
    keys = [s.value for s in State] + ([STOPPED] if stopped is not None else [])
    seconds = dict.fromkeys(keys, 0.0)
    pieces = pieces_of(gate, window)
    covered = [p for p in pieces if p.state is not Uncovered.NO_DATA]
    for piece in covered:
        seconds[piece.state.value] += (piece.end - piece.start).total_seconds()
    launched = {o.session for t in gate.ticks if window.since <= t.at <= window.now for o in t.started()}
    cost = sum(e.cost_usd for s in launched if (e := gate.ends.get(s)) is not None and e.cost_usd is not None)
    span = (covered[0].start, covered[-1].end) if covered else None
    partial = span is not None and span != (window.since, window.now)
    return Totals(percents(seconds), len(launched), cost, stopped, span, partial)


# -- the axis ----------------------------------------------------------------------------------


def step(span: dt.timedelta) -> dt.timedelta:
    """S-115-5: a label every hour up to 12 hours, every 3 up to a day, every 6 beyond"""
    if span <= dt.timedelta(hours=12):
        return dt.timedelta(hours=1)
    if span <= dt.timedelta(days=1):
        return dt.timedelta(hours=3)
    return dt.timedelta(hours=6)


def labels(window: Window) -> list[dt.datetime]:
    """The local whole hours in the window that are a multiple of the step. Where the clock
    changes, an hour it repeats is labelled once, and an hour it skips is labelled at the first
    hour after the jump, so the axis has neither two labels at one place nor a gap of a step.
    It steps by a quarter hour, so a clock moved by 30 or 45 minutes still lands on whole hours"""
    hours = int(step(window.span).total_seconds() // 3600)
    first = window.since.astimezone(window.zone).replace(minute=0, second=0, microsecond=0)
    found: list[dt.datetime] = []
    previous: dt.datetime | None = None
    for when in _quarters(first, window.now, window.zone):
        if when.minute:
            continue
        gap = 1 if previous is None else (when.hour - previous.hour) % 24
        jumped = previous is not None and any((previous.hour + k) % 24 % hours == 0 for k in range(1, gap))
        repeated = bool(found) and (found[-1].date(), found[-1].hour) == (when.date(), when.hour)
        if when >= window.since and (when.hour % hours == 0 or jumped) and not repeated:
            found.append(when)
        previous = when
    return found


def _quarters(first: dt.datetime, last: dt.datetime, zone: dt.tzinfo | None) -> Iterator[dt.datetime]:
    """Each quarter hour from first to last, as instants, in the zone's time at each"""
    when = first.astimezone(dt.UTC)
    while when <= last:
        yield when.astimezone(zone)
        when += dt.timedelta(minutes=15)


# -- the SVG -----------------------------------------------------------------------------------


STYLE = """
.bg{fill:#ffffff}
text{fill:#202124;font:12px system-ui,-apple-system,sans-serif}
.small{font-size:11px}.dim{fill:#5f6368}
.grid{stroke:#e0e0e0;stroke-width:1}
.reading{fill:#9aa0a6}.session{fill:#12a594}.error{fill:#d93025}.paused{fill:#e8a317}
.idle{fill:none;stroke:#bdc1c6;stroke-width:1}
.stopped{fill:url(#stopped)}.hatch{stroke:#9aa0a6;stroke-width:2}
.lane{fill:#f8f9fa}.label{fill:#ffffff;font-size:11px}
.heat0{fill:#f1f3f4}.heat1{fill:#c7ece7}.heat2{fill:#8fd8cd}.heat3{fill:#4fbfb0}.heat4{fill:#1f9c8c}.heat5{fill:#0b6b60}
.outside{fill:none;stroke:#e0e0e0;stroke-dasharray:2 2}
.errored{fill:none;stroke:#d93025;stroke-width:2}
.nodata{fill:none;stroke:#9aa0a6;stroke-width:1;stroke-dasharray:4 3}
.faint{opacity:0.333}
@media (prefers-color-scheme: dark){
.bg{fill:#202124}
text{fill:#e8eaed}.dim{fill:#9aa0a6}
.grid{stroke:#3c4043}
.reading{fill:#80868b}.session{fill:#2ec4b0}.error{fill:#f28b82}.paused{fill:#fbbc04}
.idle{stroke:#5f6368}.hatch{stroke:#80868b}
.lane{fill:#292a2d}.label{fill:#202124}
.heat0{fill:#2d2e31}.heat1{fill:#16443e}.heat2{fill:#1c6b61}.heat3{fill:#239485}.heat4{fill:#3fc1ae}.heat5{fill:#9ce8dc}
.outside{stroke:#3c4043}
.errored{stroke:#f28b82}
.nodata{stroke:#80868b}
}
"""


def _xml(words: str) -> str:
    """A journal's text as XML character data: escaped, and a character XML 1.0 can't hold (a
    terminal escape in a tick's reason) replaced, so the file still parses"""
    return escape(NOT_XML.sub("\ufffd", words))


def _text(x: float, y: float, words: str, cls: str = "", anchor: str = "start") -> str:
    klass = f" class={quoteattr(cls)}" if cls else ""
    return f'<text x="{x:.1f}" y="{y:.1f}" text-anchor="{anchor}"{klass}>{_xml(words)}</text>'


def _rect(x: float, y: float, w: float, h: float, cls: str, title: str | None = None) -> str:
    tip = "" if title is None else f"<title>{_xml(title)}</title>"
    return f'<rect x="{x:.1f}" y="{y:.1f}" width="{max(w, 1.0):.1f}" height="{h:.1f}" class="{cls}">{tip}</rect>'


def _x(when: dt.datetime, window: Window) -> float:
    return window.left + PLOT * (when - window.since) / window.span


def _axis(window: Window, top: float, bottom: float) -> list[str]:
    out = [_text(window.left, top - 8, window.zone_name(), "small dim")]
    for when in labels(window):
        x = _x(when, window)
        form = "%a %d" if when.hour == 0 else "%H:%M"
        out.append(f'<line x1="{x:.1f}" y1="{top:.1f}" x2="{x:.1f}" y2="{bottom:.1f}" class="grid"/>')
        out.append(_text(x, bottom + 14, when.strftime(form), "small dim", "middle"))
    return out


def _legend(window: Window, y: float, heat: bool) -> tuple[list[str], float]:
    """The five states' swatches and no data's on one line (S-115-12); under view C a second line
    for its fill steps and its error outline. Returns the marks and the y below them"""
    out = []
    x = window.left
    for cls, name in [*((s.value, LEGEND[s]) for s in State), (NO_DATA, UNCOVERED_NAMES[Uncovered.NO_DATA])]:
        out.append(_rect(x, y - 10, 14, 12, cls))
        out.append(_text(x + 18, y, name, "small"))
        x += 30 + CHAR * len(name)
    if not heat:
        return out, y + 12
    y += 20
    out.append(_text(window.left, y, "busy share of the hour", "small"))
    x = window.left + 10 + CHAR * len("busy share of the hour")
    for i in range(HEAT_STEPS + 1):
        out.append(_rect(x + i * 14, y - 10, 14, 12, f"heat{i}"))
    x += 14 * (HEAT_STEPS + 1) + 20
    out.append(_rect(x, y - 10, 14, 12, "errored"))
    out.append(_text(x + 18, y, "an hour with an error tick", "small"))
    return out, y + 12


def _bar(mark: Mark, window: Window, y: float, faint: bool = False) -> list[str]:
    """A mark on its lane; with faint, view B's, a quick no-op tick at a third of the opacity
    (S-115-14)"""
    x0, x1 = _x(mark.start, window), _x(mark.end, window)
    height = LANE / 3 if mark.thin else LANE
    top = y + (LANE - height) if mark.thin else y
    cls = f"{mark.state.value} {FAINT}" if faint and mark.quick else mark.state.value
    out = [_rect(x0, top, x1 - x0, height, cls, mark.title)]
    if mark.label is not None and x1 - x0 >= LABEL_MIN:
        room = int((x1 - x0 - 8) // CHAR)
        words = mark.label if len(mark.label) <= room else mark.label[: max(room - 1, 1)] + "…"
        out.append(_text(x0 + 4, y + LANE - 7, words, "label"))
    return out


def _view_a(gate: Gate, window: Window, top: float) -> tuple[list[str], float]:
    """The three lanes; a span of no data is a dashed outline over each lane (S-115-12)"""
    found = marks(gate, window)
    absent = [p for p in pieces_of(gate, window) if p.state is Uncovered.NO_DATA]
    out: list[str] = []
    for i, lane in enumerate(Lane):
        y = top + i * (LANE + GAP)
        out.append(_text(window.left - 8, y + LANE - 7, lane.value, "", "end"))
        out.append(_rect(window.left, y, PLOT, LANE, "lane"))
        for piece in absent:
            x0, x1 = _x(piece.start, window), _x(piece.end, window)
            out.append(_rect(x0, y, x1 - x0, LANE, NO_DATA, _state_title(piece, window)))
        # longest first, so a shorter mark is never hidden whole under a longer one drawn after it,
        # as the sessions one tick started, which share their start (#2361)
        for mark in sorted((m for m in found if m.lane is lane), key=lambda m: m.start - m.end):
            out.extend(_bar(mark, window, y))
    return out, top + len(Lane) * (LANE + GAP)


def _state_title(piece: Segment, window: Window) -> str:
    what = UNCOVERED_NAMES[piece.state] if isinstance(piece.state, Uncovered) else LEGEND[piece.state]
    return f"{window.range(piece.start, piece.end)} {what}"


def _faint(piece: Segment, found: Sequence[Mark]) -> bool:
    """Whether a reading piece of view B holds only quick no-op ticks' reads (S-115-14)"""
    if piece.state is not State.READING:
        return False
    reads = [m for m in found if m.lane is Lane.READ and m.start < piece.end and m.end > piece.start]
    return bool(reads) and all(m.quick for m in reads)


def _view_b(gates: Sequence[Gate], window: Window, top: float) -> tuple[list[str], float]:
    out: list[str] = []
    y = top
    for gate in gates:
        found = marks(gate, window)
        out.append(_text(window.left - 8, y + LANE - 7, gate.name, "", "end"))
        out.append(_rect(window.left, y, PLOT, LANE, "lane"))
        for piece in pieces_of(gate, window):
            if piece.state is State.IDLE:
                continue
            cls = piece.state.value + (f" {FAINT}" if _faint(piece, found) else "")
            x0, x1 = _x(piece.start, window), _x(piece.end, window)
            out.append(_rect(x0, y, x1 - x0, LANE, cls, _state_title(piece, window)))
        # the thin RUNNING reads and the zero-width sessions keep their own tooltips on top
        for mark in found:
            if mark.start == mark.end:
                out.extend(_bar(mark, window, y, faint=True))
        found_totals = totals(gate, window)
        said = "no journal" if found_totals.covered is None else found_totals.shares_said()
        out.append(_text(window.left + PLOT + 10, y + LANE - 7, said, "small"))
        y += LANE + GAP
    return out, y


def _days(window: Window) -> list[dt.date]:
    first = window.since.astimezone(window.zone).date()
    last = window.now.astimezone(window.zone).date()
    return [first + dt.timedelta(days=d) for d in range((last - first).days + 1)]


def _midnight(day: dt.date, zone: dt.tzinfo | None) -> dt.datetime:
    """A day's local midnight in UTC; with no zone, the host's, which `astimezone` reads off a
    naive time"""
    return dt.datetime.combine(day, dt.time(), tzinfo=zone).astimezone(dt.UTC)


def heat(busy: float) -> int:
    """S-115-8: an hour's fill step, 0 for no busy time, else 1 to HEAT_STEPS by its share"""
    if busy <= 0:
        return 0
    return min(HEAT_STEPS, max(1, math.ceil(busy * HEAT_STEPS)))


@dataclass(frozen=True, slots=True)
class Cell:
    """One hour of view C: its start and end, the share of it busy, and whether an error tick
    started in it; outside is True for an hour the window doesn't reach, no_data for an hour no
    journal covers (S-115-12)"""

    start: dt.datetime
    end: dt.datetime
    busy: float
    errors: int
    outside: bool
    no_data: bool = False


def _overlap(pieces: Sequence[Segment], lo: dt.datetime, hi: dt.datetime) -> float:
    return sum(max(0.0, (min(p.end, hi) - max(p.start, lo)).total_seconds()) for p in pieces)


def cells(gate: Gate, window: Window) -> list[list[Cell]]:
    """View C's rows, one per local day of the window, each 24 hours (fewer or more on a day the
    clock moves); an hour's busy share is of its part inside the window that a journal covers,
    and an hour no journal covers reads no data (S-115-12, S-115-13)"""
    every = segments(marks(gate, window), window, None, missing(gate, window))
    pieces = [p for p in every if p.state in BUSY]
    absent = [p for p in every if p.state is Uncovered.NO_DATA]
    rows = []
    for day in _days(window):
        row = []
        start = _midnight(day, window.zone)
        stop = _midnight(day + dt.timedelta(days=1), window.zone)
        while start < stop:
            end = start + dt.timedelta(hours=1)
            lo, hi = max(start, window.since), min(end, window.now)
            if lo >= hi:
                row.append(Cell(start, end, 0.0, 0, True))
            else:
                covered = (hi - lo).total_seconds() - _overlap(absent, lo, hi)
                errors = sum(1 for t in gate.ticks if t.action in ERRORS and lo <= t.at < hi)
                if covered <= 0:
                    row.append(Cell(start, end, 0.0, errors, False, True))
                else:
                    row.append(Cell(start, end, _overlap(pieces, lo, hi) / covered, errors, False))
            start = end
        rows.append(row)
    return rows


def _view_c(gates: Sequence[Gate], window: Window, top: float) -> tuple[list[str], float]:
    out: list[str] = [_text(window.left, top - 8, window.zone_name(), "small dim")]
    y = top
    for h in range(0, 24, 3):
        out.append(_text(window.left + h * CELL + CELL / 2, y + 10, f"{h:02d}", "small dim", "middle"))
    y += 16
    for gate in gates:
        out.append(_text(window.left - 8, y + 12, gate.name, "", "end"))
        y += 18
        for row in cells(gate, window):
            day = row[0].start.astimezone(window.zone)
            out.append(_text(window.left - 8, y + CELL - 5, day.strftime("%a %m-%d"), "small dim", "end"))
            for i, cell in enumerate(row):
                x = window.left + i * CELL
                if cell.outside:
                    out.append(_rect(x + 1, y + 1, CELL - 2, CELL - 2, "outside"))
                    continue
                if cell.no_data:
                    tip = f"{window.range(cell.start, cell.end)} no data"
                    out.append(_rect(x + 1, y + 1, CELL - 2, CELL - 2, NO_DATA, tip))
                    continue
                errs = f", {cell.errors} error tick{'' if cell.errors == 1 else 's'}" if cell.errors else ""
                tip = f"{window.range(cell.start, cell.end)} busy {round(cell.busy * 100)}%{errs}"
                out.append(_rect(x + 1, y + 1, CELL - 2, CELL - 2, f"heat{heat(cell.busy)}", tip))
                if cell.errors:
                    out.append(_rect(x + 1, y + 1, CELL - 2, CELL - 2, "errored", tip))
            y += CELL
        y += GAP
    return out, y


def svg(gates: Sequence[Gate], window: Window, fleet: bool) -> str:
    """The chart (S-115-1): view C over CHART_SPAN, else B with fleet, else A for the one gate,
    then one totals line per gate and the legend"""
    if not gates:
        raise ValueError("a chart needs a gate")
    if not fleet and len(gates) != 1:
        raise ValueError("view A charts one gate")
    longest = max(len(g.name) for g in gates)
    window = dataclasses.replace(window, left=max(LEFT, 16 + CHAR * max(longest, len("Wed 12-02"))))
    width = window.left + PLOT + RIGHT
    heatmap = window.span > CHART_SPAN
    body: list[str] = []
    top = 40.0
    if heatmap:
        drawn, bottom = _view_c(gates, window, top)
        body.extend(drawn)
    else:
        drawn, bottom = _view_b(gates, window, top) if fleet else _view_a(gates[0], window, top)
        body.extend(_axis(window, top, bottom - GAP))
        body.extend(drawn)
        bottom += 16
    y = bottom + 14
    for gate in gates:
        body.append(_text(window.left, y, totals(gate, window).line(gate.name, window)))
        y += 18
    legend, below = _legend(window, y + 8, heatmap)
    body.extend(legend)
    height = below + 12
    title = f"shipmill history {window.range(window.since, window.now)}"
    head = (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width:.0f}" height="{height:.0f}" '
        f'viewBox="0 0 {width:.0f} {height:.0f}" role="img">'
        f"<title>{_xml(title)}</title><style>{STYLE}</style>"
        '<defs><pattern id="stopped" width="6" height="6" patternUnits="userSpaceOnUse" '
        'patternTransform="rotate(45)"><line x1="0" y1="0" x2="0" y2="6" class="hatch"/></pattern></defs>'
        f'<rect x="0" y="0" width="{width:.0f}" height="{height:.0f}" class="bg"/>'
    )
    return head + "".join(body) + "</svg>\n"
