"""Spec 169 slice 19 (S-169-30): the gate's snapshot (spec 103, Part 2) as the watch prints it: a row's
shape, how old it may be, and what a session is told of it. Lifted from `state/watch.py`, which reads the
file and asks the forge whether anything moved since.
"""

import datetime as dt
import json
from dataclasses import dataclass
from typing import Any

from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.start_record import parse_start
from shipmill.domain.gate.watch_row import ACTION, FIXED, HELD_ISSUES, ISSUES, row_text
from shipmill.domain.gate.watch_tiers import LEAD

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

    def printed(self, as_json: bool) -> list[str]:
        """Its rows as --json or the table prints them, incidents and holds first as ordered() puts them"""
        lead = len(LEAD)
        shown = sorted(self.rows, key=lambda r: LEAD.index(r["state"]) if r["state"] in LEAD else lead)
        if as_json:
            return [json.dumps(r, sort_keys=True) for r in shown]
        return [row_text(r["state"], r["subject"], r["detail"], r["fix"]) for r in shown]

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
    return data
