"""Spec 169 section 6: a candidate's start record (S-130-11), as the triage read and `state watch`
print it and the start predicate reads it: the state the issue reads without its holds, and each
hold. Lifted from `start.py`, which imports each name back, so the watch's row carries it with no
import of the predicate.
"""

import datetime as dt
from dataclasses import dataclass
from enum import StrEnum

from shipmill.domain.errors import ShipmillError
from shipmill.domain.grammar import HOLD_ITEM, HOLD_PULL, START_NUMBER


class Kind(StrEnum):
    """A start record's hold kind, as triage_state.py --json gives it (S-130-11)"""

    BLOCKER = "blocker"
    SPEC = "spec"
    REVERT = "revert"
    VETO = "veto"
    FOUND = "found"  # spec 165: a self-found issue's hold on itself, until the maintainer's +1 (S-165-6)


class HoldState(StrEnum):
    """The state of the item a hold is on (S-130-11)"""

    OPEN = "open"
    CLOSED = "closed"
    MERGED = "merged"


UNHELD = frozenset({"NEEDS_PR", "UNBLOCKED"})  # the states a candidate reads without its holds


@dataclass(frozen=True, slots=True)
class Hold:
    """One hold of a start record: its kind, the item it is on as owner/repo#N, that item's
    state, the veto window's end and the vetoing login (veto only), and the stack base's pull
    request number (a blocker only)"""

    kind: Kind
    on: str
    state: HoldState
    until: dt.datetime | None = None
    vetoed: str | None = None
    pr: int | None = None

    def __post_init__(self) -> None:
        if HOLD_ITEM.fullmatch(self.on) is None:
            raise ValueError(f"a hold is on an owner/repo#N, not {self.on!r}")
        if self.until is not None and self.until.tzinfo is None:
            raise ValueError(f"a hold's until needs a time zone, got {self.until.isoformat()}")

    @property
    def repo(self) -> str:
        return self.on.rsplit("#", 1)[0]

    @property
    def number(self) -> int:
        return int(self.on.rsplit("#", 1)[1])


@dataclass(frozen=True, slots=True)
class Start:
    """A candidate's start record (S-130-11): the state it reads without its holds, and each hold"""

    unheld: str
    holds: tuple[Hold, ...] = ()

    def __post_init__(self) -> None:
        if self.unheld not in UNHELD:
            raise ValueError(f"a start record's unheld is NEEDS_PR or UNBLOCKED, not {self.unheld!r}")


def refused(number: str, found: object, why: str) -> ShipmillError:
    return ShipmillError(f"watch_state.py's start record of #{number} is {str(found)[:200]}: {why}")


def moment(value: object, number: str) -> dt.datetime | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise refused(number, value, "a hold's until must be a UTC time or null")
    try:
        found = dt.datetime.fromisoformat(value)
    except ValueError:
        raise refused(number, value, "a hold's until must be a UTC time or null") from None
    if found.tzinfo is None:
        raise refused(number, value, "a hold's until has no time zone")
    return found


def hold_of(number: str, found: object) -> Hold:
    """One hold as watch_state.py --json prints it; any other shape is refused"""
    if not isinstance(found, dict) or set(found) != {"kind", "on", "state", "until", "vetoed", "pr"}:
        raise refused(number, found, "a hold needs exactly kind, on, state, until, vetoed, and pr")
    kind, on, state, vetoed, pr = (found[k] for k in ("kind", "on", "state", "vetoed", "pr"))
    if not isinstance(kind, str) or not isinstance(state, str) or kind not in set(Kind) or state not in set(HoldState):
        raise refused(number, found, "a hold's kind or state is unknown")
    if not isinstance(on, str) or HOLD_ITEM.fullmatch(on) is None:
        raise refused(number, found, "a hold is on an owner/repo#N")
    if vetoed is not None and (not isinstance(vetoed, str) or not vetoed):
        raise refused(number, found, "a hold's vetoed must be a login or null")
    if pr is not None and (not isinstance(pr, str) or HOLD_PULL.fullmatch(pr) is None):
        raise refused(number, found, "a hold's pr must be #P or null")
    return Hold(
        Kind(kind), on, HoldState(state), moment(found["until"], number), vetoed, None if pr is None else int(pr[1:])
    )


def hold_json(hold: Hold) -> dict[str, object]:
    """One hold as watch_state.py --json prints it"""
    until = None if hold.until is None else hold.until.astimezone(dt.UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    pr = None if hold.pr is None else f"#{hold.pr}"
    return {
        "kind": hold.kind.value,
        "on": hold.on,
        "state": hold.state.value,
        "until": until,
        "vetoed": hold.vetoed,
        "pr": pr,
    }


def start_json(records: tuple[tuple[int, Start], ...]) -> dict[str, object]:
    """A row's start records as watch_state.py --json prints them (S-130-11)"""
    return {str(n): {"unheld": r.unheld, "holds": [hold_json(h) for h in r.holds]} for n, r in records}


def parse_start(found: object) -> tuple[tuple[int, Start], ...]:
    """A row's start records (S-130-11): an object mapping each candidate's number, as a string,
    to {unheld, holds}; anything else is refused, never guessed"""
    if not isinstance(found, dict):
        raise ShipmillError(f"watch_state.py's start is {str(found)[:200]}, not an object of numbers to records")
    records = []
    for key, value in found.items():
        if not isinstance(key, str) or START_NUMBER.fullmatch(key) is None:
            raise ShipmillError(f"watch_state.py's start names {str(key)[:50]!r}, not an issue number")
        if not isinstance(value, dict) or set(value) != {"unheld", "holds"} or not isinstance(value["holds"], list):
            raise refused(key, value, "a record needs exactly unheld and holds")
        if not isinstance(value["unheld"], str) or value["unheld"] not in UNHELD:
            raise refused(key, value, "unheld must be NEEDS_PR or UNBLOCKED")
        records.append((int(key), Start(value["unheld"], tuple(hold_of(key, h) for h in value["holds"]))))
    return tuple(records)  # in the order printed, so the snapshot prints them back as they were
