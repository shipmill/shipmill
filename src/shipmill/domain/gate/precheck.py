"""A tick's pre-check (spec 103, Part 1; specs 138 and 173): what it reads and keeps, and why a change check
runs. GitHub is read in `forge.precheck`, `precheck.json` in `store.precheck`, and the decision is
`reconcile.precheck`'s. Lifted from `scripts/precheck.py` and `gate.py` (spec 173, slice 12)"""

import datetime as dt
import hashlib
import json
from collections.abc import Callable, Sequence
from dataclasses import dataclass

from shipmill.domain.gate.gate_records import InFlight

HEAD_READ = "/git/ref/heads/"
LATEST = "releases/latest"
# #2483: the change check runs at least this often only while the last one found a wait on
# another repo's item, whose close no pre-check read sees (D-135); every other gate's floor is the sweep
OUTSIDE_FLOOR = dt.timedelta(minutes=60)
# #2484: why a change check ran, as precheck.why and the decision line's `; checked:` name each
WHY_MOVED = "moved"  # a pre-check read moved
WHY_NO_PRECHECK = "no precheck.json"  # the first tick, or one after precheck.json was deleted
WHY_NEVER_CHECKED = "no change check yet"  # precheck.json kept, no change check went through since
WHY_OUTSIDE = "outside wait"  # 60 minutes since the last one found a wait on another repo's item (#2483)
WHY_NO_CURSOR = "no cursor.json"
WHY_CLAIM = "claim lapsed"  # S-102-7
WHY_RETRY = "retry_hours"  # a hand past retry_hours
WHY_IDLE = "idle_days"  # an idle hand due after idle_days (S-092-5)
WHY_SESSION = "session ended"  # the last session ended dead, its hand still held
WHY_SWEEP = "sweep due"
WHY_VERSION = "new version"  # D-171: the upgrade proposal or permission notice last ran at another version
WHY_WINDOW = "land window"  # a pull request queued for an open land window (spec 056)
WHY_WALK, WHY_SWEEP_NOW = "--walk", "--sweep"

type Answered = tuple[int, str | None, str]
"""An answer of GitHub's REST API: its HTTP status, 0 for no answer, its ETag or None, and its body"""

type Transport = Callable[[str, str | None], Answered]
"""One read, by its path and the ETag kept or None"""


def digest_of(value: object) -> str:
    """The digest kept of a read's fields that matter; of a head's sha alone, the head read's (D-158)"""
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode("utf-8")).hexdigest()[:16]


@dataclass(frozen=True, slots=True)
class KeptRead:
    """One pre-check read as precheck.json keeps it: its path, ETag, and digest"""

    path: str
    etag: str | None
    digest: str | None

    def record(self) -> dict[str, str | None]:
        return {"path": self.path, "etag": self.etag, "digest": self.digest}


@dataclass(frozen=True, slots=True)
class Read:
    """One read's outcome: what to keep, whether it moved, answered 304, or failed"""

    kept: KeptRead
    moved: bool
    not_modified: bool
    failed: bool


@dataclass(frozen=True, slots=True)
class PrecheckReads:
    """The pre-check's reads: what to keep, the paths that moved (a failed read is one, S-103-3), how many
    answered 304, and the head read's digest, None when it or the release read failed or moved (D-158)"""

    reads: tuple[KeptRead, ...]
    moved: tuple[str, ...]
    not_modified: int
    head: str | None = None

    @classmethod
    def of(cls, found: Sequence[Read]) -> PrecheckReads:
        moved = tuple(r.kept.path for r in found if r.moved)
        return cls(tuple(r.kept for r in found), moved, sum(r.not_modified for r in found), current_head(found))


def current_head(found: Sequence[Read]) -> str | None:
    """D-158: the head read's digest, when it answered and the release read neither failed nor
    moved, so the tags a fetch brings didn't move either; else None, and the tick fetches"""
    head = next((r for r in found if HEAD_READ in r.kept.path), None)
    release = next((r for r in found if r.kept.path.endswith(f"/{LATEST}")), None)
    if head is None or release is None or head.failed or release.failed or release.moved:
        return None
    return head.kept.digest


@dataclass(frozen=True, slots=True)
class Prechecks:
    """precheck.json (spec 103): each read, when the change check last ran (checked), the hold
    the last hold read found, what was in flight at the last change check, the default branch
    it read, and whether the last change check found an open pull request's dependency or
    an idle hand's waits naming another repo's item (outside, #2483: true in a file written
    before it, so the 60-minute floor holds until a change check records it). The reads are
    those the last change check that went through started from, so a move it didn't settle is
    read again (S-138-13). A file written before spec 138 may also hold tried, pending and
    writer, which load ignores and the next save drops (S-138-14). A cache of the forge (N-2):
    without it every read is a move and the change check runs"""

    reads: tuple[KeptRead, ...] = ()
    checked: dt.datetime | None = None
    hold: tuple[str, ...] = ()  # the open shipmill-hold issues, as '#N title'
    flight: InFlight | None = None
    default: str | None = None
    outside: bool = True


def kept_read(value: object) -> KeptRead:
    """One read as `KeptRead.record` writes it; ValueError for any other shape"""
    if not isinstance(value, dict) or set(value) != {"path", "etag", "digest"}:
        raise ValueError("each read needs exactly path, etag, and digest")
    path, etag, digest = value["path"], value["etag"], value["digest"]
    if not isinstance(path, str):
        raise ValueError("reads.path must be a string")
    if etag is not None and not isinstance(etag, str):
        raise ValueError("reads.etag must be a string")
    if digest is not None and not isinstance(digest, str):
        raise ValueError("reads.digest must be a string")
    return KeptRead(path, etag, digest)


def kept_reads(value: object) -> tuple[KeptRead, ...]:
    """Every read kept, in order; ValueError for any other shape"""
    if not isinstance(value, list):
        raise ValueError("reads must be a list")
    return tuple(kept_read(entry) for entry in value)
