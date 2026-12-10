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
pause of each cause and bucket

#2492 (D-161): a launch preflight that refuses for a cause of the host writes a pause beside
them, which every tick of every gate reads before its first GitHub read: `hooks_failed.json`
with the plugin version whose self-test failed, `claude_auth/<credential>.json` keyed as spec
089's pauses are, and `github_auth/<bucket>.json` for an outage on a spec 114 bucket"""

import datetime as dt
import enum
import fcntl
import json
import shutil
import subprocess
from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
from pathlib import Path
from typing import TextIO

from shipmill.claude_pause import NAMED, pauses_dir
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
    journal_line(folder, PauseLine(at, event, pause.cause.value, pause.bucket, why))


def journal_line(folder: Path, line: PauseLine) -> None:
    """journal_pause's write, for any cause the journal takes"""
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / PAUSES
    with (folder / PAUSES_LOCK).open("a", encoding="utf-8") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        append(path, line.record())
        prune_journal(path, "at", line.at)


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


# -- a preflight's pause of the host (#2492, D-161) ----------------------------------------------


class Preflight(enum.StrEnum):
    """The launch preflights whose refusal pauses the host, as their records and journal lines
    name them"""

    HOOKS = "hooks_failed"
    CLAUDE = "claude_auth"
    GITHUB = "github_auth"


PREFLIGHT_LOCK = "preflight.lock"  # the flock every write of a preflight's pause takes
PROBE_EVERY = dt.timedelta(minutes=5)  # a github_auth pause asks GitHub at most this often across the host
PREFLIGHT_KEYS = frozenset({"cause", "at", "repo", "problem", "fix", "version", "checked", "lifted"})
PROBLEM_SHOWN = 300  # a problem is kept cut to this many characters
PLUGIN_NAMED = "shipmill@shipmill"


@dataclass(frozen=True, slots=True)
class PreflightPause:
    """A preflight's pause of the host: its cause, what it is keyed on (none for hooks_failed,
    the credential's id for claude_auth, the bucket's name for github_auth), when and by which
    gate's repo it was written, the preflight's problem and fix, for hooks_failed the plugin
    version whose self-test failed, for github_auth when GitHub was last asked, and when it
    lifted, None while it holds. It never holds a token: a credential is named by its hash"""

    cause: Preflight
    key: str | None
    at: dt.datetime
    repo: str
    problem: str
    fix: str
    version: str | None = None
    checked: dt.datetime | None = None
    lifted: dt.datetime | None = None

    def __post_init__(self) -> None:
        preflight_path(Path(), self.cause, self.key)  # the key its cause takes
        if (self.version is None) is (self.cause is Preflight.HOOKS):
            raise ValueError("only a hooks_failed pause names the plugin version, and it must")
        if self.checked is not None and self.cause is not Preflight.GITHUB:
            raise ValueError("only a github_auth pause records when GitHub was last asked")
        if not self.repo or not self.problem or not self.fix:
            raise ValueError("a preflight's pause names the gate's repo, the problem, and its fix")
        if self.at.tzinfo is None:
            raise ValueError("at must carry its offset")

    @property
    def holds(self) -> bool:
        return self.lifted is None

    @property
    def bucket(self) -> Bucket | None:
        return Bucket(self.key) if self.cause is Preflight.GITHUB and self.key is not None else None

    def record(self) -> dict[str, object]:
        found: dict[str, object] = {
            "cause": self.cause.value,
            "at": self.at.isoformat(),
            "repo": self.repo,
            "problem": self.problem,
            "fix": self.fix,
        }
        if self.version is not None:
            found["version"] = self.version
        if self.checked is not None:
            found["checked"] = self.checked.isoformat()
        if self.lifted is not None:
            found["lifted"] = self.lifted.isoformat()
        return found

    def asks_at(self) -> dt.datetime:
        """When a github_auth pause asks GitHub next: PROBE_EVERY after it last did, or after it
        was written"""
        return (self.checked or self.at) + PROBE_EVERY

    def until(self) -> str:
        """What lifts it, as its PAUSED line and doctor name it"""
        if self.cause is Preflight.HOOKS:
            return (
                f"the installed {PLUGIN_NAMED} is no longer {self.version}, and the next launch tests its hooks again"
            )
        if self.cause is Preflight.CLAUDE:
            return "claude auth status passes with this credential, asked by each tick"
        probe = "gh api repos/<repo> as the host's login" if self.key == "host" else "the App check's GET /app"
        when = self.asks_at().isoformat(timespec="minutes")
        return f"GitHub answers {probe}, asked at most once every 5 minutes across the host, next at {when}"

    def reason(self) -> str:
        """The PAUSED reason: the cause, the problem, the gate that found it, what lifts it, and
        the fix after "fix: " """
        scope = "" if self.cause is Preflight.HOOKS else " on this credential"
        if self.cause is Preflight.GITHUB:
            scope = f" on {self.key}"
        found = self.at.isoformat(timespec="minutes")
        return (
            f"{self.cause.value}: {self.problem} (found by the gate of {self.repo} at {found}); no gate on this host"
            f"{scope} starts a session or reads GitHub until {self.until()}; fix: {self.fix}"
        )

    def held(self) -> HostHeld:
        return HostHeld(self.reason(), self.fix)


