"""Spec 136 (#2581): a LAUNCH tick's ticks.jsonl line keeps waits, when each subject it handed
(or each item it handed without subjects) became ready, read from what the tick already read,
and the whole seconds from then to its session's start; the journal reads them back strictly"""

import datetime as dt
import json
from pathlib import Path

import pytest

from shipmill import history
from shipmill.domain.gate.launch import Launch, Process
from shipmill.domain.gate.launched import SessionBegun, waits
from shipmill.errors import ReleaseError

from .test_gate_walk import NOW
from .test_history import launch_line

HOUR = dt.timedelta(hours=1)


# -- S-136-6: the seconds to the session's start


def test_s136_6_a_wait_counts_whole_seconds_and_a_ready_time_after_the_start_reads_as_it() -> None:
    ready = history.Ready("abc", 3, NOW, history.WaitFrom.UPDATED)
    assert ready.wait(NOW + dt.timedelta(seconds=95.9)).seconds == 95
    late = history.Ready("abc", 3, NOW + HOUR, history.WaitFrom.UPDATED).wait(NOW)
    assert (late.ready, late.seconds) == (NOW, 0)


def test_s136_6_a_launch_without_a_process_start_counts_to_its_ticks_end() -> None:
    ready = [history.Ready(s, None, NOW, history.WaitFrom.SEEN) for s in ("run", "gone", "attached")]
    starts = [SessionBegun(s, NOW + dt.timedelta(seconds=10)) for s in ("run", "gone", "attached")]
    item = "ISSUES NEW romamo/demo"
    launches = [
        Launch(item, "run", NOW, Process(1, "Tue Oct  6 10:09:01 2026")),
        Launch(item, "gone", NOW, Process(2, None)),  # gone before its start was read
        Launch(item, "attached", NOW, None),  # an interactive launch
    ]
    timed = {one.session for one in launches if one.process is not None and one.process.started is not None}
    found = waits(ready, starts, timed, NOW + dt.timedelta(seconds=40))
    assert [w.seconds for w in found] == [10, 40, 40]


# -- S-136-7: the journal reads waits strictly


def test_s136_7_a_line_without_waits_reads_as_one_with_none(tmp_path: Path) -> None:
    history.append(tmp_path / history.TICKS, launch_line("abc", NOW))
    [line] = history.load_ticks(tmp_path / history.TICKS)
    assert line.waits == ()


GOOD = {"session": "abc", "subject": 12, "ready": NOW.isoformat(), "from": "updated", "seconds": 95}


@pytest.mark.parametrize(
    "waits",
    [
        {"session": "abc"},
        [{k: v for k, v in GOOD.items() if k != "from"}],
        [GOOD | {"extra": 1}],
        [GOOD | {"from": "later"}],
        [GOOD | {"seconds": -1}],
        [GOOD | {"seconds": 1.5}],
        [GOOD | {"seconds": True}],
        [GOOD | {"session": "other"}],
        [GOOD | {"ready": "2026-12-01T09:15:00"}],
        [GOOD | {"subject": "12"}],
    ],
)
def test_s136_7_a_malformed_waits_fails_naming_its_line(tmp_path: Path, waits: object) -> None:
    path = tmp_path / history.TICKS
    history.append(path, launch_line("abc", NOW) | {history.WAITS: [GOOD]})
    history.append(path, launch_line("abc", NOW) | {history.WAITS: waits})
    with pytest.raises(ReleaseError, match="line 2 is malformed"):
        history.load_ticks(path)


def test_s136_7_a_wait_of_a_session_the_launches_key_names_reads(tmp_path: Path) -> None:
    line = launch_line("abc", NOW) | {
        "launches": [{"session": "abc", "item": None}, {"session": "def", "item": None}],
        history.WAITS: [GOOD, GOOD | {"session": "def", "subject": None, "from": "seen"}],
    }
    history.append(tmp_path / history.TICKS, line)
    [read] = history.load_ticks(tmp_path / history.TICKS)
    assert [(w.session, w.subject, w.source) for w in read.waits] == [
        ("abc", 12, history.WaitFrom.UPDATED),
        ("def", None, history.WaitFrom.SEEN),
    ]
    assert json.loads(json.dumps(read.waits[0].record())) == GOOD
