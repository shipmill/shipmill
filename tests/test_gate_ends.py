"""Spec 089: how a headless session ended, read from its stream-json log once its process is
gone (S-089-1), and handed.json recording it on each hand as `ended` (S-089-2)"""

import datetime as dt
import json
import os
from pathlib import Path
from types import ModuleType

import pytest

from shipmill.agents import Mode
from shipmill.domain.gate.gate_records import Action, End, Hand, Handed, Head
from shipmill.domain.gate.gate_session import GateSession
from shipmill.domain.gate.item_identity import item_key
from shipmill.domain.gate.launch import Launch, Process
from shipmill.domain.gate.watch_row import WatchRow as Finding
from shipmill.errors import ReleaseError
from shipmill.host.git import Git, state_dir
from shipmill.store.gate_records import HANDED, load_handed, save_handed
from shipmill.store.launches import RECORD, save_launch
from shipmill.store.session_log import SessionLog

from .test_gate import FakeClaude, checkout
from .test_gate_headless import PID, STARTED
from .test_gate_walk import BOT_FAILED, INCIDENT, LATER, NOW, ONE, REPO, Source, cfg, handed, tick
from .test_watch_gate_idle import ws

__all__ = ["checkout", "ws"]  # the fixtures, imported for the tests below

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


def launch(stopped: dt.datetime | None = None) -> Launch:
    return Launch(item_key(INCIDENT), SESSION, NOW, Process(PID, STARTED), None, None, stopped)


# -- S-089-1: the end, from the log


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
        with pytest.raises(ReleaseError, match="malformed"):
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


def ended_session(git: Git, *lines: object, seconds: int) -> None:
    """A headless launch of INCIDENT at NOW whose session is gone, its log these lines, and an
    older hand of BOT_FAILED, as written before spec 089, whose session left no log"""
    state = state_dir(git)
    save_launch(state / RECORD, launch())
    hands = {
        item_key(INCIDENT): Hand(GateSession(SESSION), NOW),
        item_key(BOT_FAILED): Hand(GateSession("s0"), NOW - dt.timedelta(hours=1)),
    }
    save_handed(state / HANDED, Handed(hands))
    logged(state, *lines, seconds=seconds)


def test_s089_2_a_headless_tick_records_each_gone_sessions_end_on_its_hands(checkout: Git) -> None:
    ended_session(checkout, INIT, SAID, OK, seconds=600)
    decision = tick(checkout, Source({1: [INCIDENT], 2: [BOT_FAILED]}), LATER, cfg(Mode.HEADLESS), FakeClaude())
    found = handed(checkout)
    assert found[item_key(INCIDENT)] == {"session": SESSION, "at": NOW.isoformat(), "ended": "ok"}
    # BOT_FAILED's session left no log: it ended error, so its hand dropped (S-089-4) and the tick
    # handed it again, to a new session whose hand records no end while it runs
    assert decision.action is Action.LAUNCH and "BOT_FAILED" in decision.reason
    assert "ended" not in found[item_key(BOT_FAILED)] and found[item_key(BOT_FAILED)]["session"] != "s0"


def test_s089_2_a_quiet_tick_records_the_end_on_every_hand_of_the_session(checkout: Git) -> None:
    # #2085: a session handed two subjects ended ok having written nothing, so the next tick's
    # change check found no change; that QUIET tick still records the end on both hands
    decided = Finding("ISSUES", REPO, "DECIDED #35 #36", True, (), "triage")
    source = Source({4: [decided]}, signature="same")
    agents = cfg(Mode.HEADLESS)
    assert tick(checkout, source, NOW, agents, FakeClaude()).action is Action.LAUNCH
    session = str(ONE)
    logged(state_dir(checkout), {**INIT, "session_id": session}, SAID, OK, session=session, seconds=600)
    assert tick(checkout, source, LATER, agents, FakeClaude()).action is Action.QUIET
    found = handed(checkout)
    assert set(found) == {"ISSUES DECIDED #35", "ISSUES DECIDED #36"}
    assert all(h["session"] == session and h["ended"] == "ok" for h in found.values())


def test_s089_2_a_session_with_no_result_past_60_s_ends_error(checkout: Git) -> None:
    ended_session(checkout, INIT, SAID, seconds=600)
    decision = tick(checkout, Source({1: [INCIDENT], 2: [BOT_FAILED]}), LATER, cfg(Mode.HEADLESS), FakeClaude())
    assert decision.action is Action.SESSION_DEAD and decision.dead is not None
    assert decision.dead.end is End.ERROR and decision.dead.seconds == 600


def test_s089_2_an_interactive_gates_hands_record_no_end(checkout: Git) -> None:
    # interactive sessions leave no log (spec 089's Out of scope): listed_dead reads them as before
    ended_session(checkout, INIT, SAID, OK, seconds=600)
    save_launch(state_dir(checkout) / RECORD, Launch(item_key(INCIDENT), SESSION, NOW, None, None))
    decision = tick(checkout, Source({1: [INCIDENT], 2: [BOT_FAILED]}), LATER, cfg(), FakeClaude())
    assert decision.action is Action.UNCHANGED
    assert all("ended" not in h for h in handed(checkout).values())