def preflight_path(folder: Path, cause: Preflight, key: str | None) -> Path:
    """`hooks_failed.json`, `claude_auth/<credential>.json`, or `github_auth/<bucket>.json`; a
    key its cause doesn't take is refused"""
    if cause is Preflight.HOOKS:
        if key is not None:
            raise ValueError("a hooks_failed pause is keyed on nothing")
        return folder / f"{cause.value}.json"
    if key is None:
        raise ValueError(f"a {cause.value} pause is keyed on its credential or bucket")
    if cause is Preflight.CLAUDE and NAMED.fullmatch(key) is None:
        raise ValueError(f"a claude_auth pause is keyed on login or 16 hex digits, got {key!r}")
    if cause is Preflight.GITHUB:
        Bucket(key)
    return folder / cause.value / f"{key}.json"


def load_preflight(folder: Path, cause: Preflight, key: str | None = None) -> PreflightPause | None:
    """The preflight's pause of cause on key, lifted or not, None without one; a file shipmill
    doesn't write fails, naming it and its fix, rather than pause or launch on a guess"""
    path = preflight_path(folder, cause, key)
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict) or not {"cause", "at", "repo", "problem", "fix"} <= set(data) <= PREFLIGHT_KEYS:
            raise ValueError("expected cause, at, repo, problem, fix, and version, checked, and lifted or not")
        if data["cause"] != cause.value:
            raise ValueError(f"cause must be {cause.value}, got {data['cause']!r}")
        repo, problem, fix, version = data["repo"], data["problem"], data["fix"], data.get("version")
        if not all(isinstance(v, str) for v in (repo, problem, fix)) or not isinstance(version, str | None):
            raise ValueError("repo, problem, fix, and version must be strings")
        checked = moment(data["checked"], "checked") if "checked" in data else None
        lifted = moment(data["lifted"], "lifted") if "lifted" in data else None
        return PreflightPause(cause, key, moment(data["at"], "at"), repo, problem, fix, version, checked, lifted)
    except ValueError as exc:  # json.JSONDecodeError is a ValueError
        raise malformed(path, exc) from None


class _Locked:
    """The exclusive flock on `host/preflight.lock`, so two gates never write one record at once"""

    def __init__(self, folder: Path) -> None:
        self.folder = folder
        self.lock: TextIO | None = None

    def __enter__(self) -> None:
        self.folder.mkdir(parents=True, exist_ok=True)
        self.lock = (self.folder / PREFLIGHT_LOCK).open("a", encoding="utf-8")
        fcntl.flock(self.lock, fcntl.LOCK_EX)

    def __exit__(self, *_: object) -> None:
        if self.lock is not None:
            self.lock.close()


def start_preflight(folder: Path, pause: PreflightPause) -> bool:
    """The first gate a preflight refuses writes its pause and journals its start (S-115-9);
    a pause of the cause and key that already holds is kept, written by the gate that found it
    first. A github_auth pause counts its refusal as GitHub's last ask. A hooks_failed pause's
    fix names its record's removal too, since a fix that needs no new plugin, such as installing
    uv, lifts nothing by itself. True when this one was written"""
    problem = pause.problem[:PROBLEM_SHOWN]
    path = preflight_path(folder, pause.cause, pause.key)
    fix = f"{pause.fix}, then rm {path}" if pause.cause is Preflight.HOOKS else pause.fix
    pause = replace(pause, problem=problem, fix=fix, checked=pause.at if pause.cause is Preflight.GITHUB else None)
    with _Locked(folder):
        found = load_preflight(folder, pause.cause, pause.key)
        if found is not None and found.holds:
            return False
        write(path, pause.record())
        journal_line(folder, PauseLine(pause.at, "start", pause.cause.value, pause.bucket, f"{problem} ({pause.repo})"))
    return True


