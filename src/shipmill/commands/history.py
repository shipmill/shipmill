"""`shipmill history` (specs 113, 115, 136, 138): what the gate did on this host, from the journals it
keeps in its checkout's state folder and the host's pause journal: its ticks with each session's
end, its waits (`--waits`), its load as an SVG (`--chart`), or each tick and session end as the
journals gain them (`--follow`). It reads no config and no GitHub, and writes nothing but the chart"""

import datetime as dt
import os
import signal
import time
from collections.abc import Callable, Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from types import FrameType

from shipmill import ops
from shipmill.commands import arguments
from shipmill.commands._history.chart import Gate, Window, svg
from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.gate_history import AtOnce, Entry, TimedWait, entry_of, history, waits_report
from shipmill.domain.gate.gate_records import SessionEnd, TickLine
from shipmill.domain.gate.host_pauses import PauseLine, held_pauses, pause_spans
from shipmill.domain.grammar import DATE, SPAN
from shipmill.host import checkout as host_checkout
from shipmill.host import launchd
from shipmill.host.origin_head import kept_folder
from shipmill.store.gate_records import SESSIONS_JOURNAL, TICKS, load_sessions, load_ticks
from shipmill.store.gates import gate_job, job_repos
from shipmill.store.host_pauses import PAUSES, host_folder, load_pauses

NAME = "history"
HELP = "what the gate did, a line per tick with each session's end, from this host's journals (specs 113, 136, 138)"

POLL = 1.0  # the seconds between two looks at the journals while following (S-138-7)
SPAN_DIGITS = 5  # the most digits of a span back from now, far past what the journals keep


# -- the results -------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class History(ops.Result):
    """The ticks of one checkout's gate that started from since on and before until, each its
    journal line's keys with `session_end` and `session_ends`, and the pauses that held it"""

    since: dt.datetime
    until: dt.datetime
    ticks: tuple[Entry, ...]
    pauses: tuple[PauseLine, ...]


@dataclass(frozen=True, slots=True)
class GateHistory:
    """One gate job's ticks and pauses"""

    repo: str
    ticks: tuple[Entry, ...]
    pauses: tuple[PauseLine, ...]


@dataclass(frozen=True, slots=True)
class FleetHistory(ops.Result):
    """The history of every gate job of this host, in plist order"""

    since: dt.datetime
    until: dt.datetime
    repos: tuple[GateHistory, ...]


@dataclass(frozen=True, slots=True)
class Waits(ops.Result):
    """S-136-11: one gate's waits in the window, their summary, and its sessions at once"""

    since: dt.datetime
    until: dt.datetime
    waits: tuple[TimedWait, ...]
    summary: Mapping[str, object]
    at_once: AtOnce


@dataclass(frozen=True, slots=True)
class GateWaits:
    """One gate job's waits"""

    repo: str
    waits: tuple[TimedWait, ...]
    summary: Mapping[str, object]
    at_once: AtOnce


@dataclass(frozen=True, slots=True)
class FleetWaits(ops.Result):
    """The waits of every gate job of this host, in plist order"""

    since: dt.datetime
    until: dt.datetime
    repos: tuple[GateWaits, ...]


@dataclass(frozen=True, slots=True)
class Charted(ops.Result):
    """S-115-1: the file the chart was written to"""

    wrote: str


@dataclass(frozen=True, slots=True)
class NoTick(ops.Result):
    """What `--follow` says first of a gate with no tick and no pause since then"""

    repo: str | None
    since: dt.datetime


@dataclass(frozen=True, slots=True)
class FollowedTick(ops.Result):
    """S-138-7: a tick `--follow` read; repo is its gate job's with `--fleet`, None without"""

    repo: str | None
    tick: Entry


@dataclass(frozen=True, slots=True)
class FollowedPause(ops.Result):
    """S-138-7: a pause line from before the follow began"""

    repo: str | None
    pause: PauseLine


@dataclass(frozen=True, slots=True)
class FollowedEnd(ops.Result):
    """S-138-7: a session's end `--follow` read"""

    repo: str | None
    session_end: SessionEnd


type Followed = NoTick | FollowedTick | FollowedPause | FollowedEnd


# -- the gates it reads ------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Place:
    """A gate whose journals are read: its repo with `--fleet`, None for the checkout's; the name its
    chart gives it; the owner whose pauses hold it, None for a checkout with no GitHub origin; and
    its state folder"""

    repo: str | None
    name: str
    owner: str | None
    state: Path

    def journals(self) -> tuple[list[TickLine], dict[str, SessionEnd]]:
        return load_ticks(self.state / TICKS), load_sessions(self.state / SESSIONS_JOURNAL)


