"""#2484, spec 113 amended: a tick's line in tick.json and ticks.jsonl says why its change check
ran (precheck.why, and the decision line's `; checked:`), whether it swept, the seconds of each
phase that ran on an injectable timer, and its prune and catch-up; a session's line in
sessions.jsonl counts from the session's own start and says how it ended as the gate reads it"""

import datetime as dt
from pathlib import Path

from shipmill import history
from shipmill.domain.gate.gate_records import Action, TickRecord

from .test_history import LATER, NOW, ends, launch_line, quiet, write_log
from .tick_parts import Decision, history_step

# -- S-113-1: why the change check ran, whether the tick swept, and where its time went


def test_s113_1_a_line_written_before_why_reads_as_before(tmp_path: Path) -> None:
    old = launch_line("abc", NOW) | {"precheck": {"moved": [], "requests": 5, "not_modified": 5, "due": None}}
    history.append(tmp_path / history.TICKS, old)
    [line] = history.load_ticks(tmp_path / history.TICKS)
    assert line.why == () and line.started() == (history.Launched("abc", "ISSUES NEW romamo/demo", NOW),)


# -- S-113-3: a session's own run, and how it ended


def started_line(session: str, at: dt.datetime, start: dt.datetime) -> dict[str, object]:
    return launch_line(session, at) | {history.STARTS: {session: start.isoformat()}}


def settle(state: Path) -> dict[str, object]:
    record, decision = quiet()
    assert history_step(state, record, LATER, decision, None) is None
    [end] = ends(state)
    return end


def test_s113_3_a_sessions_seconds_count_from_its_own_start(tmp_path: Path) -> None:
    ticked, begun = NOW - dt.timedelta(minutes=30), NOW - dt.timedelta(minutes=28)
    history.append(tmp_path / history.TICKS, started_line("abc", ticked, begun))
    ok = {"type": "result", "subtype": "success", "is_error": False, "total_cost_usd": 1.0}
    write_log(tmp_path, "abc", ok, written=begun + dt.timedelta(minutes=10))
    end = settle(tmp_path)
    assert (end["launched"], end["seconds"], end["end"], end["is_error"]) == (begun.isoformat(), 600, "ok", False)


def test_s113_3_an_is_error_403_ends_auth(tmp_path: Path) -> None:
    history.append(tmp_path / history.TICKS, started_line("abc", NOW - dt.timedelta(minutes=5), NOW))
    refused = {
        "type": "result",
        "subtype": "success",
        "is_error": True,
        "result": 'Failed to authenticate. API Error: 403 {"type":"error","error":{"type":"permission_error"}}',
    }
    write_log(tmp_path, "abc", refused, written=NOW)
    end = settle(tmp_path)
    assert (end["subtype"], end["end"], end["is_error"]) == ("success", "auth", True)


def test_s113_3_a_usage_limit_ends_limit(tmp_path: Path) -> None:
    history.append(tmp_path / history.TICKS, started_line("abc", NOW - dt.timedelta(minutes=5), NOW))
    limited = {"type": "assistant", "api_error_status": 429, "message": {"content": []}}
    done = {"type": "result", "subtype": "success", "is_error": True}
    write_log(tmp_path, "abc", limited, done, written=NOW)
    assert settle(tmp_path)["end"] == "limit"


def test_s113_3_a_session_the_gate_stopped_as_stalled_ends_stopped(tmp_path: Path) -> None:
    history.append(tmp_path / history.TICKS, started_line("abc", NOW - dt.timedelta(hours=2), NOW))
    stalled = TickRecord(NOW, "STALLED", "session abc stalled", None, None).record()
    stalled["running"] = {"session": "abc", "item": None, "minutes": 60, "log_grew": 45}
    history.append(tmp_path / history.TICKS, stalled | {"ended": NOW.isoformat(), "session": None, "findings": []})
    write_log(tmp_path, "abc", {"type": "result", "subtype": "success", "is_error": False}, written=NOW)
    end = settle(tmp_path)
    assert (end["end"], end["subtype"]) == ("stopped", "success")
    assert history.load_sessions(tmp_path / history.SESSIONS_JOURNAL)["abc"].line().split(", ")[1] == "stopped"


def test_s113_3_a_session_line_written_before_end_reads_its_subtype(tmp_path: Path) -> None:
    old = history.SessionEnd("abc", None, NOW, LATER, 40, "success", 0.5).record()
    del old["end"], old["is_error"]
    history.append(tmp_path / history.SESSIONS_JOURNAL, old)
    found = history.load_sessions(tmp_path / history.SESSIONS_JOURNAL)["abc"]
    assert (found.end, found.is_error, found.how()) == (None, None, "success")


def test_s113_3_a_decision_names_no_start_without_a_launch() -> None:
    assert Decision(Action.QUIET, "no change", ()).starts == ()
