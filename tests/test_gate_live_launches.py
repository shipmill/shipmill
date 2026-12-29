"""Spec 116 (#2211): [agents] max_sessions, and gate.json recording every live launch, each one
checked on its own every tick. The process table, the stop, and GitHub's claim refs are injected,
so no test signals a process it didn't start"""

import datetime as dt
import json
import os
import tomllib
import uuid
from collections.abc import Callable
from pathlib import Path

import pytest

from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.claim import Holder, Until
from shipmill.domain.gate.gate_records import LIVE
from shipmill.domain.gate.launch import Claimed, Launch, Launches, Process
from shipmill.host.git import Git, state_dir
from shipmill.policy.agents import AgentsConfig, read_agents
from shipmill.policy.table import Table
from shipmill.store.launches import RECORD, load_launch, load_launches, save_launch, save_launches
from shipmill.store.session_log import SessionLog

from .test_gate_headless import STARTED
from .test_gate_walk import NOW
from .test_sandbox_launch import checkout

# the fixture, imported for the tests below: a clone with a commit, since a launch above
# max_sessions 1 adds a worktree at it (S-116-10)
__all__ = ["checkout"]

NEWEST = uuid.UUID("11111111-1111-4111-8111-111111111111")
OTHER = uuid.UUID("22222222-2222-4222-8222-222222222222")
PIDS = {NEWEST: 5001, OTHER: 5002}
MINUTE = dt.timedelta(minutes=1)


def parsed(text: str) -> AgentsConfig:
    return read_agents(Table(tomllib.loads('[agents]\nprompt = "/t"\n' + text), "shipmill.toml").table("agents"))


def launch(session: uuid.UUID, item: str, *, claims: Claimed | None = None, worktree: Path | None = None) -> Launch:
    """A headless launch of session 20 minutes before NOW"""
    process = Process(PIDS[session], STARTED)
    return Launch(f"f-{item}", str(session), NOW - 20 * MINUTE, process, item=item, claims=claims, worktree=worktree)


def holder(session: uuid.UUID) -> Holder:
    return Holder(f"gate {session}")


def until(minutes: int) -> Until:
    return Until.at(NOW + dt.timedelta(minutes=minutes))


def running(*alive: uuid.UUID) -> Callable[[int], str | None]:
    """A process table where the processes of alive run, every other pid gone"""
    pids = {PIDS[s] for s in alive}

    def read(pid: int) -> str | None:
        return STARTED if pid in pids else None

    return read


def logged(git: Git, session: uuid.UUID, *events: object, at: dt.datetime) -> None:
    """session's stream-json log of events, last written at at"""
    log = SessionLog.of(state_dir(git), str(session)).path
    log.parent.mkdir(parents=True, exist_ok=True)
    log.write_text("".join(json.dumps(e) + "\n" for e in events), encoding="utf-8")
    os.utime(log, (at.timestamp(), at.timestamp()))


def raw(git: Git) -> dict[str, object]:
    found = json.loads((state_dir(git) / RECORD).read_text(encoding="utf-8"))
    assert isinstance(found, dict)
    return found


# -- S-116-1: the cap


def test_s116_1_max_sessions_defaults_to_1_and_reads_1_to_8() -> None:
    assert parsed("").max_sessions == 1
    assert [parsed(f"max_sessions = {n}\n").max_sessions for n in range(1, 9)] == list(range(1, 9))


@pytest.mark.parametrize(
    ("value", "message"),
    [
        ("0", "max_sessions must be in 1..8, got 0"),
        ("9", "max_sessions must be in 1..8, got 9"),
        ("-1", "max_sessions must be in 1..8, got -1"),
        ('"2"', "max_sessions must be an integer, got '2'"),
        ("2.0", "max_sessions must be an integer, got 2.0"),
        ("true", "max_sessions must be an integer, got True"),
    ],
)
def test_s116_1_the_config_refuses_max_sessions_that_isnt_an_integer_from_1_to_8(value: str, message: str) -> None:
    with pytest.raises(ShipmillError, match=message):
        parsed(f"max_sessions = {value}\n")


# -- S-116-3: gate.json holds the newest launch as today's object, and live