def place_of(checkout: Path) -> Place:
    """The gate of the checkout, whose own state folder holds its journals"""
    state = kept_folder(checkout)
    if state is None:
        raise ShipmillError(
            f"{checkout} is not a git checkout; run history in the gate's checkout, or pass --repo PATH"
        )
    origin = host_checkout.origin(checkout)
    return Place(None, checkout.resolve().name, None if origin is None else origin.partition("/")[0], state)


def fleet_places(home: Path) -> list[Place]:
    """Every gate job's on this host, in plist order, each from its job's WorkingDirectory"""
    found = []
    for repo in job_repos(home):
        job = gate_job(repo, home)
        if job is None:  # its plist went since the folder was listed
            raise ShipmillError(f"the launchd job for {repo} is gone; run history again")
        state = kept_folder(job.checkout)
        if state is None:
            raise ShipmillError(f"the launchd job for {repo} runs in {job.checkout}, which is no git checkout")
        found.append(Place(str(repo), str(repo), str(repo).partition("/")[0], state))
    return found


# -- the reads ---------------------------------------------------------------------------------


def entries(state: Path, since: dt.datetime, until: dt.datetime | None = None) -> list[Entry]:
    """The history of the gate whose state folder is state"""
    return history(load_ticks(state / TICKS), load_sessions(state / SESSIONS_JOURNAL), since, until)


def read(place: Place, paused: Sequence[PauseLine], since: dt.datetime, until: dt.datetime) -> History:
    """One gate's ticks and the pauses that held it, from since on and before until"""
    held = held_pauses(paused, place.owner, since, until)
    return History(NAME, since, until, tuple(entries(place.state, since, until)), tuple(held))


def read_fleet(
    places: Sequence[Place], paused: Sequence[PauseLine], since: dt.datetime, until: dt.datetime
) -> FleetHistory:
    found = [(place.name, read(place, paused, since, until)) for place in places]
    return FleetHistory(NAME, since, until, tuple(GateHistory(name, h.ticks, h.pauses) for name, h in found))


def read_waits(place: Place, since: dt.datetime, until: dt.datetime) -> Waits:
    """S-136-8, S-136-9: one gate's waits and its sessions at once"""
    ticks, ends = place.journals()
    found = waits_report(ticks, ends, since, until)
    return Waits(NAME, since, until, found.waits, found.summary(), found.at_once)


def read_fleet_waits(places: Sequence[Place], since: dt.datetime, until: dt.datetime) -> FleetWaits:
    found = [(place.name, read_waits(place, since, until)) for place in places]
    return FleetWaits(NAME, since, until, tuple(GateWaits(name, w.waits, w.summary, w.at_once) for name, w in found))


def chart(
    path: Path,
    places: Sequence[Place],
    paused: Sequence[PauseLine],
    since: dt.datetime,
    now: dt.datetime,
    loaded: Callable[[str], bool] | None,
) -> Charted:
    """S-115-1: the SVG of the gates over since to now, in the host's local zone at each instant, so a
    window across a change of the clock keeps each time's own offset, written to path; loaded, given
    for a fleet, says whether each job is loaded"""
    gates = []
    for place in places:
        ticks, ends = place.journals()
        spans = pause_spans([line for line in paused if line.holds(place.owner)])
        gates.append(Gate(place.name, ticks, ends, loaded is None or loaded(place.name), spans))
    path.write_text(svg(gates, Window(since, now, None), fleet=loaded is not None), encoding="utf-8")
    return Charted(NAME, str(path))


# -- --follow (spec 138) -----------------------------------------------------------------------

type Stamp = tuple[int, int] | None
"""A journal's size and modification time in ns; None while it doesn't exist"""


def stamp(path: Path) -> Stamp:
    try:
        found = path.stat()
    except FileNotFoundError:  # not written yet, or between a rewrite's steps: read as absent
        return None
    return (found.st_size, found.st_mtime_ns)


class Stop:
    """S-138-7: whether --follow was asked to stop; handle is the SIGINT and SIGTERM handler
    trapped installs, and a test calls it itself"""

    def __init__(self) -> None:
        self.asked = False

    def handle(self, signum: int, frame: FrameType | None) -> None:
        self.asked = True


