"""The launches a gate keeps in `gate.json` (specs 102 and 116): each session it started, its process and its
claims. Reading and writing them, and which of them still run, are `store.launches`'"""

import datetime as dt
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from shipmill.domain.gate.claim import Holder
from shipmill.domain.gate.gate_records import minutes_between
from shipmill.domain.gate.session_state import Deaths
from shipmill.domain.grammar import CREDENTIAL_NAME as CREDENTIAL_NAMED

type StartTime = Callable[[int], str | None]
"""pid -> its process's start time; None when no such process"""

UTC = " UTC"  # ends a start time read in UTC (#3837); one without it is in the zone the machine was in
LSTART = "%a %b %d %H:%M:%S %Y"  # as `ps -o lstart=` prints one in the C locale
BEHIND, AHEAD, ZONE_STEP = dt.timedelta(hours=-12), dt.timedelta(hours=14), dt.timedelta(minutes=15)


def zone_apart(recorded: str, now: str) -> bool:
    """#3837: whether recorded, a start time a release before it wrote in the machine's zone, may be now's, read
    in UTC: they differ by what a time zone can, a whole number of quarter hours from -12 to +14 hours. The zone it
    was written in isn't on record, so a session that may still run is kept"""
    if recorded.endswith(UTC) or not now.endswith(UTC):
        return False
    try:
        offset = dt.datetime.strptime(recorded, LSTART) - dt.datetime.strptime(now.removesuffix(UTC), LSTART)
    except ValueError:  # not a time ps prints
        return False
    return BEHIND <= offset <= AHEAD and not offset % ZONE_STEP


@dataclass(frozen=True, slots=True)
class Process:
    """A headless session's process: its pid and its start time as `host.processes.start_time` reads it, or as
    `ps -o lstart=` printed it in the machine's zone for one recorded before #3837; None when the process was gone
    before it could be read. A pid alone could be reused"""

    pid: int
    started: str | None

    def __post_init__(self) -> None:
        if isinstance(self.pid, bool) or not isinstance(self.pid, int) or self.pid < 1:
            raise ValueError(f"pid must be a positive integer, got {self.pid!r}")
        if self.started is not None and (not isinstance(self.started, str) or not self.started.strip()):
            raise ValueError(f"started must be a non-empty string or null, got {self.started!r}")

    def runs(self, started: StartTime) -> bool:
        """D-17: whether the process still runs, one with its pid and recorded start time; another start
        time means the pid was reused, and one never recorded can't be told from it"""
        if self.started is None or (now := started(self.pid)) is None:
            return False
        return now == self.started or zone_apart(self.started, now)


@dataclass(frozen=True, slots=True)
class Claimed:
    """Spec 102: the claims a launch wrote, gate.json's claims: their holder, `gate <session
    id>`, the numbers, and the until they were last written with, which tells a still-working
    tick when a renewal is due without reading GitHub"""

    holder: Holder
    numbers: tuple[int, ...]
    until: dt.datetime

    def __post_init__(self) -> None:
        if not self.numbers or any(isinstance(n, bool) or not isinstance(n, int) or n < 1 for n in self.numbers):
            raise ValueError(f"claims.numbers must be issue or pull request numbers, got {self.numbers!r}")
        moment = self.until
        if moment.utcoffset() != dt.timedelta(0) or moment.second or moment.microsecond:
            raise ValueError(f"claims.until must be a UTC time to the minute, got {moment.isoformat()}")

    def due(self, now: dt.datetime, minutes: int) -> bool:
        """S-102-9: the claims are less than half of claim_minutes from their until"""
        return self.until - now < dt.timedelta(minutes=minutes) / 2


