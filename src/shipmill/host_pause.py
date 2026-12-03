"""Spec 095: the host's pause, beside the credential's (spec 089). A headless session that ended
ok in its result but whose failed tool calls read GitHub's rate limit (`github_limit`) or a full
disk (`disk`) writes a record for the host, `$XDG_STATE_HOME/shipmill/host/<cause>.json`; every
gate on the host reads both records before it launches and, while one holds, starts no session.
A `github_limit` pause lifts once `gh api rate_limit` shows room in `core` and `graphql`, else at
the reset it recorded, or GitHub's hour after the end without one; a `disk` pause once the file
system holding the gate's checkout has DISK_FLOOR free (D-112).

Spec 114 (D-124): a `github_limit` pause is per bucket, `host/github_limit/<bucket>.json`, its
probe read with the bucket's own token, and a gate whose bucket is paused, or at the tick's
reserve in the ledger, reads nothing from GitHub (`bucket_held`)

Spec 115 (S-115-9): each pause written appends a `start` line, and each lift a `lift` line, to
`host/pauses.jsonl`, which `shipmill history` reads, since the records keep only the latest
pause of each cause and bucket"""

import datetime as dt
import fcntl
import json
import shutil
import subprocess
from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
from pathlib import Path

from shipmill.claude_pause import pauses_dir
from shipmill.github_budget import Bucket, Ledger, Priority, reading_of
from shipmill.history import PAUSES, PauseLine, append, prune_journal
from shipmill.walk import End, malformed, moment, write

CAUSES = (End.GITHUB_LIMIT, End.DISK)
PAUSES_LOCK = "pauses.lock"  # the flock every write of the pause journal takes (S-115-9)
KEYS = frozenset({"cause", "session", "at", "resets_at", "lifted", "bucket"})
DISK_FLOOR = 2 * 1024**3  # bytes free on the checkout's file system a disk pause lifts at (S-095-6)
GITHUB_WINDOW = dt.timedelta(hours=1)  # GitHub's rate limit window: a limit with no reset read lifts after it
RESOURCES = ("core", "graphql")  # the budgets `gh` spends that a gate's sessions read through
RATE_LIMIT = ("api", "rate_limit")  # `gh api rate_limit`, which spends no request of the budget


def host_dir(environ: Mapping[str, str], home: Path) -> Path:
    """`$XDG_STATE_HOME/shipmill/host`, beside spec 089's `claude` folder"""
    return pauses_dir(environ, home).parent / "host"


@dataclass(frozen=True, slots=True)
class HostPause:
    """The host's pause for one cause: the session whose end wrote it, when it ended, for a
    github_limit the reset gh api rate_limit read then (None when no budget was spent), and when
    it lifted, None while it holds. A lifted pause stays on disk, so the same session's end, which
    gate.json keeps naming until the next launch, never writes it again. A github_limit pause
    names its bucket (S-114-8), a disk pause none"""

    cause: End
    session: str
    at: dt.datetime
    resets_at: dt.datetime | None = None
    lifted: dt.datetime | None = None
    bucket: Bucket | None = None

    def __post_init__(self) -> None:
        if self.cause not in CAUSES:
            raise ValueError(f"a host pause's cause is github_limit or disk, got {self.cause!r}")
        if self.resets_at is not None and self.cause is not End.GITHUB_LIMIT:
            raise ValueError("only a github_limit pause has resets_at")
        if (self.bucket is None) is (self.cause is End.GITHUB_LIMIT):
            raise ValueError("a github_limit pause names its bucket, and a disk pause none")
        if not self.session:
            raise ValueError("a host pause names the session whose end wrote it")

    @property
    def holds(self) -> bool:
        return self.lifted is None

    def record(self) -> dict[str, object]:
        found: dict[str, object] = {"cause": self.cause.value, "session": self.session, "at": self.at.isoformat()}
        if self.resets_at is not None:
            found["resets_at"] = self.resets_at.isoformat()
        if self.lifted is not None:
            found["lifted"] = self.lifted.isoformat()
        if self.bucket is not None:
            found["bucket"] = self.bucket.name
        return found

    def lifts_at(self) -> dt.datetime:
        """When a github_limit pause lifts by the clock, the probe unread: its reset, else GitHub's
        hour after the end (S-095-5)"""
        return self.resets_at if self.resets_at is not None else self.at + GITHUB_WINDOW

    def lifting(self, at: dt.datetime) -> HostPause:
        return replace(self, lifted=at)