@contextmanager
def trapped(stop: Stop) -> Iterator[None]:
    """SIGINT and SIGTERM ask stop while it holds; each signal's handler before is put back after"""
    before = {s: signal.getsignal(s) for s in (signal.SIGINT, signal.SIGTERM)}
    for s in before:
        signal.signal(s, stop.handle)
    try:
        yield
    finally:
        for s, handler in before.items():
            if handler is not None:  # None: a handler not installed from Python, which can't be put back
                signal.signal(s, handler)


@dataclass(frozen=True, slots=True)
class Pace:
    """S-138-7: how --follow waits between two looks, and the stop that ends it; the command's sleeps
    for real, a test's returns at once and asks the stop when it is done"""

    sleep: Callable[[float], None] = time.sleep
    stop: Stop = field(default_factory=Stop)


class Journals:
    """S-138-7: one gate's ticks.jsonl and sessions.jsonl as --follow reads them, and what it
    returned: each tick by its at, each session end by its session, so a journal the retention
    step rewrote gives nothing again. Each read takes whole lines alone, so a line a tick is
    still appending is read once it is whole, and a journal that doesn't exist yet reads empty"""

    def __init__(self, place: Place) -> None:
        self.place = place
        self._stamps: tuple[Stamp, Stamp] | None = None
        self._ticks: set[dt.datetime] = set()
        self._ends: set[str] = set()

    def _read(self) -> tuple[list[TickLine], dict[str, SessionEnd]] | None:
        """Both journals when either's size or modification time changed since the last read; None
        when neither did. The stamps are taken before the read, so a line appended while it reads
        changes them for the next look"""
        ticks, ends = self.place.state / TICKS, self.place.state / SESSIONS_JOURNAL
        stamps = (stamp(ticks), stamp(ends))
        if stamps == self._stamps:
            return None
        self._stamps = stamps
        return load_ticks(ticks, True), load_sessions(ends, True)

    def begin(self, since: dt.datetime, paused: Sequence[PauseLine]) -> list[Followed]:
        """The history from since on, in time order; every tick and session end the journals hold now
        counts as returned"""
        ticks, ends = self._read() or ([], {})
        self._ticks.update(tick.at for tick in ticks)
        self._ends.update(ends)
        repo = self.place.repo
        found: list[tuple[dt.datetime, Followed]] = [
            (entry.tick.at, FollowedTick(NAME, repo, entry)) for entry in history(ticks, ends, since)
        ]
        found += [(p.at, FollowedPause(NAME, repo, p)) for p in held_pauses(paused, self.place.owner, since)]
        return in_order(found) or [NoTick(NAME, repo, since)]

    def new(self) -> list[Followed]:
        """What the journals gained since the last read, each once, in time order: each tick with
        the ends its sessions have, and each session end at its end (one with no log at its launch)"""
        gained = self._read()
        if gained is None:
            return []
        ticks, ends = gained
        repo = self.place.repo
        found: list[tuple[dt.datetime, Followed]] = []
        for tick in ticks:
            if tick.at not in self._ticks:
                self._ticks.add(tick.at)
                found.append((tick.at, FollowedTick(NAME, repo, entry_of(tick, ends))))
        for session, end in ends.items():
            if session not in self._ends:
                self._ends.add(session)
                found.append((end.ended or end.launched, FollowedEnd(NAME, repo, end)))
        return in_order(found)


def in_order(found: list[tuple[dt.datetime, Followed]]) -> list[Followed]:
    return [item for _, item in sorted(found, key=lambda timed: timed[0])]


def follow(places: Sequence[Place], paused: Sequence[PauseLine], since: dt.datetime, pace: Pace) -> Iterator[Followed]:
    """S-138-7: the history from since on, then, until pace's stop is asked by SIGINT or SIGTERM, what
    each gate's journals gain, looked at every POLL seconds. A malformed line fails it as history
    fails"""
    gates = [Journals(place) for place in places]
    with trapped(pace.stop):
        for gate in gates:
            yield from gate.begin(since, paused)
        while not pace.stop.asked:
            pace.sleep(POLL)
            if pace.stop.asked:
                break
            for gate in gates:
                yield from gate.new()


# -- the arguments -----------------------------------------------------------------------------


