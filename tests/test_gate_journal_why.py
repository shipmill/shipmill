"""#2484, spec 113 amended: a tick's line in tick.json and ticks.jsonl says why its change check
ran (precheck.why, and the decision line's `; checked:`), whether it swept, the seconds of each
phase that ran on an injectable timer, and its prune and catch-up; a session's line in
sessions.jsonl counts from the session's own start and says how it ended as the gate reads it"""

import datetime as dt
import json
from pathlib import Path
from typing import Any

from shipmill import history
from shipmill.agents import Mode
from shipmill.domain.gate.gate_records import Action, TickRecord
from shipmill.host.git import Git, state_dir
from shipmill.store.gate_records import TICK

from .old_tick import Decision, history_step, load_tick, tick_lines
from .test_gate import checkout
from .test_gate_precheck import Forge, at, first, sweep_due
from .test_gate_precheck import tick as precheck_tick
from .test_gate_walk import INCIDENT, ONE, Source, cfg
from .test_gate_walk import NOW as TICKED
from .test_history import LATER, NOW, ends, journal, launch_line, quiet, write_log

__all__ = ["checkout"]  # the fixture, imported for the tests below


def tick(git: Git, source: Source, forge: Forge, now: dt.datetime, **flags: Any) -> Decision:
    """A pre-checked tick whose clock reads its start, so the journal keeps its line: one that
    ended 30 days after its start would drop it (S-113-5)"""
    return precheck_tick(git, source, forge, now, **({"clock": lambda: now} | flags))


class Timer:
    """A monotonic clock that moves one second each time it is read, so every timed phase takes 1 s"""

    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        self.now += 1.0
        return self.now


def last_line(git: Git) -> dict[str, Any]:
    found: dict[str, Any] = journal(state_dir(git))[-1]
    return found


def tick_json(git: Git) -> dict[str, Any]:
    found: dict[str, Any] = json.loads((state_dir(git) / TICK).read_text(encoding="utf-8"))
    return found


# -- S-113-1: why the change check ran, whether the tick swept, and where its time went


def test_s113_1_a_pre_check_move_says_why_it_checked_and_times_its_phases(checkout: Git) -> None:
    source, forge = Source(), Forge()
    first(checkout, source, forge)
    forge.head = "h2"
    decision = tick(checkout, source, forge, at(15), timer=Timer())
    assert decision.walk is not None and decision.walk.precheck is not None
    assert decision.walk.precheck.why == ("moved",)
    assert tick_lines(decision, None, (), (), False)[0].endswith("; checked: moved")
    line = last_line(checkout)
    assert line["precheck"]["why"] == ["moved"] and line["sweep"] is False
    assert line["phases"]["precheck"] == 1.0 and line["phases"]["change_check"] == 1.0
    assert set(line["phases"]) <= set(history.PHASES) and "sweep" not in line["phases"]
    assert (line["prune"], line["catch_up"]) == ({"ran": True, "error": None}, None)  # as --json builds them
    assert tick_json(checkout)["phases"] == line["phases"]  # tick.json's second write carries them too
    record = load_tick(state_dir(checkout) / TICK)
    assert record is not None and record.after is not None and record.precheck is not None
    assert record.precheck.why == ("moved",)


def test_s113_1_a_sweep_tick_says_it_swept_and_why(checkout: Git) -> None:
    source, forge = Source(), Forge()
    first(checkout, source, forge)
    sweep_due(checkout)
    decision = tick(checkout, source, forge, at(30), agents=cfg(Mode.HEADLESS), timer=Timer())
    assert decision.walk is not None and decision.walk.sweep
    line = last_line(checkout)
    assert line["precheck"]["why"] == ["sweep due"] and line["sweep"] is True
    assert line["phases"]["sweep"] == 1.0
    assert tick_lines(decision, None, (), (), False)[0].endswith("; checked: sweep due")


def test_s113_1_a_quiet_tick_names_no_why_and_times_only_its_pre_check(checkout: Git) -> None:
    source, forge = Source(), Forge()
    first(checkout, source, forge)
    decision = tick(checkout, source, forge, at(5), timer=Timer())
    assert decision.action is Action.QUIET and "checked:" not in tick_lines(decision, None, (), (), False)[0]
    line = last_line(checkout)
    assert "why" not in line["precheck"] and line["sweep"] is False
    assert line["phases"] == {"precheck": 1.0, "prune": 1.0}


def test_s113_1_a_catch_up_turned_off_is_no_phase_that_ran(checkout: Git) -> None:
    source, forge = Source(), Forge()
    first(checkout, source, forge)
    tick(checkout, source, forge, at(5), timer=Timer(), catch_up=lambda: False)
    line = last_line(checkout)
    assert line["catch_up"] is None and "catch_up" not in line["phases"]


def test_s113_1_the_first_tick_and_a_forced_one_name_their_reasons(checkout: Git) -> None:
    source, forge = Source(), Forge()
    tick(checkout, source, forge, TICKED)
    # with nothing kept every read moved, and the gate side has no cursor.json yet
    assert last_line(checkout)["precheck"]["why"] == ["moved", "no precheck.json", "no cursor.json"]
    tick(checkout, source, forge, at(1), walk_now=True)
    assert last_line(checkout)["precheck"]["why"] == ["--walk"]


def test_s113_1_a_line_written_before_why_reads_as_before(tmp_path: Path) -> None:
    old = launch_line("abc", NOW) | {"precheck": {"moved": [], "requests": 5, "not_modified": 5, "due": None}}
    history.append(tmp_path / history.TICKS, old)
    [line] = history.load_ticks(tmp_path / history.TICKS)
    assert line.why == () and line.started() == (history.Launched("abc", "ISSUES NEW romamo/demo", NOW),)


# -- S-113-3: a session's own run, and how it ended


def test_s113_3_a_launch_journals_its_sessions_own_start(checkout: Git) -> None:
    begun = TICKED + dt.timedelta(seconds=95)  # after the tick's walk, as the gate's clock reads it
    source = Source(tiers={1: [INCIDENT]})
    decision = tick(checkout, source, Forge(), TICKED, agents=cfg(Mode.HEADLESS), clock=lambda: begun, timer=Timer())
    assert decision.action is Action.LAUNCH
    line = last_line(checkout)
    assert line["starts"] == {str(ONE): begun.isoformat()}
    assert line["phases"]["session_start"] == 1.0 and line["phases"]["tier1"] == 1.0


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
