"""Spec 089: how a headless session ended, read from its stream-json log once its process is
gone (S-089-1), and handed.json recording it on each hand as `ended` (S-089-2)"""

import json
import os
from pathlib import Path
from types import ModuleType

import pytest

from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.gate_records import End, Hand, Handed, Head
from shipmill.domain.gate.gate_session import GateSession
from shipmill.domain.gate.item_identity import item_key
from shipmill.store.gate_records import HANDED, load_handed, save_handed
from shipmill.store.session_log import SessionLog

from .test_gate_walk import INCIDENT, LATER, NOW
from .test_watch_gate_idle import ws

__all__ = ["ws"]  # the fixtures, imported for the tests below

SESSION = "22222222-2222-4222-8222-222222222222"
INIT = {"type": "system", "subtype": "init", "session_id": SESSION}
SAID = {"type": "assistant", "message": {"content": [{"type": "text", "text": "Working on #9"}]}}
OK = {"type": "result", "subtype": "success", "is_error": False, "result": "Done"}
FAILED = {"type": "result", "subtype": "error_during_execution", "is_error": True}
# a usage limit's result reads success, with is_error true (spec 089's Problem)
LIMITED = {"type": "result", "subtype": "success", "is_error": True, "api_error_status": 429, "result": "limit"}
REJECTED = {"type": "rate_limit_event", "rate_limit_info": {"status": "rejected", "resetsAt": 1764000000}}
ALLOWED = {"type": "rate_limit_event", "rate_limit_info": {"status": "allowed", "resetsAt": 1764000000}}
REFUSED = {"type": "result", "subtype": "success", "is_error": True, "api_error_status": 401, "result": "401"}


def logged(state: Path, *lines: object, session: str = SESSION, seconds: int = 5) -> Path:
    """A session's log of these lines, an event as its JSON and a str as written, last written
    seconds after NOW"""
    log = SessionLog.of(state, session).path
    log.parent.mkdir(parents=True, exist_ok=True)
    text = "".join((line if isinstance(line, str) else json.dumps(line)) + "\n" for line in lines)
    log.write_text(text, encoding="utf-8")
    os.utime(log, (NOW.timestamp() + seconds, NOW.timestamp() + seconds))
    return log


# -- S-089-2: handed.json records the end


def test_s089_2_a_hand_records_its_end_and_one_without_it_loads_as_written_before(tmp_path: Path) -> None:
    path = tmp_path / HANDED
    before = {"session": "s0", "at": NOW.isoformat()}
    path.write_text(json.dumps({item_key(INCIDENT): before}), encoding="utf-8")
    assert load_handed(path) == Handed({item_key(INCIDENT): Hand(GateSession("s0"), NOW)})
    hands = {
        item_key(INCIDENT): Hand(GateSession("s0"), NOW, ended=End.LIMIT),
        "PRS_OPEN #3": Hand(GateSession("s1"), NOW, idle=True),
    }
    save_handed(path, Handed(hands))
    assert json.loads(path.read_text())[item_key(INCIDENT)] == before | {"ended": "limit"}
    assert "ended" not in json.loads(path.read_text())["PRS_OPEN #3"]
    assert load_handed(path) == Handed(hands)
    for bad in ("dead", None, 1):
        path.write_text(json.dumps({item_key(INCIDENT): before | {"ended": bad}}), encoding="utf-8")
        with pytest.raises(ShipmillError, match="malformed"):
            load_handed(path)


def test_s089_2_the_watch_reads_a_hand_with_its_end_as_the_gate_writes_it(ws: ModuleType, tmp_path: Path) -> None:
    path = tmp_path / HANDED
    hands = {
        "ISSUES VERIFY_DUE #842": Hand(GateSession("s0"), NOW, idle=True, ended=End.OK),
        "PRS_OPEN #12": Hand(GateSession("s1"), NOW, Head("a" * 40, None), ended=End.LIMIT),
        "ISSUES VERIFY_DUE #900": Hand(GateSession("s2"), NOW),
    }
    save_handed(path, Handed(hands))
    assert [r.subject for r in ws.idle_rows(path, LATER)] == ["ISSUES VERIFY_DUE #842"]
    assert ws.End is End
    for bad in ("dead", None):
        path.write_text(json.dumps({"PRS_OPEN #12": {"session": "s", "at": NOW.isoformat(), "ended": bad}}))
        with pytest.raises(ws.Refused, match="ended must be one of"):
            ws.idle_rows(path, LATER)


def test_s089_2_each_hand_reads_its_sessions_end_once_and_keeps_one_it_has() -> None:
    hands = {
        "ISSUES VERIFY_DUE #1": Hand(GateSession("a"), NOW),
        "ISSUES VERIFY_DUE #2": Hand(GateSession("a"), NOW),
        "ISSUES VERIFY_DUE #3": Hand(GateSession("b"), NOW, ended=End.LIMIT),
    }
    read: list[str] = []

    def end(session: str) -> End:
        read.append(session)
        return End.OK

    assert Handed(hands).ending(end) == Handed(
        {
            "ISSUES VERIFY_DUE #1": Hand(GateSession("a"), NOW, ended=End.OK),
            "ISSUES VERIFY_DUE #2": Hand(GateSession("a"), NOW, ended=End.OK),
            "ISSUES VERIFY_DUE #3": Hand(GateSession("b"), NOW, ended=End.LIMIT),
        }
    )
    assert read == ["a"]
