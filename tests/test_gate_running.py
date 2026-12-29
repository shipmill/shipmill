"""Spec 048: gate.json records the launch's item, a RUNNING line names it with how long the
session ran and when its log last grew, and a headless session writes stream-json, which
ended_dead reads. The clock is injected and each log's last write set with os.utime"""

import datetime as dt
import json
import os
from pathlib import Path

import pytest

from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.item_identity import fingerprint
from shipmill.domain.gate.launch import Launch, Process
from shipmill.reconcile.running import busy
from shipmill.store.launches import RECORD, load_launch, save_launch
from shipmill.store.live_sessions import still_running
from shipmill.store.session_log import SessionLog

from .test_gate import ISSUES, NOW, bg
from .test_gate_headless import (
    PID,
    SESSION,
    STARTED,
    same,
)

ITEM = ISSUES.brief()


def headless_launch(item: str | None = ITEM, at: dt.datetime = NOW) -> Launch:
    return Launch(fingerprint([ISSUES]), str(SESSION), at, Process(PID, STARTED), None, item)


def written(log: Path, text: str, at: dt.datetime) -> Path:
    """A session's log holding text, its last write at at"""
    log.parent.mkdir(parents=True, exist_ok=True)
    log.write_text(text, encoding="utf-8")
    os.utime(log, (at.timestamp(), at.timestamp()))
    return log


# S-048-14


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
    with pytest.raises(ShipmillError, match="is malformed"):
        load_launch(path)


# S-048-15


def test_s048_15_a_headless_record_without_its_item_says_so(tmp_path: Path) -> None:
    log = written(SessionLog.of(tmp_path, str(SESSION)).path, "", NOW)
    decision = still_running(headless_launch(item=None), tmp_path, same(STARTED), NOW + dt.timedelta(minutes=3))
    assert decision is not None
    assert decision.reason == (
        f"session {SESSION} on item not recorded, running 3 min, log grew 3 min ago: tail -f {log}"
    )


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
