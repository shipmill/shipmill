"""Spec 048: a headless session whose log stayed silent for [agents] stall_minutes is STALLED,
and the gate stops it with SIGTERM to its process group; `shipmill gate --json` names the
session a RUNNING or STALLED tick waits on. The clock, the process table, and the stop are
injected, so no test signals a process it didn't start"""

import datetime as dt
import json
import signal
import subprocess
from pathlib import Path

import pytest

from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.gate_records import Action, Running
from shipmill.domain.gate.item_identity import fingerprint
from shipmill.domain.gate.launch import Launch, Process
from shipmill.host.claude_session import stop_group
from shipmill.reconcile.running import busy
from shipmill.store.launches import RECORD, load_launch, save_launch

from .test_gate import ISSUES, NOW, bg
from .test_gate_headless import (
    PID,
    SESSION,
    STARTED,
)

ITEM = ISSUES.brief()
MINUTE = dt.timedelta(minutes=1)


# S-048-20


def test_s048_20_stop_group_sends_sigterm_to_the_sessions_own_group() -> None:
    """The default stop, on a process this test starts in its own session, as the gate does"""
    child = subprocess.Popen(["sleep", "60"], start_new_session=True)
    try:
        assert stop_group(child.pid) is True
        assert child.wait(timeout=10) == -signal.SIGTERM
    finally:
        if child.poll() is None:
            child.kill()
            child.wait()


# S-048-16


def test_s048_16_a_session_the_gate_didnt_launch_has_no_item_or_minutes() -> None:
    last = Launch(fingerprint([ISSUES]), "s1", NOW, None, None, ITEM)
    decision = busy([bg("other", "busy", "working")], last, NOW + 5 * MINUTE)
    assert decision is not None and decision.running == Running("other", None, None, None)


def test_s048_16_a_record_without_its_item_prints_item_null(tmp_path: Path) -> None:
    launch = Launch(fingerprint([ISSUES]), "s1", NOW)
    decision = busy([bg("s1", "busy", "working")], launch, NOW + 3 * MINUTE)
    assert decision is not None and decision.running == Running("s1", None, 3, None)


def test_s048_16_a_waiting_session_prints_running_null() -> None:
    decision = busy([bg("s1", "idle", "blocked")], None, NOW)
    assert decision is not None and decision.action is Action.WAITING and decision.running is None


def test_a_stopped_record_survives_a_save_and_a_load(tmp_path: Path) -> None:
    launch = Launch(fingerprint([ISSUES]), str(SESSION), NOW, Process(PID, STARTED), None, ITEM, NOW + MINUTE)
    save_launch(tmp_path / RECORD, launch)
    assert load_launch(tmp_path / RECORD) == launch


def test_an_interactive_record_that_says_stopped_is_malformed(tmp_path: Path) -> None:
    record = {"fingerprint": fingerprint([ISSUES]), "session": "s1", "at": NOW.isoformat(), "stopped": NOW.isoformat()}
    (tmp_path / RECORD).write_text(json.dumps(record) + "\n", encoding="utf-8")
    with pytest.raises(ShipmillError, match="is malformed"):
        load_launch(tmp_path / RECORD)
