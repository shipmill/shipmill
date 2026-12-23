"""Spec 113: a gate's history, its tick journal, each session's end, the retention of both and of
the session logs, `shipmill history`, and the time on each line of the gate's text log"""

import datetime as dt
import importlib.util
import json
import os
import plistlib
import sys
from pathlib import Path

import pytest

from shipmill import history
from shipmill.cli import stamped
from shipmill.commands import history as command
from shipmill.errors import ReleaseError
from shipmill.findings import Finding
from shipmill.gate import (
    RECORD,
    SESSIONS,
    Action,
    Decision,
    Launch,
    Running,
    TickRecord,
    history_step,
    save_launch,
    state_dir,
)
from shipmill.launchd import label
from shipmill.status import parse_job
from shipmill.walk import HANDED

from .host_commands import main
from .test_gate import ISSUES, FakeClaude
from .test_gate_prune import GATE, REPO, repo, tick
from .test_ship_watch import SCRIPT
from .test_status_picture import FILES
from .test_worktrees import Checkout

__all__ = ["repo"]  # the fixture, imported for the tests below

NOW = dt.datetime(2026, 12, 1, 9, 15, tzinfo=dt.UTC)
LATER = NOW + dt.timedelta(seconds=40)


def journal(state: Path) -> list[dict[str, object]]:
    path = state / history.TICKS
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()] if path.is_file() else []


def ends(state: Path) -> list[dict[str, object]]:
    path = state / history.SESSIONS_JOURNAL
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()] if path.is_file() else []


def gate_state(c: Checkout) -> Path:
    return state_dir(c.git(c.root / GATE))


def own_state(folder: Path) -> dict[str, str]:
    """`shipmill history`'s environ with a host state folder of the test's own under folder: the
    host's own pause journal holds real pauses, which every form of history prints (#3348)"""
    return {"XDG_STATE_HOME": str(folder / "host-state")}


def show(c: Checkout, *flags: str) -> int:
    """`shipmill history` in the gate's checkout, on the test's own host state"""
    return main(["--repo", str(c.root / GATE), "history", *flags], environ=own_state(c.root))


def launch_line(session: str, at: dt.datetime, item: str = "ISSUES NEW romamo/demo") -> dict[str, object]:
    record = TickRecord(at, "LAUNCH", "work", None, None).record()
    return record | {"ended": at.isoformat(), "session": session, "item": item, "tier": 3, "findings": []}


def write_log(state: Path, session: str, *events: dict[str, object], written: dt.datetime | None = None) -> Path:
    log = state / SESSIONS / f"{session}.log"
    log.parent.mkdir(parents=True, exist_ok=True)
    log.write_text("".join(json.dumps(e) + "\n" for e in events), encoding="utf-8")
    if written is not None:
        os.utime(log, (written.timestamp(), written.timestamp()))
    return log


def quiet(at: dt.datetime = NOW) -> tuple[TickRecord, Decision]:
    return TickRecord(at, "QUIET", "no change", None, None), Decision(Action.QUIET, "no change", ())


# -- S-113-1, S-113-2: the tick journal ---------------------------------------------------------


def test_s113_1_a_quiet_tick_appends_its_record_with_its_end_and_no_findings(repo: Checkout) -> None:
    decision, *_ = tick(repo, FakeClaude(), findings=())
    assert decision.action is Action.QUIET
    [line] = journal(gate_state(repo))
    assert line["action"] == "QUIET" and line["reason"] == decision.reason
    assert dt.datetime.fromisoformat(str(line["ended"])) >= dt.datetime.fromisoformat(str(line["at"]))
    assert (line["session"], line["item"], line["tier"], line["findings"]) == (None, None, None, [])
    assert {"fix", "failing", "running", "in_flight", "reads_as"} <= set(line)  # tick.json's record, whole


