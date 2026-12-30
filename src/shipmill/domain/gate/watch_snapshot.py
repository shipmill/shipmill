"""Spec 169 slice 19 (S-169-30): the gate's snapshot (spec 103, Part 2) as the watch prints it: a row's
shape, how old it may be, and what a session is told of it. Lifted from `state/watch.py`, which reads the
file and asks the forge whether anything moved since.
"""

import datetime as dt
import json
from collections.abc import Sequence
from dataclasses import dataclass, replace
from typing import Any

from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.start_record import parse_start, start_json
from shipmill.domain.gate.watch_row import ACTION, FIXED, HELD_ISSUES, ISSUES, WatchRow
from shipmill.domain.gate.watch_tiers import LEAD, SWEPT

SNAPSHOT_FRESH = dt.timedelta(minutes=15)  # a snapshot this old or older is read again


SNAPSHOT_KEYS = frozenset({"at", "flags", "precheck", "tiers", "rows"})


SNAPSHOT_ROW = frozenset({"state", "subject", "detail", "agent", "fix"})


SNAPSHOT_ROW_EXTRA = frozenset({"heads", "expedite", "impact", "start"})  # as Row.json prints them, when it does


@dataclass(frozen=True)
class Snapshot:
    """A fresh snapshot's rows, each as --json printed it, and what its stderr line names"""

    at: str
    tiers: tuple[int, ...]
    rows: tuple[dict[str, Any], ...]

    def ordered(self) -> tuple[WatchRow, ...]:
        """Its rows as the report prints them, incidents and holds first, each a row that prints as
        the snapshot holds it (snapshot_watch_row)"""
        lead = len(LEAD)
        found = sorted(self.rows, key=lambda r: LEAD.index(r["state"]) if r["state"] in LEAD else lead)
        return tuple(snapshot_watch_row(r) for r in found)

    @property
    def action(self) -> bool:
        """Whether a row needs action, so the watch exits 1, as the rows' own read does"""
        return any(r["state"] in ACTION for r in self.rows)

    def line(self) -> str:
        tiers = self.tiers
        span = "none" if not tiers else str(tiers[0]) if len(tiers) == 1 else f"{tiers[0]}-{tiers[-1]}"
        return f"read from the gate's snapshot of {self.at} (tiers {span})"


def snapshot_row(data: object) -> dict[str, Any]:
    """One snapshot row, as --json printed it; ValueError on any other shape"""
    if not isinstance(data, dict) or not SNAPSHOT_ROW <= set(data) <= SNAPSHOT_ROW | SNAPSHOT_ROW_EXTRA:
        raise ValueError(f"a row needs state, subject, detail, agent, and fix, got {str(data)[:200]}")
    texts = [data[key] for key in ("state", "subject", "detail")]
    if not all(isinstance(t, str) for t in texts) or not isinstance(data["agent"], bool):
        raise ValueError(f"a row needs string state, subject, and detail, and a boolean agent: {str(data)[:200]}")
    if data["fix"] is not None and not isinstance(data["fix"], str):
        raise ValueError(f"a row's fix must be a string or null: {str(data)[:200]}")
    if data["state"] in FIXED and not data["fix"]:
        raise ValueError(f"a {data['state']} row needs a fix: {str(data)[:200]}")
    if "start" in data:  # S-130-11: its start records, read as the gate reads them (#3035)
        if data["state"] not in (ISSUES, HELD_ISSUES):
            raise ValueError(f"only an {ISSUES} or {HELD_ISSUES} row has start: {str(data)[:200]}")
        try:
            parse_start(data["start"])
        except ShipmillError as exc:
            raise ValueError(str(exc)) from None
    snapshot_watch_row(data)  # #3818: a row the watch hands over prints as the snapshot holds it
    return data


def snapshot_watch_row(data: dict[str, Any]) -> WatchRow:
    """#3818: a snapshot row, its shape checked (snapshot_row), as a row whose `json()` holds the line's keys
    and values, and which prints the line as it is held (kept), its keys in the order the gate wrote them;
    ValueError for a line no row holds so, which the watch refuses into a read of its own. It carries no
    field of what its detail says: no line holds them"""
    heads, impact = data.get("heads", {}), data.get("impact", [])
    if not isinstance(heads, dict) or not isinstance(impact, list):
        raise ValueError(f"a row's heads must be an object and its impact a list: {str(data)[:200]}")
    pairs = [p for p in impact if isinstance(p, list) and len(p) == 2 and all(type(n) is int for n in p)]
    if len(pairs) != len(impact) or not all(isinstance(n, str) and n.isdigit() for n in heads):
        raise ValueError(f"a row's heads are keyed by number and its impact is number pairs: {str(data)[:200]}")
    row = WatchRow(
        data["state"],
        data["subject"],
        data["detail"],
        data["agent"],
        tuple((int(n), sha) for n, sha in heads.items()),
        data["fix"],
        data.get("expedite") is True,
        tuple((n, held) for n, held in pairs),
        parse_start(data["start"]) if "start" in data else (),
        "impact" in data,
    )
    if json.dumps(row.json(), sort_keys=True) != json.dumps(data, sort_keys=True):
        raise ValueError(f"a row prints otherwise than the snapshot holds it: {str(data)[:200]}")
    return replace(row, kept=data)  # printed in the order the gate wrote its keys


def printed(row: WatchRow) -> dict[str, object]:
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


def snapshot_rows(walked: Sequence[WatchRow], swept: Sequence[WatchRow]) -> list[dict[str, object]]:
    """The rows the walk's tiers printed, then every row the sweep stored, each once: a walk's
    rows hold the sweep's of the tiers it read, which come from the sweep here"""
    found: list[dict[str, object]] = []
    for row in [*(r for r in walked if r.state not in SWEPT), *swept]:
        record = printed(row)
        if record not in found:
            found.append(record)
    return found