def lift_preflight(folder: Path, pause: PreflightPause, now: dt.datetime, why: str) -> None:
    """The pause kept, marked lifted at now, and its lift journalled with why, unless another
    gate lifted or replaced it meanwhile"""
    with _Locked(folder):
        found = load_preflight(folder, pause.cause, pause.key)
        if found is None or not found.holds or found.at != pause.at:
            return
        write(preflight_path(folder, pause.cause, pause.key), replace(found, lifted=now).record())
        journal_line(folder, PauseLine(now, "lift", pause.cause.value, pause.bucket, why))


@dataclass(frozen=True, slots=True)
class PreflightReads:
    """What a preflight's pause of Claude Code lifts on: version, the version of the user- or
    managed-scope install a session in the gate's checkout would load (a local read; None when
    a project or local install applies, none does, or it can't be read); auth, whether `claude
    auth status` passes with the gate's credential. None asks nothing, and the pause holds"""

    version: Callable[[], str | None]
    auth: Callable[[], bool] | None = None


def preflight_held(
    folder: Path,
    credential: str | None,
    reads: PreflightReads,
    now: dt.datetime,
    dry_run: bool,
    headless: bool = True,
) -> HostHeld | None:
    """#2492 (D-161): the host's hooks_failed pause, read by a headless gate alone, since a
    failed self-test pauses no interactive one (S-026-16), then the credential's claude_auth
    pause; both leave GitHub answering, so a tick reads them after its running session's
    decision, which renews its claims (S-102-9). hooks_failed is written for a user- or
    managed-scope install's version, so it holds a gate whose sessions load that version and
    lifts once one loads another; a gate with no such install read (a project or local install,
    none, or a failed read) is neither held by it nor lifts it. claude_auth lifts once `claude
    auth status` passes. A lifted pause is kept, marked lifted; a dry run lifts nothing. The
    first that still holds; None when none holds"""
    found = load_preflight(folder, Preflight.HOOKS) if headless else None
    if found is not None and found.holds:
        version = reads.version()
        if version == found.version:
            return found.held()
        if version is not None and not dry_run:
            lift_preflight(folder, found, now, f"{PLUGIN_NAMED} {version} applies, not {found.version}")
    if credential is not None:
        found = load_preflight(folder, Preflight.CLAUDE, credential)
        if found is not None and found.holds:
            if reads.auth is None or not reads.auth():
                return found.held()
            if not dry_run:
                lift_preflight(folder, found, now, "claude auth status passes")
    return None


def github_held(
    folder: Path, bucket: Bucket, answers: Callable[[], bool] | None, now: dt.datetime, dry_run: bool
) -> HostHeld | None:
    """#2492 (D-161), before a tick's first GitHub read, right after the bucket's own pause: the
    bucket's github_auth pause, which lifts once GitHub answers, asked at most once every
    PROBE_EVERY across the host. The gate that finds the ask due records it under the flock
    before it asks, so a gate ticking meanwhile asks nothing, then lifts the pause when GitHub
    answered; a dry run asks GitHub nothing"""
    found = load_preflight(folder, Preflight.GITHUB, bucket.name)
    if found is None or not found.holds:
        return None
    if dry_run or answers is None or now < found.asks_at():
        return found.held()
    with _Locked(folder):
        found = load_preflight(folder, Preflight.GITHUB, bucket.name)
        if found is None or not found.holds:
            return None
        if now < found.asks_at():  # another gate asked meanwhile
            return found.held()
        found = replace(found, checked=now)
        write(preflight_path(folder, Preflight.GITHUB, bucket.name), found.record())
    if not answers():
        return found.held()
    lift_preflight(folder, found, now, f"GitHub answered on {bucket}")
    return None


def preflight_pauses(
    folder: Path, credential: str | None, bucket: Bucket | None, headless: bool = True
) -> list[PreflightPause]:
    """The preflight pauses that hold a gate on credential and bucket, as doctor names them,
    hooks_failed for a headless gate alone, as preflight_held reads it; reads the records,
    never writes one"""
    found = [load_preflight(folder, Preflight.HOOKS) if headless else None]
    if credential is not None:
        found.append(load_preflight(folder, Preflight.CLAUDE, credential))
    if bucket is not None:
        found.append(load_preflight(folder, Preflight.GITHUB, bucket.name))
    return [p for p in found if p is not None and p.holds]