def test_s113_1_every_tick_appends_and_none_rewrites(repo: Checkout) -> None:
    tick(repo, FakeClaude(), findings=())
    tick(repo, FakeClaude(), findings=())
    assert [line["action"] for line in journal(gate_state(repo))] == ["QUIET", "QUIET"]


def test_s113_1_an_error_tick_appends_its_error_record(repo: Checkout) -> None:
    def broken(_: object) -> list[Finding]:
        raise ReleaseError("watch_state.py failed", "rerun it")

    with pytest.raises(ReleaseError):
        tick(repo, FakeClaude(), rows=broken)
    [line] = journal(gate_state(repo))
    assert (line["action"], line["reason"], line["fix"], line["findings"]) == (
        "ERROR",
        "watch_state.py failed",
        "rerun it",
        [],
    )


def test_s113_1_a_dry_run_appends_nothing(repo: Checkout) -> None:
    tick(repo, FakeClaude(), dry_run=True)
    assert not (gate_state(repo) / history.TICKS).exists()


def test_s113_1_findings_keep_kind_and_numbers_never_the_detail() -> None:
    rows = [ISSUES, Finding("INCIDENT_OPEN", "#297", "deploy failed, see #5", True)]
    assert history.noted(rows) == [
        {"kind": "ISSUES NEW", "numbers": [12, 14, 9]},
        {"kind": "INCIDENT_OPEN", "numbers": [297]},
    ]


def test_s113_1_a_prs_open_finding_keeps_its_pull_requests_numbers() -> None:
    """#1972: PRS_OPEN's numbers are its detail, only `#N` tokens; a detail with text adds none"""
    rows = [Finding("PRS_OPEN", "romamo/demo", "#8 #9", True), Finding("CI_RED", "romamo/demo", "#7 failed", True)]
    assert history.noted(rows) == [{"kind": "PRS_OPEN", "numbers": [8, 9]}, {"kind": "CI_RED", "numbers": []}]


def test_s113_2_a_launch_names_its_session_and_item(repo: Checkout) -> None:
    decision, launched, *_ = tick(repo, FakeClaude())
    assert (decision.action, launched) == (Action.LAUNCH, "s1")
    [line] = journal(gate_state(repo))
    assert (line["action"], line["session"], line["item"]) == ("LAUNCH", "s1", ISSUES.brief())
    assert line["tier"] == decision.tier
    assert line["findings"] == history.noted(decision.work)


# -- S-113-3, S-113-4: the session's end --------------------------------------------------------


def test_s113_3_a_settled_tick_records_a_launched_sessions_end_once(tmp_path: Path) -> None:
    launched = NOW - dt.timedelta(minutes=30)
    history.append(tmp_path / history.TICKS, launch_line("abc", launched))
    written = NOW - dt.timedelta(minutes=2)
    result = {"type": "result", "subtype": "success", "is_error": False, "total_cost_usd": 1.23, "duration_ms": 1680500}
    write_log(tmp_path, "abc", {"type": "system", "subtype": "init"}, result, written=written)
    record, decision = quiet()
    assert history_step(tmp_path, record, LATER, decision, None) is None
    assert history_step(tmp_path, record, LATER, decision, None) is None  # the second tick adds none
    assert ends(tmp_path) == [
        {
            "session": "abc",
            "item": "ISSUES NEW romamo/demo",
            "launched": launched.isoformat(),
            "ended": written.isoformat(),
            "seconds": 1680,
            "subtype": "success",
            "cost_usd": 1.23,
            "end": "ok",
            "is_error": False,
            "summary": None,  # spec 138: its result has no text
            "touched": None,  # spec 138: read for the gate's repo, which this call doesn't name
        }
    ]
    assert [line["action"] for line in journal(tmp_path)] == ["LAUNCH", "QUIET", "QUIET"]


