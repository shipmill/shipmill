"""Spec 117: the names of the state labels, and the gate's reconcile of them (spec 123).

A tick with `[agents] state_labels = true` sets every open item's state labels after its
decision on a sweep tick alone, once per `sweep_hours`, as `shipmill labels` does (S-123-8):
the full read is the reconciliation of what the writers left on GitHub, and `changed` counts
what it corrected. `labels.json` in the gate's state directory holds the last run and the
`updatedAt` its own writes left, which the walk's list read leaves out of an item's being due
(S-123-4). As the prune (D-56), a failure is one line and changes nothing else in the tick.

The gate and the walk both read this module, so it imports neither.
"""

import datetime as dt
import json
import os
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from shipmill.errors import ReleaseError

HOLDER, STEP, ZONE = "holder:", "step:", "zone:"
PREFIXES = (HOLDER, STEP, ZONE)  # S-117-7: a label whose name starts with one is a state label
LABELS = "labels.json"  # in the gate's state directory: the last reconcile and its own writes
KEYS = frozenset({"at", "changed", "error", "written"})


def is_state(name: str) -> bool:
    """S-117-7: a label of the three groups, the only ones shipmill adds or removes as state"""
    return name.startswith(PREFIXES)


@dataclass(frozen=True, slots=True)
class Record:
    """labels.json: when the last reconcile ran, how many items it wrote on, its error's first
    line (None when it worked), and the `updatedAt` its own writes left on each item (S-123-8)"""

    at: dt.datetime
    changed: int
    error: str | None
    written: Mapping[int, dt.datetime]

    def __post_init__(self) -> None:
        if self.changed < 0:
            raise ValueError("changed must not be negative")

    def record(self) -> dict[str, object]:
        return {
            "at": self.at.isoformat(),
            "changed": self.changed,
            "error": self.error,
            "written": {str(n): self.written[n].isoformat() for n in sorted(self.written)},
        }


def _moment(value: object, what: str) -> dt.datetime:
    if not isinstance(value, str):
        raise ValueError(f"{what} must be a timestamp string")
    found = dt.datetime.fromisoformat(value)
    if found.tzinfo is None:
        raise ValueError(f"{what} has no time zone")
    return found


def load(path: Path) -> Record | None:
    """labels.json; None before a reconcile wrote one. A malformed file fails"""
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict) or set(data) != KEYS:
            raise ValueError(f"expected exactly {', '.join(sorted(KEYS))}")
        changed, error, written = data["changed"], data["error"], data["written"]
        if not isinstance(changed, int) or isinstance(changed, bool):
            raise ValueError("changed must be an integer")
        if error is not None and not isinstance(error, str):
            raise ValueError("error must be a string or null")
        if not isinstance(written, dict) or not all(n.isascii() and n.isdigit() and int(n) > 0 for n in written):
            raise ValueError("written must map item numbers to their updatedAt")
        stamps = {int(n): _moment(at, f"written's #{n}") for n, at in written.items()}
        return Record(_moment(data["at"], "at"), changed, error, stamps)
    except ValueError as exc:  # json.JSONDecodeError is one
        raise ReleaseError(f"{path} is malformed ({exc}); delete it to start over", f"rm {path}") from None


def save(path: Path, record: Record) -> None:
    """Written to a temporary file and moved into place, so a tick never leaves half a file"""
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(f".{path.name}.tmp")
    temp.write_text(json.dumps(record.record(), indent=2) + "\n", encoding="utf-8")
    os.replace(temp, path)


class Labeller(Protocol):
    """The reconcile's GitHub calls, its reads at the budget's `report` priority (S-117-17)"""

    def set(self) -> tuple[int, ...]:
        """S-123-8: set every open item's state labels as `shipmill labels` does, and return
        the items it wrote on"""

    def updated(self, numbers: Sequence[int]) -> Mapping[int, dt.datetime]:
        """Each item's `updatedAt` on GitHub, in one query"""


@dataclass(frozen=True, slots=True)
class Run:
    """What a tick's reconcile did: the items it wrote on, how many, and its error's first line
    when it failed with a shipmill error, which leaves the tick as it would be without it"""

    items: tuple[int, ...] = ()
    changed: int = 0
    error: str | None = None


def error_line(exc: ReleaseError) -> str:
    lines = str(exc).strip().splitlines()
    return lines[0] if lines else type(exc).__name__


def written(path: Path) -> Mapping[int, dt.datetime]:
    """S-123-4: the updatedAt the last reconcile's own writes left, which the list read leaves
    out of an item's being due; none before a reconcile wrote labels.json"""
    found = load(path)
    return {} if found is None else found.written


def record_run(path: Path, now: dt.datetime, wrote: Sequence[int], stamps: Mapping[int, dt.datetime]) -> Record:
    """#2327: `shipmill labels` run by hand records its writes as a reconcile does, so the walk
    (S-123-4) and the watch's idle reading leave out the `updatedAt` each left: the run's time,
    how many items it wrote on, and their stamps added to those already recorded, since a run
    with --item writes only some items. An item gone before the read has no stamp. A malformed
    labels.json fails, naming its path"""
    found = load(path)
    kept = {} if found is None else dict(found.written)
    record = Record(now, len(wrote), None, {**kept, **{n: stamps[n] for n in wrote if n in stamps}})
    save(path, record)
    return record


def step(
    path: Path,
    sweeping: bool,
    labeller: Labeller | None,
    enabled: Callable[[], bool],
    now: dt.datetime,
    dry_run: bool,
) -> Run | None:
    """Spec 123, after the tick's decision: on a sweep tick, set every open item's state labels
    and record in labels.json how many it corrected and the `updatedAt` each write left, which
    replaces the last run's (S-123-8). A tick that doesn't sweep, a dry run, and a tick without
    the key reconcile nothing and leave labels.json as it is, enabled() read only on a sweep
    tick. A shipmill error, the labeller's or one reading the key, is the run's error, recorded
    with no writes; a malformed labels.json is replaced"""
    if labeller is None or not sweeping or dry_run:
        return None
    try:
        if not enabled():
            return None
    except ReleaseError as exc:
        return Run(error=error_line(exc))
    try:
        wrote = labeller.set()
        stamps = labeller.updated(wrote) if wrote else {}
    except ReleaseError as exc:
        error = error_line(exc)
        save(path, Record(now, 0, error, {}))
        return Run((), 0, error)
    # an item gone between its write and the read has no entry: it is no longer open
    save(path, Record(now, len(wrote), None, {n: stamps[n] for n in wrote if n in stamps}))
    return Run(wrote, len(wrote))
