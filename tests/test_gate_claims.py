"""Spec 102: the gate honours other holders' claims in its walk, claims each subject before it
launches, renews its session's claims while it works, and releases them once it ended. GitHub's
claim refs are claims_hub.py's FakeHub, in memory"""

import datetime as dt
import json
import uuid

import pytest

from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.claim import Holder, Until
from shipmill.domain.gate.launch import Claimed, Launch, Process
from shipmill.domain.gate.walk_records import Cursor
from shipmill.host.git import Git, state_dir
from shipmill.store.launches import RECORD, load_launch, save_launch
from shipmill.store.walk_records import CURSOR, load_cursor, save_cursor

from .test_gate import checkout
from .test_gate_headless import PID, STARTED
from .test_gate_walk import NOW, ONE

__all__ = ["checkout"]  # the fixture, imported for the tests below

GATE = f"gate {ONE}"  # the holder a launch here claims as
EARLIER = uuid.UUID("22222222-2222-4222-8222-222222222222")  # the gate's last session


def until(minutes: int) -> Until:
    return Until.at(NOW + dt.timedelta(minutes=minutes))


# -- S-102-4, S-102-5: another holder's live claim takes its subject


def replace_claims(launch: Launch, claims: Claimed) -> Launch:
    return Launch(
        launch.fingerprint,
        launch.session,
        launch.at,
        launch.process,
        launch.deaths,
        launch.item,
        launch.stopped,
        launch.credential,
        launch.sandboxed,
        claims,
    )


# -- S-102-7: cursor.json's claims_until


def test_s102_7_a_cursor_without_claims_until_loads_and_saves_as_before(checkout: Git) -> None:
    path = state_dir(checkout) / CURSOR
    save_cursor(path, Cursor(NOW, "sig"))
    assert json.loads(path.read_text()) == {"at": NOW.isoformat(), "signature": "sig"}
    assert load_cursor(path) == Cursor(NOW, "sig")


# -- S-102-9: renewal while the session works, release once it ended


def working(git: Git, claims: Claimed) -> None:
    """gate.json naming a headless session of the gate, launched 10 minutes ago, with claims"""
    last = Launch("f", str(EARLIER), NOW - dt.timedelta(minutes=10), Process(PID, STARTED), item="NEW #842")
    save_launch(state_dir(git) / RECORD, replace_claims(last, claims))


def test_s102_9_gate_json_refuses_malformed_claims(checkout: Git) -> None:
    path = state_dir(checkout) / RECORD
    working(checkout, Claimed(Holder(GATE), (842,), until(30).value))
    data = json.loads(path.read_text())
    for bad in (
        {"holder": GATE, "numbers": [], "until": NOW.isoformat()},  # no number
        {"holder": " x", "numbers": [1], "until": NOW.isoformat()},  # no holder
        {"holder": GATE, "numbers": [1], "until": (NOW + dt.timedelta(seconds=5)).isoformat()},  # not to the minute
        {"holder": GATE, "numbers": [1]},
    ):
        path.write_text(json.dumps(data | {"claims": bad}), encoding="utf-8")
        with pytest.raises(ShipmillError, match="malformed"):
            load_launch(path)
