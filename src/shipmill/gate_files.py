"""The gate's state files a reader of the gate's own record needs, read without GitHub (#3178).

handed.json's hands and the reader of its file, and tick.json's name, required keys and the
reader of the keys `items show` shows (when the tick ran and its item records). The walk keeps
`Handed`, whose methods judge the walk's items, and the gate keeps `load_tick`, which builds the
tick's whole record; both read through this module, so `items show` reads the same files
without importing the gate or the walk, and with them GitHub's clients.
"""

import datetime as dt
import enum
import json
import re
from collections.abc import Mapping
from dataclasses import dataclass, replace
from pathlib import Path

from shipmill.errors import ReleaseError
from shipmill.model import ItemRef

HANDED = "handed.json"  # each handed item's fingerprint, its session, and when
TICK = "tick.json"  # the last real tick's decision or error, its fix, and its run of failing ticks (spec 048)
TICK_KEYS = {"at", "action", "reason", "fix", "failing", "running", "in_flight"}
ITEMS = "items"  # tick.json's key beside not_taken (S-149-10)
NEXT = "next"  # the listing's --json and a walking tick's tick.json key (S-149-9)
SUBJECT_KEY = re.compile(r"[A-Z][A-Z_]*(?: [A-Z][A-Z_]*)? #\d+")  # a subject's hand, `<kind> #<N>`


def moment(value: object, what: str) -> dt.datetime:
    if not isinstance(value, str):
        raise ValueError(f"{what} must be a timestamp string")
    found = dt.datetime.fromisoformat(value)
    if found.tzinfo is None:
        raise ValueError(f"{what} has no time zone")
    return found


def malformed(path: Path, exc: Exception) -> ReleaseError:
    """A state file the gate can't read; its fix, deleting it, goes in tick.json (spec 048)"""
    return ReleaseError(f"{path} is malformed ({exc}); delete it to start over", f"rm {path}")


# -- handed.json's hands ----------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Head:
    """A pull request's head SHA and its check rollup state (None: no checks), as the change
    check read it"""

    sha: str
    rollup: str | None


class End(enum.StrEnum):
    """How a handed session ended, read from its stream-json log once it is gone (spec 089,
    D-100): ok, its last `result` has is_error false; limit, a usage limit stopped it; auth, its
    credential was refused; error, anything else. Spec 095 (D-112) reads an ok one's failed tool
    calls first: github_limit, GitHub's rate limit stopped them; disk, the disk was full. A denied
    tool call is no end (D-113), save no_github: the log holds a GitHub call, each answered one
    failed and none reading GitHub's rate limit, read after github_limit and before disk
    (S-095-9, D-147). #2493: network, a session whose result is an error, or that has none,
    with a network failure in a failed git, gh, or shipmill call of its tail, or in Claude Code's
    own error (D-183); one whose result is ok retried it, and reads ok"""

    OK = "ok"
    LIMIT = "limit"
    AUTH = "auth"
    ERROR = "error"
    GITHUB_LIMIT = "github_limit"
    DISK = "disk"
    NO_GITHUB = "no_github"
    NETWORK = "network"


# spec 089 (S-089-11): an item whose session ended error is handed again after these delays, one
# per error end in a row on it; the end after the last holds it for retry_hours, as DEAD_STREAK
BACKOFF = (dt.timedelta(minutes=15), dt.timedelta(hours=1), dt.timedelta(hours=4))


WAITED_REPO = r"[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?/[A-Za-z0-9._-]+"  # owner/name, safe inside a query
# a waited item as handed.json's waits names it; S-153-8: the walk's boundary, stricter than
# model.REF, so it keeps refusing what it refused, and the item it names is a model.ItemRef
WAITED = re.compile(rf"({WAITED_REPO})#([1-9]\d*)")


@dataclass(frozen=True, slots=True)
class WaitedItem:
    """What GitHub says of a waited item: when it was last updated, whether it is closed, and,
    for a closed one, when it closed (S-137-6; a merged pull request's closedAt is its merge),
    None for an open one"""

    updated: dt.datetime
    closed: bool
    closed_at: dt.datetime | None = None

    def __post_init__(self) -> None:
        if self.closed_at is not None and not self.closed:
            raise ValueError(f"an open waited item has no closedAt, got {self.closed_at.isoformat()}")


