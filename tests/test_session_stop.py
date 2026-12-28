"""The gate's stop of a session that waited on the user too long (spec 003), as an operation"""

import datetime as dt
from pathlib import Path

import pytest

from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.session_launch import Session
from shipmill.domain.gate.session_waits import Wait
from shipmill.ops.session_stop import attend
from shipmill.policy.agents import AgentsConfig
from shipmill.store.session_waits import WaitingFile

NOW = dt.datetime(2026, 10, 27, 12, tzinfo=dt.UTC)
OLD = Wait(NOW - dt.timedelta(minutes=30), None)
LIMIT = AgentsConfig(prompt="/t", prs=False, retry_hours=24, max_wait_minutes=30)


def blocked(name: str) -> Session:
    return Session(name, name, None, "blocked")


@pytest.fixture
def record(tmp_path: Path) -> WaitingFile:
    kept = WaitingFile(tmp_path / "waiting.json")
    kept.save({"a": OLD, "b": OLD, "gone": OLD})
    return kept


def test_a_session_at_the_limit_is_stopped_and_its_wait_dropped(record: WaitingFile) -> None:
    stopped: list[str] = []
    waiting = attend(record, [blocked("a"), blocked("new")], lambda: LIMIT, NOW, False, stopped.append)
    assert stopped == ["a"]
    assert [(str(w.session), w.stopped) for w in waiting] == [("a", True), ("new", False)]
    assert record.load() == {"new": Wait(NOW, None)}


# proves: S-003-13
def test_a_failed_stop_keeps_every_wait_for_the_next_tick(record: WaitingFile) -> None:
    def stop(session: str) -> None:
        raise ShipmillError(f"no stop of {session}")

    with pytest.raises(ShipmillError, match="no stop of a"):
        attend(record, [blocked("a"), blocked("b")], lambda: LIMIT, NOW, False, stop)
    assert record.load() == {"a": OLD, "b": OLD}


# proves: S-003-14
@pytest.mark.parametrize("sessions", [[], [blocked("a")]], ids=["none blocked", "one at the limit"])
def test_a_dry_run_stops_nothing_and_writes_nothing(record: WaitingFile, sessions: list[Session]) -> None:
    stopped: list[str] = []
    attend(record, sessions, lambda: LIMIT, NOW, True, stopped.append)
    assert stopped == []
    assert record.load() == {"a": OLD, "b": OLD, "gone": OLD}


# proves: S-003-3
def test_with_none_blocked_the_record_goes_and_the_config_is_not_read(record: WaitingFile) -> None:
    def config() -> AgentsConfig:
        raise AssertionError("the config was read")

    assert attend(record, [], config, NOW, False, lambda session: None) == ()
    assert not record.path.exists()
