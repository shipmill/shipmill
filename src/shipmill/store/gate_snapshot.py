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

Moved whole from `snapshot.py`, with the walk's two readings of the file (spec 173, slice 9). The patched
triage read writes tier 6's readings through `store.triage_snapshot`.
"""

import datetime as dt
import json
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.gate_records import NotTaken, Waits
from shipmill.domain.gate.item_status import parse_issues
from shipmill.domain.gate.walk_records import Snapshot
from shipmill.domain.gate.watch_row import WatchRow
from shipmill.domain.gate.watch_snapshot import snapshot_rows
from shipmill.domain.grammar import zoned as moment
from shipmill.domain.items import item_rules
from shipmill.domain.items.holder import Holder
from shipmill.domain.items.triage_patch import FLAGS_KEY, PATCH_KEYS, READ_KEY, TRIAGE_KEY
from shipmill.domain.items.triage_states import states
from shipmill.policy import role_table
from shipmill.store.gate_records import malformed, write

SNAPSHOT = "snapshot.json"


def held(path: Path) -> dict[str, Any] | None:
    """The file's object; None from one that is missing, isn't JSON or is no object"""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except OSError, ValueError:  # a missing file too; a JSON or UTF-8 error is a ValueError
        return None
    return data if isinstance(data, dict) else None


def save_snapshot(
    path: Path,
    at: dt.datetime,
    flags: Sequence[str],
    precheck: Sequence[Mapping[str, str | None]],
    tiers: Sequence[int],
    walked: Sequence[WatchRow],
    swept: Sequence[WatchRow],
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
    data = held(path)
    if data is None or data.get(FLAGS_KEY) != list(flags):
        return {}
    return {key: data[key] for key in PATCH_KEYS if key in data}


def state_counts(path: Path) -> dict[str, int] | None:
    """S-129-1: how many open issues each triage state holds in the tier 6 readings
    snapshot.json at path keeps, every open issue's after the last read, full or patched (spec
    103, Part 3), by state name, only the states that hold one: counts alone, never a number,
    title or note. None from a file that is missing, isn't JSON, or keeps no readings or a
    reading without a state, as a cache of the forge (N-2)"""
    data = held(path)
    readings = None if data is None else data.get(TRIAGE_KEY)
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
    data = held(path)
    readings = None if data is None else data.get(TRIAGE_KEY)
    if not isinstance(readings, dict):
        return frozenset()
    found: set[int] = set()
    for reading in readings.values():
        links = reading.get("links") if isinstance(reading, dict) else None
        if not isinstance(links, list) or not all(isinstance(n, int) and not isinstance(n, bool) for n in links):
            return frozenset()
        found.update(links)
    return frozenset(found)


def role_values(flags: Sequence[str]) -> list[str]:
    """The values of the --role flags in a state read's flags, in their order"""
    return [flags[i + 1] for i, flag in enumerate(flags[:-1]) if flag == "--role"]


def roles_of(values: Sequence[str]) -> item_rules.Roles | None:
    """The roles of the --role flags' values, None without one; ValueError names what is wrong"""
    try:
        return role_table.parsed(values) if values else None
    except ShipmillError as exc:
        raise ValueError(str(exc)) from None


def snapshot_roles(found: Snapshot | None) -> item_rules.Roles | None:
    """The roles tier 6's readings were read with, None without a snapshot or a --role flag"""
    return None if found is None else roles_of(role_values(list(found.flags)))


def not_taken(path: Path) -> NotTaken | None:
    """#2486: the open issues a walk can't take, read from the tier 6 readings snapshot.json at
    path keeps (spec 103, Part 3) as of their read: each reading whose state has no tier, with
    the holder triage_state.py's held_by gives it under the --role flags the readings were read
    with (#2485), and its state's step. It reads the file alone, never GitHub, so a tick whose
    walk skipped tiers 4 and 6 (D-154) or ran none reports the list of the newest read. None
    when the file keeps no readings or not as triage_state.py writes them: like the rest of the
    snapshot it is a cache, which the next tier 6 read writes whole (N-2)"""
    data = held(path)
    if data is None:
        return None
    flags, readings = data.get(FLAGS_KEY), data.get(TRIAGE_KEY)
    if not isinstance(flags, list) or not all(isinstance(f, str) for f in flags) or not isinstance(readings, dict):
        return None
    found = []
    try:
        at = moment(data.get(READ_KEY), READ_KEY)
        values = role_values(flags)
        roles = roles_of(values)
        for key, row in readings.items():
            if not isinstance(row, dict) or not isinstance(row.get("state"), str) or str(row.get("number")) != key:
                return None
            number = row["number"]  # a whole number, as tick.json's Waits.of reads it back
            if isinstance(number, bool) or not isinstance(number, int) or number < 1:
                return None
            if any(not isinstance(row.get(k, []), list) for k in ("assignees", "teams")):
                return None
            state = states().get(row["state"])
            if state is None:
                return None
            if state.tier is None:
                holder = Holder(item_rules.held_by(row, roles))  # #2485's one rule
                found.append(Waits(row["number"], state.name, holder, state.step))
    except ValueError:
        return None
    return NotTaken(at, tuple(sorted(found, key=lambda w: w.number)))


def snapshot_of(path: Path) -> Snapshot | None:
    """S-149-10: snapshot.json's readings as a tick's items read them, None when the file keeps
    none or not as triage_state.py writes them, as not_taken reads it: a cache, which never fails a
    tick (N-2)"""
    data = held(path)
    if data is None:
        return None
    flags, readings = data.get(FLAGS_KEY), data.get(TRIAGE_KEY)
    if not isinstance(flags, list) or not all(isinstance(f, str) for f in flags) or not isinstance(readings, dict):
        return None
    known = states()
    found: dict[int, Mapping[str, Any]] = {}
    for key, row in readings.items():
        if not isinstance(row, dict) or str(row.get("number")) != key or row.get("state") not in known:
            return None
        number = row["number"]
        if isinstance(number, bool) or not isinstance(number, int) or number < 1:
            return None
        found[number] = row
    try:  # a reading this release can't parse or place (a newer one's, say) leaves the items unread
        parse_issues("\n".join(json.dumps(r) for r in found.values()))
        values = role_values(list(flags))
        roles = roles_of(values)
        for row in found.values():
            Holder(item_rules.held_by(dict(row), roles))
    except ShipmillError, KeyError, TypeError, ValueError:
        return None
    try:
        at: str | None = moment(data.get(READ_KEY), READ_KEY).astimezone(dt.UTC).isoformat()
    except ValueError:
        at = None
    return Snapshot(found, tuple(flags), at)


def listed_readings(path: Path) -> tuple[Mapping[int, Mapping[str, Any]], item_rules.Roles | None]:
    """S-141-1: tier 6's readings, by issue, and the roles they were read with, for a listing; none when the file
    isn't there or keeps none"""
    data: object = {}
    if path.is_file():
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except ValueError as exc:
            raise malformed(path, exc) from None
    triage = data.get(TRIAGE_KEY, {}) if isinstance(data, dict) else None
    flags = data.get(FLAGS_KEY, []) if isinstance(data, dict) else None
    if not isinstance(triage, dict) or not isinstance(flags, list) or not all(isinstance(f, str) for f in flags):
        raise ShipmillError(f"{path}: its triage readings and flags aren't as triage_state.py writes them")
    readings = {int(n): r for n, r in triage.items() if isinstance(r, dict)}
    return readings, roles_of(role_values(flags))