def pause_path(folder: Path, cause: End, bucket: Bucket | None = None) -> Path:
    """`disk.json`, or a github_limit pause's `github_limit/<bucket>.json` (S-114-8)"""
    if cause not in CAUSES:
        raise ValueError(f"a host pause's cause is github_limit or disk, got {cause!r}")
    if (bucket is None) is (cause is End.GITHUB_LIMIT):
        raise ValueError("a github_limit pause is read by its bucket, and a disk pause by none")
    return folder / f"{cause.value}.json" if bucket is None else folder / cause.value / f"{bucket}.json"


def load_host_pause(folder: Path, cause: End, bucket: Bucket | None = None) -> HostPause | None:
    """The host's pause for cause (and a github_limit's bucket), lifted or not, None without one;
    a file shipmill doesn't write is refused"""
    path = pause_path(folder, cause, bucket)
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict) or not {"cause", "session", "at"} <= set(data) <= KEYS:
            raise ValueError("expected cause, session, at, and resets_at and lifted or not")
        if data["cause"] != cause.value:
            raise ValueError(f"cause must be {cause.value}, got {data['cause']!r}")
        if not isinstance(data["session"], str):
            raise ValueError("session must be a string")
        if data.get("bucket", None if bucket is None else bucket.name) != (None if bucket is None else bucket.name):
            raise ValueError(f"bucket must be {bucket}")
        resets = moment(data["resets_at"], "resets_at") if "resets_at" in data else None
        lifted = moment(data["lifted"], "lifted") if "lifted" in data else None
        return HostPause(cause, data["session"], moment(data["at"], "at"), resets, lifted, bucket)
    except ValueError as exc:
        raise malformed(path, exc) from None


def save_host_pause(folder: Path, pause: HostPause) -> None:
    write(pause_path(folder, pause.cause, pause.bucket), pause.record())


def lift_host_pause(folder: Path, pause: HostPause, now: dt.datetime, why: str) -> None:
    """The pause kept, marked lifted at now, and its lift journalled with why (S-115-9)"""
    save_host_pause(folder, pause.lifting(now))
    journal_pause(folder, pause, "lift", now, why)


def journal_pause(folder: Path, pause: HostPause, event: str, at: dt.datetime, why: str) -> None:
    """S-115-9: one line appended to `host/pauses.jsonl`, then the lines older than RETENTION
    dropped, both under an exclusive flock on `host/pauses.lock`, so the gates of one host never
    lose a line to another's prune. It keeps the cause, the bucket's name, and the reason, never a
    token"""
    line = PauseLine(at, event, pause.cause.value, pause.bucket, why)
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / PAUSES
    with (folder / PAUSES_LOCK).open("a", encoding="utf-8") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        append(path, line.record())
        prune_journal(path, "at", at)


@dataclass(frozen=True, slots=True)
class Rate:
    """`gh api rate_limit` as a github_limit pause reads it: room, every resource of RESOURCES
    has some remaining; resets, the latest reset of those with none remaining, None when none is
    spent"""

    room: bool
    resets: dt.datetime | None


RateProbe = Callable[[Bucket], Rate | None]  # a bucket read with its own token; None: it can't be read
FreeSpace = Callable[[Path], int]  # the bytes free on the file system holding a folder


