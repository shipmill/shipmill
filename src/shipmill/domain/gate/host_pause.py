"""Spec 095: the host's pause, beside the credential's (spec 089). A headless session that ended ok in its
result but whose failed tool calls read GitHub's rate limit (`github_limit`) or a full disk (`disk`) writes a
record for the host; every gate on the host reads both records before it launches and, while one holds, starts
no session. These are its type and rules: when an end writes one, when it lifts, and what a held tick says.
`store.host_pause` keeps the records.

A `github_limit` pause is per bucket (spec 114, D-124) and lifts once `gh api rate_limit` shows room in `core`
and GraphQL's own rateLimit in `graphql` (spec 155), else at the reset it recorded, or GitHub's hour after the
end without one; a `disk` pause once the file system holding the gate's checkout has DISK_FLOOR free (D-112)"""

import datetime as dt
from collections.abc import Callable
from dataclasses import dataclass, replace
from pathlib import Path

from shipmill.domain.gate.bucket import Bucket
from shipmill.domain.gate.gate_records import End

HOST_CAUSES = (End.GITHUB_LIMIT, End.DISK)
DISK_FLOOR = 2 * 1024**3  # bytes free on the checkout's file system a disk pause lifts at (S-095-6)
SECONDARY_HOLD = dt.timedelta(minutes=10)  # a tick's refusal that names no reset pauses the bucket this long (S-155-12)
# opens the PAUSED of every tick GitHub's limit holds, whichever pause says it
LIMIT_HELD = f"{End.GITHUB_LIMIT.value}: "
GITHUB_WINDOW = dt.timedelta(hours=1)  # GitHub's rate limit window: a limit with no reset read lifts after it


@dataclass(frozen=True, slots=True)
class HostPause:
    """The host's pause for one cause: the session whose end wrote it, when it ended, for a
    github_limit the reset gh api rate_limit read then (None when no budget was spent), and when
    it lifted, None while it holds. A lifted pause stays on disk, so the same session's end, which
    gate.json keeps naming until the next launch, never writes it again. A github_limit pause
    names its bucket (S-114-8), a disk pause none.

    One that GitHub's limit wrote by refusing a tick's own call names no session but gate, the repo whose tick
    it was, and holds until resets_at whatever the probe says, which doesn't see that limit (S-155-12)"""

    cause: End
    session: str | None
    at: dt.datetime
    resets_at: dt.datetime | None = None
    lifted: dt.datetime | None = None
    bucket: Bucket | None = None
    gate: str | None = None

    def __post_init__(self) -> None:
        if self.cause not in HOST_CAUSES:
            raise ValueError(f"a host pause's cause is github_limit or disk, got {self.cause!r}")
        if self.resets_at is not None and self.cause is not End.GITHUB_LIMIT:
            raise ValueError("only a github_limit pause has resets_at")
        if (self.bucket is None) is (self.cause is End.GITHUB_LIMIT):
            raise ValueError("a github_limit pause names its bucket, and a disk pause none")
        if bool(self.session) is bool(self.gate):
            raise ValueError("a host pause names the session whose end wrote it, or the gate whose tick did")
        if self.gate is not None and self.resets_at is None:
            raise ValueError("a pause a refused tick wrote names when it ends")

    @classmethod
    def by_tick(cls, repo: str, bucket: Bucket, now: dt.datetime) -> HostPause:
        """GitHub's limit refused a call of that repo's tick and named no reset; now is when it did, which a
        call's own waits put minutes after the tick's start (#3792)"""
        return cls(End.GITHUB_LIMIT, None, now, now + SECONDARY_HOLD, bucket=bucket, gate=repo)

    @property
    def holds(self) -> bool:
        return self.lifted is None

    def record(self) -> dict[str, str]:
        found = {"cause": self.cause.value, "at": self.at.isoformat()}
        if self.session is not None:
            found["session"] = self.session
        if self.gate is not None:
            found["gate"] = self.gate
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

    def started(self) -> str:
        """Why it began, as its journal's start line says (S-115-9)"""
        why = "no space left on device" if self.bucket is None else "GitHub's rate limit"
        return f"{why} {self.stopped()}"

    def stopped(self) -> str:
        """What the cause stopped"""
        return f"stopped session {self.session}" if self.gate is None else f"refused a call of {self.gate}'s tick"


