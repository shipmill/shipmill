"""Spec 129 (S-129-1): a tick whose walk read tier 6 keeps in its ticks.jsonl line how many open
issues each triage state held, counts alone"""

import datetime as dt
import functools
import json
from pathlib import Path

import pytest

from shipmill import history, triage_states
from shipmill.domain.gate.gate_records import Action, TickRecord, WalkRun
from shipmill.domain.items import triage_patch
from shipmill.errors import ReleaseError
from shipmill.store import triage_snapshot
from shipmill.store.gate_snapshot import SNAPSHOT

from .tick_parts import Decision, history_step

NOW = dt.datetime(2026, 12, 1, 9, 15, tzinfo=dt.UTC)
LATER = NOW + dt.timedelta(seconds=40)
FLAGS = ["--trusted-only"]
SECRET = "Leaked secret title"
NOTE = "leaked note text"


def reading(number: int, state: str) -> dict[str, object]:
    """One open issue's kept tier 6 reading, as triage_state.py --patch writes it"""
    return {
        "number": number,
        "state": state,
        "title": f"{SECRET} {number}",
        "note": f"{NOTE} {number}",
        "links": [],
        "due": None,
        "updated": "2026-11-30T08:00:00Z",
    }


def write_snapshot(state: Path, readings: list[dict[str, object]], reconciled: dt.datetime = NOW) -> Path:
    path = state / SNAPSHOT
    path.write_text(
        json.dumps(
            {
                "flags": FLAGS,
                "triage": {str(r["number"]): r for r in readings},
                "inputs": "0123456789abcdef",
                "reconciled": reconciled.isoformat(),
                "read": reconciled.isoformat(),
            }
        ),
        encoding="utf-8",
    )
    return path


def walked(state: Path, tiers: tuple[int, ...], action: Action = Action.QUIET) -> dict[str, object]:
    """Run history_step for a tick whose walk read tiers, and return the line it wrote"""
    record = TickRecord(NOW, action.value, "walked", None, None)
    decision = Decision(action, "walked", (), walk=WalkRun(True, tiers, False))
    assert history_step(state, record, LATER, decision, None) is None
    lines = (state / history.TICKS).read_text(encoding="utf-8").splitlines()
    return dict(json.loads(lines[-1]))


def test_s129_1_a_full_tier_6_read_writes_each_states_count(tmp_path: Path) -> None:
    write_snapshot(tmp_path, [reading(1, "NEW"), reading(2, "BLOCKED"), reading(3, "NEW"), reading(4, "TRIAGED")])
    line = walked(tmp_path, (1, 2, 3, 4, 5, 6))
    assert line[history.STATES] == {"BLOCKED": 1, "NEW": 2, "TRIAGED": 1}
    [read] = history.load_ticks(tmp_path / history.TICKS)
    assert read.states == {"BLOCKED": 1, "NEW": 2, "TRIAGED": 1}


def test_s129_1_a_patched_read_counts_the_merged_readings_not_the_patch(tmp_path: Path) -> None:
    """triage_state.py's own patch merge: #1 read again as TRIAGED, #2 closed, #3 kept, #5 new;
    the line counts every open issue after the read, not only the two it read again"""
    path = write_snapshot(tmp_path, [reading(1, "NEW"), reading(2, "BLOCKED"), reading(3, "BLOCKED")])
    data, stored = triage_snapshot.load(path)
    assert stored is not None
    later = NOW + dt.timedelta(minutes=10)
    patch = triage_patch.Patch(
        functools.partial(triage_snapshot.replace, path), data, stored, FLAGS, stored.inputs, {1, 5}, {2}, later
    )
    assert patch.patched
    patch.rows({1: reading(1, "TRIAGED"), 5: reading(5, "NEW")}, lambda _: None)
    line = walked(tmp_path, (6,))
    assert line[history.STATES] == {"BLOCKED": 1, "NEW": 1, "TRIAGED": 1}


def test_s129_1_the_line_names_no_number_title_or_note(tmp_path: Path) -> None:
    write_snapshot(tmp_path, [reading(4211, "NEW"), reading(4212, "REVISIT")])
    states = walked(tmp_path, (6,), Action.LAUNCH)[history.STATES]
    assert isinstance(states, dict)
    assert set(states) <= set(triage_states.states())
    assert all(type(count) is int for count in states.values())
    text = json.dumps(states)
    assert SECRET not in text and NOTE not in text and "4211" not in text and "4212" not in text


@pytest.mark.parametrize("tiers", [(), (1, 2, 3), (1, 2, 3, 4, 5, 7)])
def test_s129_1_a_tick_that_read_no_tier_6_writes_no_states(tmp_path: Path, tiers: tuple[int, ...]) -> None:
    write_snapshot(tmp_path, [reading(1, "NEW")])
    assert history.STATES not in walked(tmp_path, tiers)
    [read] = history.load_ticks(tmp_path / history.TICKS)
    assert read.states is None


def test_s129_1_a_tick_that_walked_nothing_writes_no_states(tmp_path: Path) -> None:
    write_snapshot(tmp_path, [reading(1, "NEW")])
    record = TickRecord(NOW, "QUIET", "no change", None, None)
    assert history_step(tmp_path, record, LATER, Decision(Action.QUIET, "no change", ()), None) is None
    [line] = (tmp_path / history.TICKS).read_text(encoding="utf-8").splitlines()
    assert history.STATES not in json.loads(line)


def test_s129_1_no_open_issue_writes_an_empty_states(tmp_path: Path) -> None:
    write_snapshot(tmp_path, [])
    assert walked(tmp_path, (6,))[history.STATES] == {}


@pytest.mark.parametrize("content", [None, "not json", json.dumps({"flags": FLAGS}), json.dumps({"triage": {"1": {}}})])
def test_s129_1_a_snapshot_without_readings_writes_no_states(tmp_path: Path, content: str | None) -> None:
    """snapshot.json is a cache (N-2): one that keeps no readings counts none, and the tick's line goes in"""
    if content is not None:
        (tmp_path / SNAPSHOT).write_text(content, encoding="utf-8")
    line = walked(tmp_path, (6,))
    assert history.STATES not in line and line["action"] == "QUIET"


def test_s129_1_history_reads_lines_with_and_without_states(tmp_path: Path) -> None:
    base = {"at": NOW.isoformat(), "ended": LATER.isoformat(), "action": "QUIET", "reason": "r"}
    history.append(tmp_path / history.TICKS, base)
    history.append(tmp_path / history.TICKS, base | {history.STATES: {"NEW": 3}})
    old, new = history.load_ticks(tmp_path / history.TICKS)
    assert (old.states, new.states) == (None, {"NEW": 3})


@pytest.mark.parametrize("states", [[], {"NEW": 0}, {"NEW": "3"}, {"NEW": True}, {"": 1}])
def test_s129_1_a_malformed_states_fails_naming_the_line(tmp_path: Path, states: object) -> None:
    line = {"at": NOW.isoformat(), "ended": LATER.isoformat(), "action": "QUIET", "reason": "r", "states": states}
    history.append(tmp_path / history.TICKS, line)
    with pytest.raises(ReleaseError, match="line 1 is malformed"):
        history.load_ticks(tmp_path / history.TICKS)