def since_of(text: str, now: dt.datetime, flag: str = "--since", local: bool = False) -> dt.datetime:
    """--since, or --until in the same forms (S-136-10): `today` (UTC midnight), `<N>h` or `<N>d`
    back from now, a date (YYYY-MM-DD, its UTC midnight), or an ISO time with its offset; with
    local, as --chart reads them, `today` and a date are the host's local midnight (S-138-9)"""
    here = now.astimezone() if local else now.astimezone(dt.UTC)
    if text == "today":
        return here.replace(hour=0, minute=0, second=0, microsecond=0)
    span = SPAN.fullmatch(text)
    found = None
    try:
        if span is not None and len(span[1]) <= SPAN_DIGITS:
            return now - int(span[1]) * (dt.timedelta(hours=1) if span[2] == "h" else dt.timedelta(days=1))
        if DATE.fullmatch(text):
            return dt.datetime.combine(dt.date.fromisoformat(text), dt.time(), tzinfo=here.tzinfo)
        found = dt.datetime.fromisoformat(text)
    except ValueError, OverflowError:  # no date of the calendar, or a span past its first year
        found = None
    if found is None or found.tzinfo is None:
        raise bad(f"{flag} {text!r} is not a time: use today, <N>h, <N>d, YYYY-MM-DD, or an ISO time with its offset")
    return found


def bad(message: str) -> ops.Refused:
    return ops.refuse(ops.Code.BAD_ARGUMENTS, message)


@dataclass(frozen=True, slots=True)
class Here:
    """What the command takes from the host it runs on, each given by a test: the user's home, the
    environment, the moment, whether launchd has a job loaded, and how `--follow` waits"""

    home: Path = field(default_factory=Path.home)
    environ: Mapping[str, str] = field(default_factory=lambda: os.environ)
    now: dt.datetime = field(default_factory=lambda: dt.datetime.now(dt.UTC))
    loaded: Callable[[str], bool] = launchd.loaded
    pace: Pace = field(default_factory=Pace)


def run(argv: Sequence[str], here: Here | None = None) -> ops.Result | Iterator[Followed]:
    parser = arguments(NAME, "Print what the gate did on this host, from its own journals (specs 113, 115, 136, 138).")
    parser.add_argument(
        "--since",
        default="today",
        metavar="WHEN",
        help="today (the default), <N>h, <N>d, YYYY-MM-DD, or an ISO time with its offset; today and a date are UTC"
        " midnight, the local one with --chart",
    )
    parser.add_argument("--until", metavar="WHEN", help="end the window before this time, in --since's forms (now)")
    parser.add_argument("--fleet", action="store_true", help="read every gate job's journal on this host")
    parser.add_argument(
        "--follow",
        action="store_true",
        help="then keep printing each tick and session end as the journals gain them, until SIGINT or SIGTERM",
    )
    parser.add_argument(
        "--waits",
        action="store_true",
        help="print each ready item's wait for its session and the sessions running at once, per gate (spec 136)",
    )
    parser.add_argument(
        "--chart",
        metavar="FILE",
        type=Path,
        help="write the load as an SVG, in the host's local zone: lanes up to 2 days, a row per gate with --fleet, a"
        " heatmap beyond (spec 115)",
    )
    args = parser.parse_args(argv)
    here = here or Here()
    charted: Path | None = args.chart
    if args.follow:  # S-138-8
        for flag, on in (
            ("--chart", charted is not None),
            ("--waits", args.waits),
            ("--until", args.until is not None),
        ):
            if on:
                raise bad(f"--follow prints up to now as it goes and takes no {flag}: pass one of them")
    if charted is not None:
        for flag, on in (("--until", args.until is not None), ("--waits", args.waits)):
            if on:
                raise bad(f"--chart draws up to now and takes no {flag}: pass --chart without it")
        if args.json:
            raise bad("--chart writes an SVG and --json prints JSON: pass one of them")
    since = since_of(args.since, here.now, local=charted is not None)
    until = here.now if args.until is None else since_of(args.until, here.now, "--until")
    if args.until is not None and until <= since:
        raise bad(f"--until {until.isoformat()} is not after --since {since.isoformat()}")
    if charted is not None and since >= here.now:
        raise bad(f"--since {since.isoformat()} is not before now; a chart needs a span")
    paused = load_pauses(host_folder(here.environ, here.home) / PAUSES)
    places = fleet_places(here.home) if args.fleet else [place_of(args.repo)]
    if not places and (args.follow or charted is not None):  # a follow would wait for SIGINT printing nothing
        raise ShipmillError(f"--fleet found no gate job on this host to {'follow' if args.follow else 'chart'}")
    if args.follow:
        return follow(places, paused, since, here.pace)
    if charted is not None:
        return chart(charted, places, paused, since, here.now, here.loaded if args.fleet else None)
    if args.waits:
        return read_fleet_waits(places, since, until) if args.fleet else read_waits(places[0], since, until)
    return read_fleet(places, paused, since, until) if args.fleet else read(places[0], paused, since, until)
