"""Spec 048: gate.json records the launch's item, a RUNNING line names it with how long the
session ran and when its log last grew, and a headless session writes stream-json, which
ended_dead reads. The clock is injected and each log's last write set with os.utime"""

import datetime as dt
import json
import os
from pathlib import Path

import pytest

from shipmill.domain.gate.gate_records import Action
from shipmill.domain.gate.item_identity import fingerprint
from shipmill.domain.gate.launch import Launch, Process
from shipmill.domain.gate.session_state import DEAD_WITHIN
from shipmill.errors import ReleaseError
from shipmill.host.claude_session import ClaudeCli
from shipmill.host.git import Git, state_dir
from shipmill.reconcile.running import busy
from shipmill.store.launches import RECORD, load_launch, save_launch
from shipmill.store.live_sessions import still_running
from shipmill.store.session_log import SessionLog

from .test_gate import ISSUES, NOW, FakeClaude, bg
from .test_gate_headless import (
    PID,
    SESSION,
    STARTED,
    Reads,
    Spawned,
    checkout,
    headless,
    interactive,
    log_of,
    record_of,
    same,
    tick,
    unasked,
)

__all__ = ["checkout"]  # the fixture, imported for the tests below

Event = dict[str, object]  # one stream-json line

ITEM = ISSUES.brief()
INIT: Event = {"type": "system", "subtype": "init", "session_id": str(SESSION)}
SAID: Event = {"type": "assistant", "message": {"content": [{"type": "text", "text": "Triaging #12"}]}}
TOOL: Event = {"type": "assistant", "message": {"content": [{"type": "tool_use", "name": "Bash", "input": {}}]}}
DONE: Event = {"type": "result", "subtype": "success", "is_error": False, "result": "Done: triaged #12"}
FAILED: Event = {"type": "result", "subtype": "error_during_execution", "is_error": True}
TOOL_OUTPUT: Event = {"type": "user", "message": {"content": [{"type": "tool_result", "content": "GH_TOKEN=ghs_x"}]}}


def headless_launch(item: str | None = ITEM, at: dt.datetime = NOW) -> Launch:
    return Launch(fingerprint([ISSUES]), str(SESSION), at, Process(PID, STARTED), None, item)


def written(log: Path, text: str, at: dt.datetime) -> Path:
    """A session's log holding text, its last write at at"""
    log.parent.mkdir(parents=True, exist_ok=True)
    log.write_text(text, encoding="utf-8")
    os.utime(log, (at.timestamp(), at.timestamp()))
    return log


def stream(*events: Event, after: str = "") -> str:
    return "".join(json.dumps(e) + "\n" for e in events) + after


# S-048-14


@pytest.mark.parametrize("mode", ["headless", "interactive"])
def test_s048_14_a_launch_records_its_item_beside_its_fingerprint(checkout: Git, mode: str) -> None:
    agents = headless() if mode == "headless" else interactive()
    decision, *_ = tick(checkout, agents, FakeClaude(), Reads(), started=unasked if mode == "interactive" else None)
    assert decision.action is Action.LAUNCH
    record = record_of(checkout)
    assert (record["fingerprint"], record["item"]) == (fingerprint([ISSUES]), ITEM)
    assert load_launch(state_dir(checkout) / RECORD).item == ITEM  # type: ignore[union-attr]


def test_s048_14_a_record_written_before_spec_048_reads_item_not_recorded(tmp_path: Path) -> None:
    path = tmp_path / RECORD
    old = {"fingerprint": fingerprint([ISSUES]), "session": "s1", "at": NOW.isoformat()}
    path.write_text(json.dumps(old) + "\n", encoding="utf-8")
    launch = load_launch(path)
    assert launch == Launch(fingerprint([ISSUES]), "s1", NOW)
    assert (launch.item, launch.named) == (None, "item not recorded")


def test_s048_14_the_item_survives_a_save_and_a_load(tmp_path: Path) -> None:
    save_launch(tmp_path / RECORD, headless_launch())
    assert load_launch(tmp_path / RECORD) == headless_launch()