def test_s116_3_live_holds_every_other_launch_each_with_its_worktree_and_reads_back(checkout: Git) -> None:
    path = state_dir(checkout) / RECORD
    tree = checkout.root.absolute()
    newest, other = launch(NEWEST, "NEW #842", worktree=tree), launch(OTHER, "NEW #900", worktree=tree)

    save_launches(path, Launches(newest, (other,)))

    data = raw(checkout)
    assert data["session"] == str(NEWEST) and data["worktree"] == str(tree)
    entries = data[LIVE]
    assert isinstance(entries, list) and [e["session"] for e in entries] == [str(OTHER)]
    assert entries[0]["worktree"] == str(tree) and entries[0]["pid"] == PIDS[OTHER]
    assert load_launches(path) == Launches(newest, (other,))
    assert load_launch(path) == newest
    save_launch(path, newest)  # rewriting the newest, as a renewal does, keeps live
    assert load_launches(path) == Launches(newest, (other,))


def test_s116_3_a_gate_json_written_before_spec_116_reads_as_one_launch(checkout: Git) -> None:
    path = state_dir(checkout) / RECORD
    path.parent.mkdir(parents=True, exist_ok=True)
    before = {
        "fingerprint": "f",
        "session": str(NEWEST),
        "item": "NEW #842",
        "at": (NOW - 20 * MINUTE).isoformat(),
        "mode": "headless",
        "pid": PIDS[NEWEST],
        "started": STARTED,
    }
    path.write_text(json.dumps(before), encoding="utf-8")

    found = load_launches(path)

    newest = Launch("f", str(NEWEST), NOW - 20 * MINUTE, Process(PIDS[NEWEST], STARTED), item="NEW #842")
    assert found == Launches(newest, None) and found.others == ()
    assert load_launch(path) == newest


@pytest.mark.parametrize(
    "live",
    [
        {"not": "a list"},
        [{"fingerprint": "f", "session": "x", "at": NOW.isoformat()}],  # an interactive launch
        "same session",
    ],
)
def test_s116_3_gate_json_refuses_a_malformed_live(checkout: Git, live: object) -> None:
    path = state_dir(checkout) / RECORD
    save_launch(path, launch(NEWEST, "NEW #842"))
    data = raw(checkout)
    entries = [{k: v for k, v in data.items()}] if live == "same session" else live
    path.write_text(json.dumps(data | {LIVE: entries}), encoding="utf-8")
    with pytest.raises(ShipmillError, match="malformed"):
        load_launches(path)


def test_a_save_never_writes_over_the_gate_json_a_reader_holds(checkout: Git) -> None:
    path = state_dir(checkout) / RECORD
    save_launch(path, launch(OTHER, "NEW #900"))
    before = path.read_text(encoding="utf-8")
    with path.open(encoding="utf-8") as reader:
        save_launches(path, Launches(launch(NEWEST, "NEW #842"), (launch(OTHER, "NEW #900"),)))
        assert reader.read() == before  # the whole old record: the new one is moved into its place
    assert load_launches(path) == Launches(launch(NEWEST, "NEW #842"), (launch(OTHER, "NEW #900"),))
    assert not list(path.parent.glob("*.tmp")) and not list(path.parent.glob(".*.tmp"))


@pytest.mark.parametrize(
    ("change", "why"),
    [
        ({"at": "2026-12-01T10:00:00"}, "at has no time zone"),
        ({"at": 5}, "at must be a timestamp string"),
        ({"fingerprint": None}, "fingerprint must be a string"),
        ({"session": 5}, "session must be a string"),
        ({"session": None}, "session must be a string"),
        ({"credential": "../../escaped"}, "credential"),  # it names a file of the host's pauses (S-089-5)
    ],
)
def test_gate_json_refuses_a_launch_whose_time_or_names_are_malformed(
    checkout: Git, change: dict[str, object], why: str
) -> None:
    path = state_dir(checkout) / RECORD
    path.parent.mkdir(parents=True, exist_ok=True)
    interactive = {"fingerprint": "f", "session": "s1", "at": NOW.isoformat()}
    path.write_text(json.dumps(interactive | change), encoding="utf-8")
    with pytest.raises(ShipmillError, match=why):
        load_launches(path)


def test_a_malformed_gate_json_is_kept_not_deleted(checkout: Git) -> None:
    """It names the sessions still running, so its fix checks them first and moves it aside"""
    path = state_dir(checkout) / RECORD
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("[]\n", encoding="utf-8")
    with pytest.raises(ShipmillError, match="gate.json is malformed") as raised:
        load_launches(path)
    assert "delete" not in str(raised.value) and "still run" in str(raised.value)
    assert raised.value.fix == f"check that no session {path} names still runs, then mv {path} {path}.malformed"
