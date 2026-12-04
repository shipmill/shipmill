"""Spec 117: the names of the state labels, and the gate's reconcile of them.

A tick with `[agents] state_labels = true` sets state labels after its decision, as `shipmill
labels --item` does, on the open items its change check read as updated and on no other: a
label write moves an item's `updatedAt`, which is how the gate knows somebody wrote on an item
(D-87, D-111). It leaves out the subjects the tick handed to a session, and each item whose
`updatedAt` is the one its own last write left there. `labels.json` in the gate's state
directory holds the last run and those writes; it decides only whether the reconcile reads
again for an item, and no hand, wake or clock reads it. As the prune (D-56), a failure is one
line and changes nothing else in the tick.

The gate and the walk both read this module, so it imports neither.
"""

import datetime as dt
import json
import os
from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import dataclass, replace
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
    line (None when it worked), and the `updatedAt` its own last write left on each item the
    change check still lists (S-117-18)"""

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

    def set(self, numbers: Sequence[int]) -> tuple[int, ...]:
        """Set these items' state labels as `shipmill labels --item` does, an item no longer
        open left out, and return the items it wrote on"""

    def updated(self, numbers: Sequence[int]) -> Mapping[int, dt.datetime]:
        """S-117-18: each item's `updatedAt` on GitHub, in one query"""


def due(
    listed: Mapping[int, dt.datetime], handed: Collection[int], written: Mapping[int, dt.datetime]
) -> tuple[int, ...]:
    """S-117-16, S-117-18, S-117-21: the items a tick's reconcile sets, ascending: those its
    change check listed as updated, less the subjects the tick handed to a session and each
    item whose `updatedAt`, as the change check read it, is the one the reconcile's own last
    write left"""
    return tuple(n for n in sorted(listed) if n not in handed and written.get(n) != listed[n])


@dataclass(frozen=True, slots=True)
class Run:
    """What a tick's reconcile did: the items it set, how many it wrote on, and its error's
    first line when it failed with a shipmill error, which leaves the tick as it would be
    without it"""

    items: tuple[int, ...] = ()
    changed: int = 0
    error: str | None = None


def error_line(exc: ReleaseError) -> str:
    lines = str(exc).strip().splitlines()
    return lines[0] if lines else type(exc).__name__


def step(
    path: Path,
    listed: Mapping[int, dt.datetime] | None,
    handed: Collection[int],
    labeller: Labeller | None,
    enabled: Callable[[], bool],
    now: dt.datetime,
    dry_run: bool,
) -> Run | None:
    """Spec 117, after the tick's decision: set the state labels of the items due (`due`) and
    record the `updatedAt` each write left. listed: the items the tick's change check read as
    updated, each with its `updatedAt`; None on a tick that ran no change check, which
    reconciles nothing and leaves labels.json as it is, as a dry run does and a tick without
    the key, enabled() read only when the change check ran (S-117-16). With no item due it
    reads nothing from GitHub. `written` keeps only the entries of the items listed. A shipmill
    error, the labeller's or one reading labels.json or the key, is the run's error; one before
    any call leaves labels.json for a person to read"""
    if labeller is None or listed is None or dry_run:
        return None
    try:
        if not enabled():
            return None
        last = load(path)
    except ReleaseError as exc:
        return Run(error=error_line(exc))
    kept = {} if last is None else {n: at for n, at in last.written.items() if n in listed}
    numbers = due(listed, handed, kept)
    if not numbers:
        if last is not None and kept != last.written:
            save(path, replace(last, written=kept))
        return Run()
    try:
        wrote = labeller.set(numbers)
        stamps = labeller.updated(wrote) if wrote else {}
    except ReleaseError as exc:
        error = error_line(exc)
        save(path, Record(now, 0, error, kept))
        return Run(numbers, 0, error)
    # an item gone between its write and the read has no entry: it is no longer open
    save(path, Record(now, len(wrote), None, kept | {n: stamps[n] for n in wrote if n in stamps}))
    return Run(numbers, len(wrote))