@pytest.mark.parametrize("item", [5, "", "  ", ["NEW #12"]])
def test_s048_14_a_record_whose_item_isnt_text_exits_2(tmp_path: Path, item: object) -> None:
    path = tmp_path / RECORD
    record = {"fingerprint": fingerprint([ISSUES]), "session": "s1", "item": item, "at": NOW.isoformat()}
    path.write_text(json.dumps(record) + "\n", encoding="utf-8")
    with pytest.raises(ReleaseError, match="is malformed"):
        load_launch(path)


# S-048-15


def test_s048_15_a_headless_running_line_names_its_item_run_and_log(checkout: Git) -> None:
    save_launch(state_dir(checkout) / RECORD, headless_launch())
    log = written(log_of(checkout), stream(INIT, SAID), NOW + dt.timedelta(minutes=30))
    decision, *_ = tick(checkout, headless(), FakeClaude(), Reads(), now=NOW + dt.timedelta(minutes=42))
    assert decision.action is Action.RUNNING
    assert decision.reason == (f"session {SESSION} on {ITEM}, running 42 min, log grew 12 min ago: tail -f {log}")


def test_s048_15_a_headless_record_without_its_item_says_so(tmp_path: Path) -> None:
    log = written(SessionLog.of(tmp_path, str(SESSION)).path, "", NOW)
    decision = still_running(headless_launch(item=None), tmp_path, same(STARTED), NOW + dt.timedelta(minutes=3))
    assert decision is not None
    assert decision.reason == (
        f"session {SESSION} on item not recorded, running 3 min, log grew 3 min ago: tail -f {log}"
    )


def test_s048_15_an_interactive_running_line_for_the_last_launch_names_its_item_and_run(checkout: Git) -> None:
    save_launch(state_dir(checkout) / RECORD, Launch(fingerprint([ISSUES]), "s1", NOW, None, None, ITEM))
    claude = FakeClaude([bg("s1", "busy", "working")])
    decision, *_ = tick(checkout, interactive(), claude, Reads(), now=NOW + dt.timedelta(minutes=17), started=unasked)
    assert decision.action is Action.RUNNING
    assert decision.reason == f"session s1 on {ITEM}, running 17 min: claude attach s1"


def test_s048_15_a_session_the_gate_didnt_launch_keeps_its_line() -> None:
    last = Launch(fingerprint([ISSUES]), "s1", NOW, None, None, ITEM)
    decision = busy([bg("other", "busy", "working")], last, NOW + dt.timedelta(minutes=5))
    assert decision is not None
    assert decision.reason == "session other is still working: claude attach other"


def test_s048_15_an_interactive_record_without_its_item_says_so() -> None:
    last = Launch(fingerprint([ISSUES]), "s1", NOW)
    decision = busy([bg("s1", "busy", "working")], last, NOW + dt.timedelta(minutes=61))
    assert decision is not None
    assert decision.reason == "session s1 on item not recorded, running 61 min: claude attach s1"


# S-048-17


def test_s048_17_a_headless_session_starts_writing_stream_json(checkout: Git) -> None:
    spawned = Spawned()
    tick(checkout, headless(), ClaudeCli([], run=spawned.runner, spawn=spawned), Reads())
    [(cmd, _, _)] = spawned.commands
    at = cmd.index("--output-format")
    assert cmd[at : at + 3] == ["--output-format", "stream-json", "--verbose"]
    assert at < cmd.index("--")


QUICK = NOW + DEAD_WITHIN / 2  # a log last written within DEAD_WITHIN of the launch


LONG = NOW + dt.timedelta(hours=2)  # a log last written past DEAD_WITHIN of the launch
# #822: an event that quotes AUTH_FAILURE, as a session reading gate.py writes one
READ_AUTH: Event = {
    "type": "user",
    "message": {"content": [{"type": "tool_result", "content": "r'Failed to authenticate|Invalid API key'"}]},
}
SAID_AUTH: Event = {"type": "assistant", "message": {"content": [{"type": "text", "text": "Invalid API key"}]}}