def test_s113_3_each_session_a_launch_tick_started_gets_its_end_once(tmp_path: Path) -> None:
    """#2340: above max_sessions 1 a LAUNCH line's launches names each session it started (S-116-18),
    its session the first of them; each gets its own end line, once"""
    launched = NOW - dt.timedelta(minutes=30)
    started = [{"session": "abc", "item": "ISSUES NEW #5"}, {"session": "def", "item": "ISSUES NEW #6"}]
    history.append(tmp_path / history.TICKS, launch_line("abc", launched, "ISSUES NEW #5") | {"launches": started})
    done = {"type": "result", "subtype": "success", "is_error": False}
    write_log(tmp_path, "abc", done | {"total_cost_usd": 1.0}, written=NOW)
    write_log(tmp_path, "def", done | {"total_cost_usd": 2.0}, written=NOW)
    record, decision = quiet()
    assert history_step(tmp_path, record, LATER, decision, None) is None
    assert history_step(tmp_path, record, LATER, decision, None) is None  # the second tick adds none
    assert [(e["session"], e["item"], e["cost_usd"]) for e in ends(tmp_path)] == [
        ("abc", "ISSUES NEW #5", 1.0),
        ("def", "ISSUES NEW #6", 2.0),
    ]


@pytest.mark.parametrize(
    "launches",
    [
        "abc",
        ["abc"],
        [{"session": "abc"}],
        [{"session": "", "item": None}],
        [{"session": "abc", "item": 5}],
        [{"session": "abc", "item": None, "extra": 1}],
        [{"session": "abc", "item": None}, {"session": "abc", "item": None}],
    ],
)
def test_s116_18_a_malformed_launches_entry_fails_naming_the_line(tmp_path: Path, launches: object) -> None:
    history.append(tmp_path / history.TICKS, launch_line("abc", NOW) | {"launches": launches})
    with pytest.raises(ReleaseError, match="line 1 is malformed"):
        history.load_ticks(tmp_path / history.TICKS)


def test_s113_3_without_duration_ms_the_seconds_run_from_launch_to_the_last_write(tmp_path: Path) -> None:
    launched = NOW - dt.timedelta(minutes=30)
    history.append(tmp_path / history.TICKS, launch_line("abc", launched))
    write_log(
        tmp_path, "abc", {"type": "assistant", "message": {"content": []}}, written=launched + dt.timedelta(minutes=5)
    )
    record, decision = quiet()
    assert history_step(tmp_path, record, LATER, decision, None) is None
    [end] = ends(tmp_path)
    assert (end["seconds"], end["subtype"], end["cost_usd"]) == (300, None, None)


def test_s113_3_a_multi_turn_sessions_seconds_are_its_wall_clock_span(tmp_path: Path) -> None:
    """#2116: one `result` per turn, the last counting its turn alone; seconds run from launch to
    the log's last write, never from a result's duration_ms"""
    launched = NOW - dt.timedelta(hours=2)
    history.append(tmp_path / history.TICKS, launch_line("abc", launched))
    first = {"type": "result", "subtype": "success", "is_error": False, "total_cost_usd": 3.0, "duration_ms": 5400000}
    last = {"type": "result", "subtype": "success", "is_error": False, "total_cost_usd": 4.5, "duration_ms": 20000}
    write_log(tmp_path, "abc", first, {"type": "user"}, last, written=launched + dt.timedelta(minutes=110))
    record, decision = quiet()
    assert history_step(tmp_path, record, LATER, decision, None) is None
    [end] = ends(tmp_path)
    assert (end["seconds"], end["subtype"], end["cost_usd"]) == (6600, "success", 4.5)
    assert history.load_sessions(tmp_path / history.SESSIONS_JOURNAL)["abc"].line().endswith("after 110 min, ok, $4.50")


def test_s113_3_a_single_results_seconds_are_its_wall_clock_span_too(tmp_path: Path) -> None:
    launched = NOW - dt.timedelta(minutes=38)
    history.append(tmp_path / history.TICKS, launch_line("abc", launched))
    result = {"type": "result", "subtype": "success", "is_error": False, "total_cost_usd": 1.0, "duration_ms": 300000}
    write_log(tmp_path, "abc", result, written=launched + dt.timedelta(minutes=38))
    record, decision = quiet()
    assert history_step(tmp_path, record, LATER, decision, None) is None
    [end] = ends(tmp_path)
    assert end["seconds"] == 2280


