"""The gate's snapshot (spec 103, Part 2): what a walk that launches a session read, so the
session's first `watch_state.py --snapshot` prints it instead of reading the state again.

snapshot.json, in the gate's state directory, holds the walk's start (at), the state read's
flags (D-16: rows read with other flags are other rows), the pre-check's reads the tick made
(the snapshot's version of the forge), the tiers the walk read, and the rows they printed with
the sweep's, as `watch_state.py --json` prints them. Like known.json it is a cache of the forge
(N-2): watch_state.py uses it only when the pre-check, read again, shows nothing moved.

Part 3: the same file keeps tier 6's readings, which a walk's `triage_state.py --patch` writes
(triage, inputs, reconciled, read); writing the session's snapshot keeps them when they were
read with the same flags (D-16).
"""

import datetime as dt
import json
from collections.abc import Mapping, Sequence
from pathlib import Path

from shipmill.findings import ISSUES, Finding
from shipmill.start import start_json
from shipmill.walk import SWEPT, write

SNAPSHOT = "snapshot.json"
TIER_6_KEYS = ("triage", "inputs", "reconciled", "read")  # triage_state.py's PATCH_KEYS


def printed(row: Finding) -> dict[str, object]:
    """A row as `watch_state.py --json` printed it: heads on a PRS_OPEN row that has some,
    expedite when set, impact on every ISSUES row, as each tier 4 and 6 read prints it, and the
    start records of a tier 6 row that has some (S-130-11)"""
    found: dict[str, object] = {
        "state": row.state,
        "subject": row.subject,
        "detail": row.detail,
        "agent": row.agent,
        "fix": row.fix,
    }
    if row.heads:
        found["heads"] = {str(number): sha for number, sha in row.heads}
    if row.expedite:
        found["expedite"] = True
    if row.state == ISSUES:
        found["impact"] = [[number, held] for number, held in row.impact]
    if row.start:  # S-130-11: a tier 6 row's start records
        found["start"] = start_json(row.start)
    return found


def snapshot_rows(walked: Sequence[Finding], swept: Sequence[Finding]) -> list[dict[str, object]]:
    """The rows the walk's tiers printed, then every row the sweep stored, each once: a walk's
    rows hold the sweep's of the tiers it read, which come from the sweep here"""
    found: list[dict[str, object]] = []
    for row in [*(r for r in walked if r.state not in SWEPT), *swept]:
        record = printed(row)
        if record not in found:
            found.append(record)
    return found


def save_snapshot(
    path: Path,
    at: dt.datetime,
    flags: Sequence[str],
    precheck: Sequence[Mapping[str, str | None]],
    tiers: Sequence[int],
    walked: Sequence[Finding],
    swept: Sequence[Finding],
) -> None:
    """snapshot.json, written to a temporary file and moved into place, as the gate's other
    state files are, so a session never reads half of one; tier 6's readings in it stay when
    they were read with these flags (spec 103, Part 3)"""
    write(
        path,
        {
            "at": at.isoformat(),
            "flags": list(flags),
            "precheck": [dict(read) for read in precheck],
            "tiers": list(tiers),
            "rows": snapshot_rows(walked, swept),
            **tier_6_readings(path, flags),
        },
    )


def tier_6_readings(path: Path, flags: Sequence[str]) -> dict[str, object]:
    """What snapshot.json keeps of tier 6 when it was read with flags; none from a file that
    is missing or isn't a JSON object, as a cache of the forge whose next read is in full (N-2)"""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except OSError, UnicodeDecodeError, ValueError:  # a missing file too; json.JSONDecodeError is a ValueError
        return {}
    if not isinstance(data, dict) or data.get("flags") != list(flags):
        return {}
    return {key: data[key] for key in TIER_6_KEYS if key in data}


def state_counts(path: Path) -> dict[str, int] | None:
    """S-129-1: how many open issues each triage state holds in the tier 6 readings
    snapshot.json at path keeps, every open issue's after the last read, full or patched (spec
    103, Part 3), by state name, only the states that hold one: counts alone, never a number,
    title or note. None from a file that is missing, isn't JSON, or keeps no readings or a
    reading without a state, as a cache of the forge (N-2)"""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except OSError, UnicodeDecodeError, ValueError:  # a missing file too; json.JSONDecodeError is a ValueError
        return None
    readings = data.get(TIER_6_KEYS[0]) if isinstance(data, dict) else None
    if not isinstance(readings, dict):
        return None
    found: dict[str, int] = {}
    for reading in readings.values():
        state = reading.get("state") if isinstance(reading, dict) else None
        if not isinstance(state, str) or not state:
            return None
        found[state] = found.get(state, 0) + 1
    return dict(sorted(found.items()))


def kept_links(path: Path) -> frozenset[int]:
    """S-092-19: the repo's numbers that the open issues' kept tier 6 readings link (spec 103,
    triage_state.py's links), the reverse index its patched read reads a dependent again by;
    none from a file that is missing, isn't JSON, or holds a reading of another shape, as a
    cache of the forge whose next read is in full (N-2)"""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except OSError, UnicodeDecodeError, ValueError:  # a missing file too; json.JSONDecodeError is a ValueError
        return frozenset()
    readings = data.get(TIER_6_KEYS[0]) if isinstance(data, dict) else None
    if not isinstance(readings, dict):
        return frozenset()
    found: set[int] = set()
    for reading in readings.values():
        links = reading.get("links") if isinstance(reading, dict) else None
        if not isinstance(links, list) or not all(isinstance(n, int) and not isinstance(n, bool) for n in links):
            return frozenset()
        found.update(links)
    return frozenset(found)