def rate_of(text: str) -> Rate | None:
    """`gh api rate_limit`'s JSON read for RESOURCES' `remaining` and `reset` (epoch seconds);
    None when it isn't that shape"""
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        return None
    resources = data.get("resources") if isinstance(data, dict) else None
    if not isinstance(resources, dict):
        return None
    spent: list[dt.datetime] = []
    for name in RESOURCES:
        found = resources.get(name)
        if not isinstance(found, dict):
            return None
        remaining, reset = found.get("remaining"), found.get("reset")
        if not isinstance(remaining, int) or isinstance(remaining, bool):
            return None
        if not isinstance(reset, int) or isinstance(reset, bool):
            return None
        if remaining <= 0:
            spent.append(dt.datetime.fromtimestamp(reset, tz=dt.UTC))
    return Rate(not spent, max(spent, default=None))


EnvOf = Callable[[Bucket], Mapping[str, str] | None]  # a bucket's own environment, None when none is had


def rate_probe(env_of: EnvOf, program: str | None, ledger: Ledger | None = None) -> RateProbe:
    """Spec 095 (S-095-5), spec 114 (S-114-8): `gh api rate_limit` with the bucket's own token,
    env_of's environment for it, its reading saved in ledger when given; None when the bucket has
    no environment, gh is missing, doesn't answer in 60 s, exits non-zero, or prints no rate"""

    def probe(bucket: Bucket) -> Rate | None:
        environ = env_of(bucket)
        if program is None or environ is None:
            return None
        try:
            proc = subprocess.run(
                [program, *RATE_LIMIT],
                capture_output=True,
                text=True,
                encoding="utf-8",
                timeout=60,
                env=dict(environ),
                check=False,
            )
        except FileNotFoundError, subprocess.TimeoutExpired:
            return None
        if proc.returncode != 0:
            return None
        if ledger is not None:
            found = reading_of(proc.stdout, bucket, dt.datetime.now(dt.UTC))
            if found is not None:
                ledger.save(found)
        return rate_of(proc.stdout)

    return probe


def free_space(folder: Path) -> int:
    return shutil.disk_usage(folder).free


@dataclass(frozen=True, slots=True)
class HostSeams:
    """What the host's pause reads: its folder, the rate probe, and the free space reader"""

    folder: Path
    rate: RateProbe
    free: FreeSpace = free_space

    @property
    def ledger(self) -> Ledger:
        """Spec 114's ledger, `github/` in the host's folder"""
        return Ledger(self.folder / "github")


def gib(size: int) -> str:
    return f"{size / 1024**3:.1f} GiB"


def noted_host(
    seams: HostSeams, cause: End | None, session: str | None, ended: dt.datetime, dry_run: bool, bucket: Bucket
) -> HostPause | None:
    """Spec 095 (S-095-3): the last headless session ended github_limit or disk, so the host
    pauses: the cause, the session, when it ended, and for github_limit the reset the rate probe
    reads now, on bucket, the budget the gate's sessions spend, with its own token (S-114-8).
    Written once per session, as spec 089's credential pause is: while gate.json keeps naming it,
    a later tick finds the record, lifted or not, and writes nothing; a pause of the cause (and
    bucket) that holds is kept. A dry run writes nothing and returns the pause it would write.
    None when nothing is written"""
    if cause not in CAUSES or session is None:
        return None
    named = bucket if cause is End.GITHUB_LIMIT else None
    found = load_host_pause(seams.folder, cause, named)
    if found is not None and (found.session == session or found.holds):
        return None
    resets = None
    if named is not None:
        rate = seams.rate(named)
        resets = None if rate is None else rate.resets
    pause = HostPause(cause, session, ended, resets, bucket=named)
    if not dry_run:
        save_host_pause(seams.folder, pause)
        why = "GitHub's rate limit" if named is not None else "no space left on device"
        journal_pause(seams.folder, pause, "start", ended, f"{why} stopped session {session}")
    return pause


@dataclass(frozen=True, slots=True)
class HostHeld:
    """A host pause that holds on this tick: the PAUSED reason, and the fix a person can act on"""

    reason: str
    fix: str | None = None


