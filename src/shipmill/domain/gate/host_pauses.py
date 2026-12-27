"""Spec 115: the host's pauses as its journal keeps them, a start and a lift line each, and which of them
hold a gate. Lifted from `history.py`; `store.host_pauses` reads the journal's file"""

import datetime as dt
from collections.abc import Sequence
from dataclasses import dataclass

from shipmill.domain.gate.bucket import HOST, Bucket
from shipmill.domain.gate.gate_records import utc, within

PAUSE_EVENTS = ("start", "lift")
# spec 095's, then a preflight's (#2492, D-167), then a session end's (#2493)
# hooks_failed: no gate writes it since #3739, but a journal a release before wrote still reads
PAUSE_CAUSES = ("github_limit", "disk", "hooks_failed", "claude_auth", "github_auth", "network", "claude_refused")
RETIRED = "hooks_failed"
BUCKETED = ("github_limit", "github_auth", "network")  # the causes whose pause names its bucket


@dataclass(frozen=True, slots=True)
class PauseLine:
    """One line of the host's pauses.jsonl (S-115-9): when, whether the pause started or lifted,
    its cause, a github_limit pause's bucket (a disk pause's None), and why"""

    at: dt.datetime
    event: str
    cause: str
    bucket: Bucket | None
    reason: str

    def __post_init__(self) -> None:
        if self.at.tzinfo is None:
            raise ValueError("at must carry its offset")
        if self.event not in PAUSE_EVENTS:
            raise ValueError(f"event must be start or lift, got {self.event!r}")
        if self.cause not in PAUSE_CAUSES:
            raise ValueError(f"cause must be one of {', '.join(PAUSE_CAUSES)}, got {self.cause!r}")
        if (self.bucket is None) is (self.cause in BUCKETED):
            raise ValueError("a github_limit, github_auth, or network pause names its bucket, and the others none")
        if not self.reason:
            raise ValueError("reason must be a non-empty string")

    def record(self) -> dict[str, object]:
        return {
            "at": self.at.isoformat(),
            "event": self.event,
            "cause": self.cause,
            "bucket": None if self.bucket is None else self.bucket.name,
            "reason": self.reason,
        }

    def holds(self, owner: str | None) -> bool:
        """S-115-10: whether the pause holds a gate whose repo's owner is owner: a disk pause, or
        a github_limit pause of the host bucket or of an App bucket on that owner"""
        if self.bucket is None or self.bucket == HOST:
            return True
        return owner is not None and self.bucket.owner == owner.lower()

    def what(self) -> str:
        """`github_limit on host`, `disk`"""
        return self.cause if self.bucket is None else f"{self.cause} on {self.bucket}"

    def line(self) -> str:
        """`03:25 PAUSE start github_limit on host: ...`, in UTC (S-115-11, S-138-9)"""
        return f"{utc(self.at)} PAUSE {self.event} {self.what()}: {self.reason}"


@dataclass(frozen=True, slots=True)
class PauseSpan:
    """A journalled pause from its start to its lift, None while it holds"""

    start: PauseLine
    lift: PauseLine | None

    @property
    def end(self) -> dt.datetime | None:
        return None if self.lift is None else self.lift.at


def pause_spans(lines: Sequence[PauseLine]) -> list[PauseSpan]:
    """Each start paired with the next lift of its cause and bucket. A second start of one still
    held is the same pause; a lift with no start in the journal ends a pause that started before
    the journal, which spec 115 leaves out (Out of scope). So is a hooks_failed start with no
    lift: no gate lifts one since #3739, so it would read as held for ever"""
    open_: dict[tuple[str, Bucket | None], PauseLine] = {}
    found: list[PauseSpan] = []
    for line in sorted(lines, key=lambda p: p.at):
        key = (line.cause, line.bucket)
        if line.event == "start":
            open_.setdefault(key, line)
            continue
        start = open_.pop(key, None)
        if start is not None:
            found.append(PauseSpan(start, line))
    found.extend(PauseSpan(start, None) for start in open_.values() if start.cause != RETIRED)
    return sorted(found, key=lambda s: s.start.at)


def held_pauses(
    lines: Sequence[PauseLine], owner: str | None, since: dt.datetime, until: dt.datetime | None = None
) -> list[PauseLine]:
    """The journalled pause lines from since on, and before until when given, that hold a gate
    whose repo's owner is owner (S-115-10, S-115-11), in time order"""
    return sorted((p for p in lines if within(p.at, since, until) and p.holds(owner)), key=lambda p: p.at)