@dataclass(frozen=True, slots=True)
class Launch:
    """The last session the gate started, and the findings it started it for; process is set
    for a headless launch (D-17) and None for an interactive one; deaths, the dead sessions in
    a row right before it (#500), None when the one before it ran; item, the item's brief()
    line (`NEW #774`), None in a gate.json written before spec 048 (S-048-14); stopped, when a
    STALLED tick first sent its process group SIGTERM (spec 048), None while the gate never did;
    credential, the credential it ran with as its pause names it (spec 089), never the token;
    sandboxed, a headless launch that ran in spec 087's sandbox, whose log the first tick after
    its end reads for the sandbox's refusals (S-087-14); claims, the claims it wrote before it
    started the session (spec 102), None when it wrote none or once the tick after its end
    released them; worktree, the directory its session started in, recorded only with
    [agents] max_sessions above 1 (spec 116), None otherwise; starting, on record before its
    session's process, which the tick then completes it with (#3809), and log_held, whether a
    process holds the session's log, which a read of gate.json gives a starting one"""

    fingerprint: str
    session: str
    at: dt.datetime
    process: Process | None = None
    deaths: Deaths | None = None
    item: str | None = None
    stopped: dt.datetime | None = None
    credential: str | None = None  # spec 089: credential_id of what it ran with; None before spec 089
    sandboxed: bool = False  # spec 087: absent, false, in one written before it or launched without --sandbox
    claims: Claimed | None = None  # spec 102: absent in one written before it, or with no claim left
    worktree: Path | None = None  # spec 116: absent at max_sessions 1, and in one written before it
    starting: bool = False  # #3809: process is the tick's own, as the session's isn't on record yet
    log_held: Callable[[], bool] | None = field(default=None, compare=False, repr=False)

    def __post_init__(self) -> None:
        if not isinstance(self.starting, bool):
            raise ValueError(f"starting must be true or false, got {self.starting!r}")
        if self.starting and self.process is None:
            raise ValueError("starting needs the process of the tick that starts a headless session")
        if self.worktree is not None and (not isinstance(self.worktree, Path) or not self.worktree.is_absolute()):
            raise ValueError(f"worktree must be an absolute path, got {self.worktree!r}")
        if not isinstance(self.sandboxed, bool):
            raise ValueError(f"sandboxed must be true or false, got {self.sandboxed!r}")
        if self.sandboxed and self.process is None:
            raise ValueError("sandboxed needs a headless launch's process; an interactive session is never sandboxed")
        if self.credential is not None and (
            not isinstance(self.credential, str) or CREDENTIAL_NAMED.fullmatch(self.credential) is None
        ):
            raise ValueError(f"credential must be login or 16 hex digits, got {self.credential!r}")
        if self.item is not None and (not isinstance(self.item, str) or not self.item.strip()):
            raise ValueError(f"item must be a non-empty string, got {self.item!r}")
        if self.stopped is not None and self.process is None:
            raise ValueError("stopped needs a headless launch's process; an interactive session is never STALLED")

    def runs(self, started: StartTime) -> bool:
        """Whether its headless session's process still runs; never known of an interactive one. One still starting
        (#3809) runs while its tick does; once that is gone, while its session holds its log, and where nothing can
        tell. The tick is asked first: when it is gone, the session was started or never will be"""
        if self.process is None:
            return False
        if self.process.runs(started):
            return True
        return self.starting and (self.log_held is None or self.log_held())

    @property
    def named(self) -> str:
        """The item as a RUNNING line names it"""
        return "item not recorded" if self.item is None else self.item

    def minutes(self, now: dt.datetime) -> int:
        """Whole minutes since the launch, as of now"""
        return minutes_between(self.at, now)


@dataclass(frozen=True, slots=True)
class Launches:
    """gate.json (spec 116): newest, the newest launch, today's object, and live, every other
    launch whose session's end isn't recorded yet, each a headless one, tracked by its own
    process (D-17); live is None for a gate.json without the key, as written at max_sessions 1
    or before spec 116, which reads as its one launch and no other (S-116-3)"""

    newest: Launch
    live: tuple[Launch, ...] | None = None

    def __post_init__(self) -> None:
        others = () if self.live is None else self.live
        if any(launch.process is None for launch in others):
            raise ValueError("live: every launch in it must be a headless one, with its pid and start time")
        sessions = [self.newest.session, *(launch.session for launch in others)]
        if len(set(sessions)) != len(sessions):
            raise ValueError("live: a session must appear once in gate.json, its newest launch included")

    @property
    def others(self) -> tuple[Launch, ...]:
        """The launches besides the newest whose end isn't recorded: none without live"""
        return () if self.live is None else self.live