def test_s113_3_a_running_tick_records_no_end(tmp_path: Path) -> None:
    history.append(tmp_path / history.TICKS, launch_line("abc", NOW - dt.timedelta(minutes=5)))
    write_log(tmp_path, "abc", {"type": "system", "subtype": "init"})
    record = TickRecord(NOW, "RUNNING", "session abc", None, None, Running("abc", None, 5, 0))
    decision = Decision(Action.RUNNING, "session abc", (), running=Running("abc", None, 5, 0))
    assert history_step(tmp_path, record, LATER, decision, None) is None
    assert ends(tmp_path) == []


def test_s113_3_the_session_a_launch_just_started_is_not_ended(tmp_path: Path) -> None:
    record = TickRecord(NOW, "LAUNCH", "work", None, None)
    assert history_step(tmp_path, record, LATER, Decision(Action.LAUNCH, "work", ()), "new") is None
    assert ends(tmp_path) == []
    assert journal(tmp_path)[0]["session"] == "new"


def test_s113_4_a_session_with_no_log_ends_unknown(tmp_path: Path) -> None:
    history.append(tmp_path / history.TICKS, launch_line("gone", NOW - dt.timedelta(hours=1)))
    record, decision = quiet()
    assert history_step(tmp_path, record, LATER, decision, None) is None
    [end] = ends(tmp_path)
    assert (end["ended"], end["seconds"], end["subtype"], end["cost_usd"]) == (None, None, None, None)
    assert history.load_sessions(tmp_path / history.SESSIONS_JOURNAL)["gone"].line() == (
        "its end is unknown: it left no log"
    )


def test_s113_4_a_result_of_the_wrong_type_is_the_ticks_history_error(tmp_path: Path) -> None:
    history.append(tmp_path / history.TICKS, launch_line("abc", NOW - dt.timedelta(hours=1)))
    write_log(tmp_path, "abc", {"type": "result", "subtype": "success", "is_error": False, "total_cost_usd": "1.2"})
    record, decision = quiet()
    error = history_step(tmp_path, record, LATER, decision, None)
    assert error is not None and "total_cost_usd must be a number" in error
    assert ends(tmp_path) == []
    assert [line["action"] for line in journal(tmp_path)] == ["LAUNCH", "QUIET"]  # its own line is in


# -- S-113-5: retention -------------------------------------------------------------------------


def test_s113_5_the_journals_drop_lines_older_than_30_days(tmp_path: Path) -> None:
    old, recent = NOW - dt.timedelta(days=31), NOW - dt.timedelta(days=29)
    history.append(tmp_path / history.TICKS, launch_line("old", old))
    history.append(tmp_path / history.TICKS, launch_line("recent", recent))
    for session, at in (("old", old), ("recent", recent)):
        end = history.SessionEnd(session, None, at, at, 1, "success", 0.5)
        history.append(tmp_path / history.SESSIONS_JOURNAL, end.record())
    record, decision = quiet()
    assert history_step(tmp_path, record, LATER, decision, None) is None
    assert [line["session"] for line in journal(tmp_path)] == ["recent", None]
    assert [end["session"] for end in ends(tmp_path)] == ["recent"]