@dataclass(frozen=True, slots=True)
class Hand:
    """One hand in handed.json: the session it went to, and when; for a pull request subject
    the head it had then (spec 061); idle once a walk past retry_hours found nothing changed on
    its subject since; ended, how its session ended, None while it runs (spec 089); errors, the
    error ends in a row on its key, carried to the hand that replaces it, and until, when an
    error end's backoff hands it again, in place of retry_hours (S-089-11); waits, on an idle
    hand alone, the item its subject's newest waits-on marker by the bot named when the walk
    marked it idle (spec 092); wake, the hand of a subject handed once more because its idle
    hand was due (S-092-5), which is never due again, idle or not (S-092-7)"""

    session: str
    at: dt.datetime
    head: Head | None = None
    idle: bool = False
    ended: End | None = None
    errors: int = 0
    until: dt.datetime | None = None
    waits: ItemRef | None = None
    wake: bool = False

    def __post_init__(self) -> None:
        if isinstance(self.errors, bool) or not isinstance(self.errors, int) or self.errors < 0:
            raise ValueError(f"errors must be a count, got {self.errors!r}")
        if self.until is not None and (self.ended is not End.ERROR or self.errors < 1):
            raise ValueError("only a hand whose session ended error is held until a time")
        if self.waits is not None and not self.idle:
            raise ValueError("only an idle hand waits on an item")

    def due(self, now: dt.datetime, idle_days: int, read: Mapping[ItemRef, WaitedItem]) -> bool:
        """Spec 092 (S-092-6): an idle hand idle_days (not 0) or more old, save one whose waits
        names an item not read as closed (open, or unread), which waits on that item instead,
        whatever its age; one whose waits names a closed item is due as one without waits. A
        hand with wake is never due: a subject is handed on time once per idle stretch (S-092-7)"""
        if not self.idle or self.wake or idle_days == 0:
            return False
        if self.waits is not None and ((item := read.get(self.waits)) is None or not item.closed):
            return False
        return now - self.at >= dt.timedelta(days=idle_days)

    def record(self) -> dict[str, object]:
        found: dict[str, object] = {"session": self.session, "at": self.at.isoformat()}
        if self.head is not None:
            found |= {"head": self.head.sha, "rollup": self.head.rollup}
        found |= {"idle": True} if self.idle else {}
        found |= {} if self.waits is None else {"waits": str(self.waits)}
        found |= {"wake": WAKE} if self.wake else {}
        found |= {} if self.ended is None else {"ended": self.ended.value}
        found |= {"errors": self.errors} if self.errors else {}
        return found | ({} if self.until is None else {"until": self.until.isoformat()})

    def within(self, now: dt.datetime, retry: dt.timedelta) -> bool:
        """The hand still holds its key: until its backoff's until, else retry_hours after at"""
        return now < self.retried(retry)

    def retried(self, retry: dt.timedelta) -> dt.datetime:
        """When its key is handed again: its backoff's until, else retry_hours after at"""
        return self.until if self.until is not None else self.at + retry

    def backed_off(self, died: dt.datetime, retry: dt.timedelta) -> Hand:
        """Its session ended error at died (S-089-11): one more in the run, held for the next
        delay of BACKOFF after the death, or for retry_hours once the run is past it"""
        errors = self.errors + 1
        delay = BACKOFF[errors - 1] if errors <= len(BACKOFF) else retry
        return replace(self, errors=errors, until=died + delay, idle=False, waits=None)


HAND_KEYS = frozenset({"session", "at"})
HAND_EXTRA = frozenset({"idle", "waits", "wake", "ended", "errors", "until"})
WAKE = "idle"  # a hand's wake in handed.json: why the gate handed its subject on time (spec 092)
PULL_KEYS = frozenset({"head", "rollup"})
ENDS = ", ".join(e.value for e in End)