def host_paused(
    seams: HostSeams, noted: HostPause | None, checkout: Path, now: dt.datetime, dry_run: bool, bucket: Bucket
) -> HostHeld | None:
    """Spec 095 (S-095-4 to S-095-6): a tick of any gate on the host reads both host pauses
    before it launches, the github_limit one of bucket, the gate's (S-114-8). A github_limit
    pause lifts on the first tick the bucket's rate probe shows room, else, the probe unread, at
    its reset or GitHub's hour after the end; a disk pause on the first tick the checkout's file
    system has DISK_FLOOR free. A lifted pause is kept, marked lifted (a dry run marks nothing).
    noted is the pause this tick wrote, which a dry run didn't. The first that still holds is the
    tick's PAUSED; None when none holds"""
    for cause in CAUSES:
        named = bucket if cause is End.GITHUB_LIMIT else None
        found = noted if noted is not None and noted.cause is cause else load_host_pause(seams.folder, cause, named)
        if found is None or not found.holds:
            continue
        held = still_held(seams, found, checkout, now)
        if isinstance(held, str):
            if not dry_run:
                lift_host_pause(seams.folder, found, now, held)
            continue
        return held
    return None


def still_held(seams: HostSeams, found: HostPause, checkout: Path, now: dt.datetime) -> HostHeld | str:
    """The pause's PAUSED while it holds, else why it lifts, the reason its journal's lift line
    keeps (S-115-9)"""
    if found.bucket is not None:
        rate = seams.rate(found.bucket)
        if rate is not None and rate.room:
            return f"gh api rate_limit shows room on {found.bucket}"
        if rate is None and now >= found.lifts_at():
            when = found.lifts_at().isoformat(timespec="minutes")
            return f"gh api rate_limit unread on {found.bucket}, and its lift time {when} passed"
        until = "gh api rate_limit shows room" if rate is not None else found.lifts_at().isoformat(timespec="minutes")
        return HostHeld(
            f"github_limit: GitHub's rate limit stopped session {found.session} on {found.bucket}; "
            f"no session starts and no GitHub read is made until {until}"
        )
    free = seams.free(checkout)
    if free >= DISK_FLOOR:
        return f"the checkout's file system has {gib(free)} free"
    fix = f"free space on the file system holding {checkout}: the gate launches again at {gib(DISK_FLOOR)} free"
    reason = (
        f"disk: no space left on device stopped session {found.session}; no session starts until {checkout} "
        f"has {gib(DISK_FLOOR)} free, it has {gib(free)}; fix: {fix}"
    )
    return HostHeld(reason, fix)


def bucket_held(seams: HostSeams, bucket: Bucket, now: dt.datetime, dry_run: bool) -> HostHeld | None:
    """Spec 114 (S-114-9), before a tick's first GitHub read: bucket's github_limit pause, lifted
    as host_paused lifts it, else the ledger's record of bucket at the tick's reserve with its
    reset ahead, read again with the rate probe first when it is stale; None when neither holds,
    and the tick reads GitHub"""
    found = load_host_pause(seams.folder, End.GITHUB_LIMIT, bucket)
    if found is not None and found.holds:
        held = still_held(seams, found, seams.folder, now)
        if not isinstance(held, str):
            return held
        if not dry_run:
            lift_host_pause(seams.folder, found, now, held)
    record = seams.ledger.load(bucket)
    refused = None if record is None else record.refusal(RESOURCES, Priority.TICK, now)
    if refused is not None and record is not None and record.stale(now):  # read again, at no cost to it
        seams.rate(bucket)
        record = seams.ledger.load(bucket)
        refused = None if record is None else record.refusal(RESOURCES, Priority.TICK, now)
    if refused is None:
        return None
    return HostHeld(
        f"github_limit: GitHub's {refused.resource} budget of {bucket} is at the tick's reserve; "
        f"no session starts and no GitHub read is made until {refused.reset.isoformat(timespec='minutes')}"
    )