def test_s113_5_old_session_logs_go_save_those_gate_json_and_handed_json_name(tmp_path: Path) -> None:
    old = NOW - dt.timedelta(days=31)
    last, handed = "11111111-1111-4111-8111-111111111111", "22222222-2222-4222-8222-222222222222"
    for session in ("stale", last, handed):
        write_log(tmp_path, session, {"type": "system"}, written=old)
    fresh = write_log(tmp_path, "fresh", {"type": "system"}, written=NOW - dt.timedelta(days=2))
    save_launch(tmp_path / RECORD, Launch("f", last, old))
    (tmp_path / HANDED).write_text(
        json.dumps({"ISSUES NEW #12": {"session": handed, "at": old.isoformat()}}), encoding="utf-8"
    )
    record = TickRecord(NOW, "HELD", "held", None, None)
    assert history_step(tmp_path, record, LATER, Decision(Action.HELD, "held", ()), None) is None
    assert sorted(p.stem for p in (tmp_path / SESSIONS).glob("*.log")) == sorted(["fresh", handed, last])
    assert fresh.is_file()


# -- S-113-6: shipmill history ------------------------------------------------------------------


def seed(state: Path) -> None:
    """A morning: a quiet tick, a launch whose session ended, and a tick since"""
    history.append(state / history.TICKS, quiet(NOW)[0].record() | {"ended": LATER.isoformat(), "session": None})
    launched = NOW + dt.timedelta(minutes=5)
    history.append(state / history.TICKS, launch_line("abc", launched))
    end = history.SessionEnd(
        "abc", "ISSUES NEW romamo/demo", launched, launched + dt.timedelta(minutes=28), 1680, "success", 1.23
    )
    history.append(state / history.SESSIONS_JOURNAL, end.record())


def test_s113_6_history_prints_a_line_per_tick_with_the_sessions_end(
    repo: Checkout, capsys: pytest.CaptureFixture[str]
) -> None:
    state = gate_state(repo)
    seed(state)
    assert show(repo, "--since", NOW.isoformat()) == 0
    lines = capsys.readouterr().out.splitlines()
    assert len(lines) == 2
    assert lines[0].endswith("QUIET no change")
    assert lines[1].endswith(
        "LAUNCH ISSUES NEW romamo/demo: session abc, ended "
        f"{history.utc(NOW + dt.timedelta(minutes=33))} after 28 min, success, $1.23"
    )


def test_s113_6_a_launch_line_names_the_numbers_of_its_findings(
    repo: Checkout, capsys: pytest.CaptureFixture[str]
) -> None:
    """#1972: a tick launching on PRS_OPEN with two pull requests journals both and prints them"""
    state = gate_state(repo)
    record = TickRecord(NOW, "LAUNCH", "work", None, None)
    decision = Decision(Action.LAUNCH, "work", (Finding("PRS_OPEN", REPO, "#8 #9", True),))
    save_launch(state / RECORD, Launch("fp", "s9", NOW, item=f"PRS_OPEN {REPO}"))
    assert history_step(state, record, LATER, decision, "s9") is None
    [line] = journal(state)
    assert line["findings"] == [{"kind": "PRS_OPEN", "numbers": [8, 9]}]
    assert show(repo, "--since", NOW.isoformat()) == 0
    [printed] = capsys.readouterr().out.splitlines()
    assert printed.endswith(f"LAUNCH PRS_OPEN {REPO} #8 #9: session s9, still running or not read yet")


def test_s113_6_a_launch_on_a_numbered_subject_names_its_number_once(
    repo: Checkout, capsys: pytest.CaptureFixture[str]
) -> None:
    """#1972: LAND_DUE's subject is `#12`, which its item already names; the line says it once"""
    state = gate_state(repo)
    record = TickRecord(NOW, "LAUNCH", "work", None, None)
    decision = Decision(Action.LAUNCH, "work", (Finding("LAND_DUE", "#12", "Fix it: due", True),))
    save_launch(state / RECORD, Launch("fp", "s9", NOW, item="LAND_DUE #12"))
    assert history_step(state, record, LATER, decision, "s9") is None
    assert show(repo, "--since", NOW.isoformat()) == 0
    [printed] = capsys.readouterr().out.splitlines()
    assert printed.endswith("LAUNCH LAND_DUE #12: session s9, still running or not read yet")


