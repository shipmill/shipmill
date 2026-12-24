"""The closed weeks' measures a checkout keeps (spec 112), in `<git common dir>/shipmill/metrics`:
`{"key": {...}, "report": {...}}`, in a file named by the SHA-256 of its key, which holds the repo, the
window, what the count was asked with, and a digest of the code that works the numbers out. A file
that isn't one this module writes is refused, naming it"""

import datetime as dt
import hashlib
import json
import os
import tempfile
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from shipmill.domain.errors import ShipmillError
from shipmill.domain.grammar import RepoName
from shipmill.domain.measures.measured import Window
from shipmill.domain.measures.retro_weeks import WeekReport
from shipmill.domain.measures.weekly import Durations, Measure, Unit

FOLDER = "metrics"
"""In the checkout's state folder, beside the gate's records"""

CLOSED_AFTER = dt.timedelta(hours=1)
"""A window this long past its end is closed: GitHub indexes late"""

KEEP = dt.timedelta(days=60)
"""A kept window that ended longer ago is deleted"""

FIX = "delete it and gather again"
KEY_FIELDS = frozenset({"arguments", "end", "metrics", "repo", "start"})

type Key = dict[str, str | list[str]]


def iso(moment: dt.datetime) -> str:
    return moment.isoformat(timespec="seconds").replace("+00:00", "Z")


def key_name(key: Key) -> str:
    """The SHA-256 of the key's canonical JSON: the file's name"""
    canonical = json.dumps(key, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _moment(text: object) -> dt.datetime | None:
    """A time with its offset; None for anything else"""
    if not isinstance(text, str):
        return None
    try:
        found = dt.datetime.fromisoformat(text)
    except ValueError:
        return None
    return None if found.tzinfo is None else found


def _is_number(value: object) -> bool:
    return value is None or (isinstance(value, int | float) and not isinstance(value, bool))


def _measure(entry: object) -> Measure | None:
    """A kept measure; None for one this module didn't write"""
    if not isinstance(entry, dict) or not {"measure", "value", "unit", "text", "detail"} <= entry.keys():
        return None
    if not all(isinstance(entry[k], str) for k in ("measure", "unit", "text", "detail")):
        return None
    if entry["unit"] not in set(Unit) or not _is_number(entry["value"]):
        return None
    shared = (entry["measure"], entry["value"], Unit(entry["unit"]), entry["text"], entry["detail"])
    if "p90" not in entry:
        return Measure(*shared)
    if not _is_number(entry["p90"]) or not isinstance(entry.get("count"), int):
        return None
    return Durations(*shared, entry["p90"], entry["count"])


def _written(measure: Measure) -> dict[str, Any]:
    kept: dict[str, Any] = {
        "measure": measure.measure,
        "value": measure.value,
        "unit": measure.unit.value,
        "text": measure.text,
        "detail": measure.detail,
    }
    return {**kept, "p90": measure.p90, "count": measure.count} if isinstance(measure, Durations) else kept


@dataclass(frozen=True, slots=True)
class Kept:
    """A cache file whose key and window hold: its measures are as written, unchecked, since an
    earlier release wrote them in another shape and no window is served from its file"""

    path: Path
    window: Window
    measures: tuple[object, ...]

    def report(self) -> WeekReport:
        """The window's report; a measure this module doesn't write is refused naming the file"""
        whole = tuple(m for entry in self.measures if (m := _measure(entry)) is not None)
        if len(whole) != len(self.measures):
            raise _not_the_report(self.path)
        return WeekReport(self.window.start, self.window.end, whole)


def _not_the_report(path: Path) -> ShipmillError:
    return ShipmillError(f"{path}: its report is not script metrics' JSON for its key's window", FIX)


def read(path: Path) -> Kept:
    """A cache file as a gather writes it, of this release or an earlier one; anything else is
    refused naming the file"""
    try:
        found = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as broken:
        raise ShipmillError(f"{path}: not a metrics cache file: {broken}", FIX) from None
    key = found.get("key") if isinstance(found, dict) and found.keys() == {"key", "report"} else None
    if not (
        isinstance(key, dict)
        and key.keys() == KEY_FIELDS
        and all(isinstance(key[k], str) for k in KEY_FIELDS - {"arguments"})
        and isinstance(key["arguments"], list)
        and all(isinstance(a, str) for a in key["arguments"])
        and isinstance(found["report"], dict)
    ):
        raise ShipmillError(
            f'{path}: not the metrics cache file gather writes, {{"key": {{...}}, "report": {{...}}}}', FIX
        )
    ended = _moment(key["end"])
    if ended is None:
        raise ShipmillError(f"{path}: its key's end is not a time with its offset: {key['end']!r}", FIX)
    if key_name(key) != path.stem:
        raise ShipmillError(f"{path}: its key doesn't hash to its name", FIX)
    report = found["report"]
    start, end = _moment(report.get("start")), _moment(report.get("end"))
    listed = report.get("measures")
    if start is None or start != _moment(key["start"]) or end != ended or not isinstance(listed, list):
        raise _not_the_report(path)
    return Kept(path, Window(start, ended), tuple(listed))


@dataclass(frozen=True, slots=True)
class WeekMeasures:
    """A window's measures: a closed window (ended at least CLOSED_AFTER before now) is read from
    its file in folder, or measured once and written there by rename; the open window, or any with
    no folder, is always measured"""

    repo: RepoName
    arguments: tuple[str, ...]  # what the count was asked with, besides the repo and the window
    digest: str  # of the code that works the numbers out, so the key changes when its logic does
    folder: Path | None
    now: dt.datetime
    measure: Callable[[Window], WeekReport]

    def key(self, window: Window) -> Key:
        return {
            "repo": self.repo.key,
            "start": iso(window.start),
            "end": iso(window.end),
            "arguments": sorted(self.arguments),
            "metrics": self.digest,
        }

    def __call__(self, window: Window) -> WeekReport:
        if self.folder is None or window.end > self.now - CLOSED_AFTER:
            return self.measure(window)
        key = self.key(window)
        path = self.folder / f"{key_name(key)}.json"
        if path.exists():
            return read(path).report()
        report = self.measure(window)
        kept = {
            "start": iso(report.start),
            "end": iso(report.end),
            "measures": [_written(m) for m in report.measures],
        }
        self.folder.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(
            "w", encoding="utf-8", dir=self.folder, prefix=f".{path.stem}.", suffix=".tmp", delete=False
        ) as out:
            json.dump({"key": key, "report": kept}, out, indent=2, sort_keys=True)
            written = Path(out.name)
        os.replace(written, path)
        return report

    def prune(self) -> None:
        """Delete the files of windows that ended more than KEEP before now"""
        if self.folder is None or not self.folder.is_dir():
            return
        for path in sorted(self.folder.glob("*.json")):
            if read(path).window.end < self.now - KEEP:
                path.unlink()