def hand_of(key: str, entry: object) -> Hand:
    """One hand as handed.json holds it; one without ended, as written before spec 089 or
    while its session runs, loads with ended None (S-089-2)"""
    if not isinstance(entry, dict) or not HAND_KEYS <= set(entry) <= HAND_KEYS | PULL_KEYS | HAND_EXTRA:
        raise ValueError(
            f"{key}: expected session and at, head and rollup or neither,"
            " and idle, waits, wake, ended, errors, until or not"
        )
    if not isinstance(entry["session"], str) or not entry["session"]:
        raise ValueError(f"{key}: session must be a non-empty string")
    head = None
    if set(entry) & PULL_KEYS:
        sha, state = entry.get("head"), entry.get("rollup")
        if not set(entry) >= PULL_KEYS or not isinstance(sha, str) or not sha:
            raise ValueError(f"{key}: a pull request's hand needs a head SHA and its rollup")
        if state is not None and not isinstance(state, str):
            raise ValueError(f"{key}: rollup must be a string or null")
        head = Head(sha, state)
    idle = entry.get("idle", False)
    if not isinstance(idle, bool):
        raise ValueError(f"{key}: idle must be true or false")
    if idle and SUBJECT_KEY.fullmatch(key) is None:
        raise ValueError(f"{key}: only a subject's hand is idle")
    waits = None
    if "waits" in entry:  # spec 092 (S-092-2)
        named = entry["waits"]
        found = WAITED.fullmatch(named) if isinstance(named, str) else None
        if found is None:
            raise ValueError(f"{key}: waits must be <owner/repo>#<N>, got {named!r}")
        if not idle:
            raise ValueError(f"{key}: only an idle hand has waits")
        waits = ItemRef(found[1], int(found[2]))
    wake = "wake" in entry  # spec 092 (S-092-5)
    if wake and entry["wake"] != WAKE:
        raise ValueError(f"{key}: wake must be {WAKE!r}, got {entry['wake']!r}")
    if wake and SUBJECT_KEY.fullmatch(key) is None:
        raise ValueError(f"{key}: only a subject's hand has wake")
    ended = None
    if "ended" in entry:
        if not isinstance(entry["ended"], str) or entry["ended"] not in End:
            raise ValueError(f"{key}: ended must be one of {ENDS}, got {entry['ended']!r}")
        ended = End(entry["ended"])
    errors = entry.get("errors", 0)
    if isinstance(errors, bool) or not isinstance(errors, int) or errors < 1 and "errors" in entry:
        raise ValueError(f"{key}: errors must be a positive count, got {errors!r}")
    until = moment(entry["until"], f"{key}.until") if "until" in entry else None
    if until is not None and (ended is not End.ERROR or errors < 1):
        raise ValueError(f"{key}: only a hand whose session ended error, with errors, has until")
    return Hand(entry["session"], moment(entry["at"], f"{key}.at"), head, idle, ended, errors, until, waits, wake)


def load_hands(path: Path) -> dict[str, Hand]:
    """handed.json's hands by key (`walk.Handed` holds them); none before the gate handed any.
    A malformed file fails, as the gate's other state files do"""
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise ValueError("expected a JSON object")
        return {key: hand_of(key, entry) for key, entry in data.items()}
    except ValueError as exc:
        raise malformed(path, exc) from None


# -- tick.json, as `items show` reads it --------------------------------------------------------


def items_of(data: Mapping[str, object]) -> Mapping[str, object] | None:
    """S-149-10: tick.json's items and next as a tick wrote them, None without items or when a
    later or earlier release wrote them in another form: nothing reads them back to decide
    anything, so they never fail a later tick (D-164)"""
    found = data.get(ITEMS)
    if not isinstance(found, list) or not all(isinstance(r, dict) for r in found):
        return None
    after = data.get(NEXT)
    return {ITEMS: found} | ({NEXT: after} if isinstance(after, dict) else {})


@dataclass(frozen=True, slots=True)
class TickSeen:
    """tick.json's keys `items show` shows (S-158-8): when the tick started and its item
    records, as `gate.TickRecord` holds them"""

    at: dt.datetime
    items: Mapping[str, object] | None


def load_tick_seen(path: Path) -> TickSeen | None:
    """tick.json's start and item records; None before a real tick wrote one. A file that isn't
    a JSON object with the required keys, or whose `at` isn't a time with its zone, fails as
    `gate.load_tick` fails it; the keys this doesn't read are `gate.load_tick`'s to check"""
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict) or not set(data) >= TICK_KEYS:
            raise ValueError(f"expected an object with {', '.join(sorted(TICK_KEYS))}")
        return TickSeen(moment(data["at"], "at"), items_of(data))
    except ValueError as exc:  # json.JSONDecodeError is one
        raise malformed(path, exc) from None