@dataclass(frozen=True, slots=True)
class Rate:
    """`gh api rate_limit` as a github_limit pause reads it: room, every budget gh spends has some
    remaining; resets, the latest reset of those with none remaining, None when none is spent"""

    room: bool
    resets: dt.datetime | None


type RateProbe = Callable[[Bucket], Rate | None]
"""A bucket read with its own token; None: it can't be read"""
type FreeSpace = Callable[[Path], int]
"""The bytes free on the file system holding a folder"""


@dataclass(frozen=True, slots=True)
class HostHeld:
    """A host pause that holds on this tick: the PAUSED reason, and the fix a person can act on"""

    reason: str
    fix: str | None = None


def refused_until(why: str, until: dt.datetime) -> str:
    """The PAUSED of a refusal by GitHub's limit that ends at a time"""
    moment = until.isoformat(timespec="minutes")
    return f"{LIMIT_HELD}{why}; no session starts and no GitHub read is made until {moment}"


def gib(size: int) -> str:
    return f"{size / 1024**3:.1f} GiB"


def pauses_host(found: HostPause | None, session: str) -> bool:
    """Whether a session's end writes the host's pause of its cause (and bucket), found being the one on
    record (S-095-3): once per session, lifted or not, and never over one that holds"""
    return found is None or not (found.session == session or found.holds)


def still_held(
    found: HostPause, rate_of: RateProbe, free_on: FreeSpace, checkout: Path, now: dt.datetime
) -> HostHeld | str:
    """The pause's PAUSED while it holds, else why it lifts, the reason its journal's lift line keeps
    (S-115-9). A github_limit pause lifts once the bucket's rate probe shows room, else, the probe unread,
    at its reset or GitHub's hour after the end; a disk pause once the checkout's file system has
    DISK_FLOOR free (S-095-5, S-095-6). One a tick's refusal wrote holds until its time, no probe asked
    (S-155-12)"""
    if found.gate is not None:
        if now >= found.lifts_at():
            return f"its lift time {found.lifts_at().isoformat(timespec='minutes')} passed"
        return HostHeld(refused_until(f"{found.started()} on {found.bucket}", found.lifts_at()))
    if found.bucket is not None:
        rate = rate_of(found.bucket)
        if rate is not None and rate.room:
            return f"gh api rate_limit shows room on {found.bucket}"
        if rate is None and now >= found.lifts_at():
            when = found.lifts_at().isoformat(timespec="minutes")
            return f"gh api rate_limit unread on {found.bucket}, and its lift time {when} passed"
        until = "gh api rate_limit shows room" if rate is not None else found.lifts_at().isoformat(timespec="minutes")
        return HostHeld(
            f"{LIMIT_HELD}GitHub's rate limit stopped session {found.session} on {found.bucket}; "
            f"no session starts and no GitHub read is made until {until}"
        )
    free = free_on(checkout)
    if free >= DISK_FLOOR:
        return f"the checkout's file system has {gib(free)} free"
    fix = f"free space on the file system holding {checkout}: the gate launches again at {gib(DISK_FLOOR)} free"
    reason = (
        f"disk: no space left on device stopped session {found.session}; no session starts until {checkout} "
        f"has {gib(DISK_FLOOR)} free, it has {gib(free)}; fix: {fix}"
    )
    return HostHeld(reason, fix)


def reserve_held(bucket: Bucket, resource: str, reset: dt.datetime) -> HostHeld:
    """Spec 114 (S-114-9): the PAUSED of a tick whose bucket is at the tick's reserve of a budget"""
    return HostHeld(
        f"{LIMIT_HELD}GitHub's {resource} budget of {bucket} is at the tick's reserve; "
        f"no session starts and no GitHub read is made until {reset.isoformat(timespec='minutes')}"
    )
