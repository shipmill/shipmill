"""Spec 173, slice 9: the types of the files a gate's walk leaves for the next tick, each a cache in its
state folder: `cursor.json` (`Cursor`), `sweep-failed.json` (`SweepFailed`), `listed.json`
(`ListedMark`), `questions.json` (`Questions`), `held.json` (`StartHeld`), and what a tick reads of
`snapshot.json` for its items (`Snapshot`). Their names, keys, reading and writing are
`store.walk_records`' and `store.gate_snapshot`'s. Lifted from `walk.py`"""

import datetime as dt
import hashlib
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Any

from shipmill.domain.gate.gate_records import Backoff
from shipmill.domain.gate.sweep_writes import Notice, Proposals
from shipmill.domain.gate.watch_row import WatchRow
from shipmill.domain.items.clause import Clause

WAITING_TIER = 4  # the tier whose read holds the items waiting on a decision
CURSOR_OVERLAP = dt.timedelta(minutes=5)  # an update GitHub indexed late is seen next tick
HELD_TIER = 6  # S-130-14: the tier whose read writes or removes held.json


@dataclass(frozen=True, slots=True)
class Cursor:
    """cursor.json: the last walk's start less CURSOR_OVERLAP, the change check's signature, and
    whether the last tier 2 read printed a BASE_RED row, so the default branch's last reading
    wasn't GREEN (spec 079); None when unknown, as in a file written before it, which a tick
    reads as not GREEN: one base_red.py read more, never one missed. claims_until, the earliest
    until among the claims the walk read as taken by another holder (S-102-7), None when it read
    none: a tick at or after it is a change, so a lapsed claim's subject is handed then"""

    at: dt.datetime
    signature: str
    base_red: bool | None = None
    claims_until: dt.datetime | None = None

    def lapsed(self, now: dt.datetime) -> bool:
        """S-102-7: a claim the last walk read as taken has lapsed by now, a change"""
        return self.claims_until is not None and now >= self.claims_until


EPOCH = dt.datetime(1970, 1, 1, tzinfo=dt.UTC)


