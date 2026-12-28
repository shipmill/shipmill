"""Spec 089 (S-089-11): an item whose session ended `error` is handed again 15 minutes, then 1
hour, then 4 hours after each death in its run; the error end after those holds it for
retry_hours and reads SESSION_DEAD, and it never turns idle; an ok end resets the run. The run
lives on the item's hand, so it survives another item's launch in between"""

import datetime as dt
import json
from pathlib import Path
from types import ModuleType

import pytest

from shipmill.domain.gate.gate_records import End, Hand, Handed, Head
from shipmill.domain.gate.gate_session import GateSession
from shipmill.store.gate_records import HANDED, save_handed

from .test_gate_walk import NOW
from .test_watch_gate_idle import ws

__all__ = ["ws"]  # the fixtures, imported for the tests below

DAY = dt.timedelta(hours=24)


def test_s089_11_the_watch_reads_a_backed_off_hand(ws: ModuleType, tmp_path: Path) -> None:
    hands = {
        "PRS_OPEN #3": Hand(GateSession("s0"), NOW, Head("a" * 40, None), ended=End.ERROR, errors=2, until=NOW + DAY)
    }
    save_handed(tmp_path / HANDED, Handed(hands))
    assert ws.idle_rows(tmp_path / HANDED, NOW) == []
    for bad in (
        {"errors": 0},
        {"errors": True},
        {"until": NOW.isoformat()},
        {"ended": "ok", "errors": 1, "until": "x"},
    ):
        entry = {"session": "s0", "at": NOW.isoformat()} | bad
        (tmp_path / HANDED).write_text(json.dumps({"PRS_OPEN #3": entry}), encoding="utf-8")
        with pytest.raises(ws.Refused):
            ws.idle_rows(tmp_path / HANDED, NOW)