def test_s113_6_a_journal_line_with_malformed_findings_fails_naming_it(tmp_path: Path) -> None:
    bad = launch_line("abc", NOW) | {"findings": [{"kind": "PRS_OPEN", "numbers": ["8"]}]}
    history.append(tmp_path / history.TICKS, bad)
    with pytest.raises(ReleaseError, match="line 1 is malformed"):
        command.entries(tmp_path, NOW)


def test_s113_6_since_leaves_out_older_ticks_and_json_is_one_object(
    repo: Checkout, capsys: pytest.CaptureFixture[str]
) -> None:
    seed(gate_state(repo))
    since = (NOW + dt.timedelta(minutes=1)).isoformat()
    assert show(repo, "--since", since, "--json") == 0
    found = json.loads(capsys.readouterr().out)
    assert found["since"] == since
    [only] = found["ticks"]
    assert only["session"] == "abc" and only["session_end"]["cost_usd"] == 1.23


def test_s113_6_fleet_reads_every_gate_jobs_journal(
    repo: Checkout, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    seed(gate_state(repo))
    home = tmp_path / "home"
    agents = home / "Library" / "LaunchAgents"
    agents.mkdir(parents=True)
    job = {
        "Label": label(REPO),
        "ProgramArguments": ["uvx", "shipmill", "gate", REPO],
        "WorkingDirectory": str(repo.root / GATE),
    }
    (agents / f"{label(REPO)}.plist").write_bytes(plistlib.dumps(job))
    since = NOW.isoformat()
    assert main(["history", "--fleet", "--since", since], home=home, environ=own_state(repo.root)) == 0
    lines = capsys.readouterr().out.splitlines()
    assert len(lines) == 2 and all(line.startswith(f"{REPO} ") for line in lines)
    assert main(["history", "--fleet", "--since", since, "--json"], home=home, environ=own_state(repo.root)) == 0
    found = json.loads(capsys.readouterr().out)
    assert [r["repo"] for r in found["repos"]] == [REPO] and len(found["repos"][0]["ticks"]) == 2


def test_s113_6_an_unknown_since_is_refused() -> None:
    with pytest.raises(ReleaseError, match="today, <N>h, <N>d"):
        command.since_of("yesterday", NOW)
    assert command.since_of("2h", NOW) == NOW - dt.timedelta(hours=2)
    assert command.since_of("7d", NOW) == NOW - dt.timedelta(days=7)
    assert command.since_of("today", NOW) <= NOW


def test_s113_6_a_malformed_journal_line_fails_naming_it(tmp_path: Path) -> None:
    (tmp_path / history.TICKS).write_text('{"at": "2026-12-01T09:00:00+00:00"}\n', encoding="utf-8")
    with pytest.raises(ReleaseError, match="line 1 is malformed"):
        command.entries(tmp_path, NOW)


# -- S-113-7: the text log ----------------------------------------------------------------------


def test_s113_7_each_text_line_starts_with_its_utc_time() -> None:
    assert stamped(["QUIET: no change", "  pruned x"], NOW) == [
        "2026-12-01T09:15:00+00:00 QUIET: no change",
        "2026-12-01T09:15:00+00:00   pruned x",
    ]


def test_s113_7_status_and_ship_watch_read_a_stamped_gate_log() -> None:
    found = importlib.util.spec_from_file_location("watch_state", SCRIPT)
    assert found is not None and found.loader is not None
    ws = importlib.util.module_from_spec(found)
    sys.modules[found.name] = ws  # dataclasses look their module up by name
    found.loader.exec_module(ws)
    dead = "SESSION_DEAD: session x ended dead; fix: claude auth login"
    log = "QUIET: an older tick\n" + "\n".join(stamped([dead, "  pruned x"], NOW)) + "\n"
    assert parse_job({}, None, log, None, FILES).last == dead
    assert ws.dead_rows("l", log, None)[0].detail == dead.removeprefix("SESSION_DEAD: ")
    assert ws.loop_row("l", {}, None, log, NOW).detail.endswith(f"last: {dead}")