def phase_point(repo: str, now: dt.datetime, hours: int) -> dt.datetime:
    """Spec 112 (S-112-12): the repo's latest phase point at or before now: the Unix epoch plus
    the first 8 hex digits of the SHA-256 of owner/name, lowercased, modulo sweep_hours, plus a
    multiple of sweep_hours, so gates on one host sweep at times their repos' names set"""
    period = hours * 3600
    offset = int(hashlib.sha256(repo.lower().encode("utf-8")).hexdigest()[:8], 16) % period
    elapsed = (now - EPOCH) // dt.timedelta(seconds=1) - offset
    return EPOCH + dt.timedelta(seconds=offset + elapsed // period * period)


FIRST_WAIT = dt.timedelta(minutes=30)  # S-112-14: the wait after a second failed sweep in a row


@dataclass(frozen=True, slots=True)
class SweepFailed:
    """sweep-failed.json (spec 112): when the last failed sweep started, how many sweeps failed
    in a row, and its error's first line; sweep.json stays the last good sweep's"""

    at: dt.datetime
    count: int
    error: str

    def after(self, at: dt.datetime, error: str) -> SweepFailed:
        """The next failure in a row"""
        return SweepFailed(at, self.count + 1, error)

    def until(self, hours: int) -> dt.datetime:
        """S-112-14: at plus none after one failure, 30 minutes after two, then twice the last
        wait, at most sweep_hours"""
        wait = dt.timedelta(0) if self.count < 2 else FIRST_WAIT * 2 ** min(self.count - 2, 16)
        return self.at + min(wait, dt.timedelta(hours=hours))


def sweep_due(
    swept: dt.datetime | None, failed: SweepFailed | None, now: dt.datetime, hours: int, repo: str
) -> tuple[bool, Backoff | None]:
    """Spec 112: whether a sweep is due by the phase rule (S-112-12) and the back-off of a failed
    one (S-112-14), and the back-off when the rule holds but the wait hasn't passed. swept: when the last good
    sweep started, None before one"""
    if swept is not None and phase_point(repo, now, hours) <= swept:
        return False, None
    if failed is None:
        return True, None
    until = failed.until(hours)
    return (True, None) if now >= until else (False, Backoff(until, failed.count))


@dataclass(frozen=True, slots=True)
class ListedMark:
    """listed.json (S-123-6): at, the start, less CURSOR_OVERLAP, of the last walk that read
    tiers 4 and 6 and handed nothing from either; open, the numbers its list read open"""

    at: dt.datetime
    open: frozenset[int]


def counted(count: int, one: str, many: str) -> str:
    return f"1 {one}" if count == 1 else f"{count} {many}"


@dataclass(frozen=True, slots=True)
class Questions:
    """Spec 120: the [agents] questions limit a walk found reached: the limit, the items that
    wait on the maintainer's answer (the numbers of the NEEDS_DECISION rows), and the issues
    of the build work the walk held back for it; every number is one the gate parsed (D-16)"""

    limit: int
    waiting: tuple[int, ...]
    held: tuple[int, ...] = ()

    def __post_init__(self) -> None:
        if self.limit < 1 or len(self.waiting) < self.limit:
            raise ValueError(f"a questions limit of {self.limit} is not reached by {len(self.waiting)} waiting item(s)")

    @property
    def free(self) -> int:
        """How many answers bring the waiting items under the limit (S-120-4)"""
        return len(self.waiting) - self.limit + 1

    def line(self) -> str:
        """The part a decision line carries at the limit (S-120-4)"""
        held = f" on {' '.join(f'#{n}' for n in self.held)}" if self.held else ""
        waits = counted(len(self.waiting), "waits", "wait")
        frees = counted(self.free, "answer frees", "answers free")
        return (
            f"the questions limit holds build work{held}: {waits} on your answer, the limit is {self.limit}"
            f" ([agents] questions), {frees} it"
        )

    def prompt_line(self) -> str:
        """The line a session's prompt carries when the gate starts it at the limit (S-120-8)"""
        return (
            f"Questions limit: {counted(len(self.waiting), 'item waits', 'items wait')} on the maintainer's answer,"
            f" at the limit of {self.limit} ([agents] questions). Start no new build work in this session: dispatch no"
            " implementer and open no pull request for an issue that reads NEEDS_PR or UNBLOCKED, or that this"
            " session's triage gives an implement verdict; triage, take up answers, review, and land as usual."
        )

    def record(self) -> dict[str, object]:
        """`shipmill gate --json`'s questions, and questions.json's (S-120-6)"""
        return {"limit": self.limit, "waiting": list(self.waiting), "held": list(self.held), "free": self.free}


CLAUSE_ORDER = tuple(Clause)


def in_clause_order(found: Iterable[Clause]) -> tuple[Clause, ...]:
    """Each clause once, in the order the enum declares them (S-130-1)"""
    return tuple(sorted(set(found), key=CLAUSE_ORDER.index))


@dataclass(frozen=True, slots=True)
class StartHeld:
    """S-130-14: the candidates a walk's start predicate held, each once, by number, in walk
    order, with the clauses that hold it, each once, in clause order; every number is one the
    gate parsed and every clause an enum value (D-16). A cache, held.json, that decides no hand
    (D-87)"""

    held: tuple[tuple[int, tuple[Clause, ...]], ...]

    def __post_init__(self) -> None:
        numbers = [n for n, _ in self.held]
        if not self.held:
            raise ValueError("held names at least one candidate")
        if len(set(numbers)) != len(numbers):
            raise ValueError("held names each candidate once")
        for n, found in self.held:
            if isinstance(n, bool) or not isinstance(n, int) or n < 1:
                raise ValueError(f"a held candidate's number must be a positive whole number, not {n!r}")
            if not found or in_clause_order(found) != found:
                raise ValueError(f"#{n}'s clauses must be at least one, each once, in clause order")

    @classmethod
    def of(cls, found: Iterable[tuple[int, Iterable[Clause]]]) -> StartHeld | None:
        """The walk's held candidates, each with the clauses that hold it; None when the walk held none"""
        pairs = tuple((n, in_clause_order(c)) for n, c in found)
        return cls(pairs) if pairs else None

    def line(self) -> str:
        """What a decision line ends with: `start held: #12 (blocker), #15 (spec, wip)`"""
        named = ", ".join(f"#{n} ({', '.join(c.value for c in found)})" for n, found in self.held)
        return f"start held: {named}"

    def record(self) -> dict[str, list[str]]:
        """`shipmill gate --json`'s held, and held.json's: number strings to clause lists"""
        return {str(n): [c.value for c in found] for n, found in self.held}


@dataclass(frozen=True, slots=True)
class Snapshot:
    """S-149-10: what a tick reads from snapshot.json for its items: tier 6's triage_state.py
    readings of the open issues, by number, the flags they were read with, and when"""

    triage: Mapping[int, Mapping[str, Any]]
    flags: tuple[str, ...]
    at: str | None


@dataclass(frozen=True, slots=True)
class Swept:
    """sweep.json: when the last sweep started, its rows, the newest release tag the change
    check read then (kept for the file's form; D-69 retired the UNANNOUNCED it once covered),
    and what its config-upgrade proposal did (spec 047), None when it ran none, and its
    permission notice (spec 060), None when it ran none; a file written before spec 047 has no
    upgrades, one before spec 060 no permissions. claims: the line of its delete of the lapsed
    claims of closed items (S-102-18), None when it deleted none and none failed"""

    at: dt.datetime
    rows: tuple[WatchRow, ...]
    tag: str | None
    upgrades: Proposals | None = None
    permissions: Notice | None = None
    claims: str | None = None

    def due(self, now: dt.datetime, hours: int, repo: str) -> bool:
        """S-112-12: the repo's latest phase point at or before now is later than this sweep"""
        return phase_point(repo, now, hours) > self.at
