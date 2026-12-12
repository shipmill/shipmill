"""Spec 136 (#2581): a LAUNCH tick's ticks.jsonl line keeps waits, when each subject it handed
(or each item it handed without subjects) became ready, read from what the tick already read,
and the whole seconds from then to its session's start; the journal reads them back strictly"""

import datetime as dt
import json
from pathlib import Path
from typing import Any

import pytest

from shipmill import history
from shipmill.agents import AgentsConfig, Mode
from shipmill.errors import ReleaseError
from shipmill.findings import Finding
from shipmill.gate import Action, Launch, Process, SessionStart, state_dir, tick_waits
from shipmill.gitrepo import Git
from shipmill.item_list import Blocker, Listing
from shipmill.walk import HANDED, End, Hand, Handed, Head, Pull

from .test_gate_max_sessions import FIRST, NEW_TWO, SECOND, THIRD, ids, tick
from .test_gate_precheck import Forge, at
from .test_gate_precheck import tick as precheck_tick
from .test_gate_walk import INCIDENT, NEEDS_PR, NOW, REPO, Source, cfg
from .test_history import journal, launch_line, write_log
from .test_sandbox_launch import checkout
from .test_state_from_labels import Listed4, item

__all__ = ["checkout"]  # the fixture, imported for the tests below: a clone with a commit

SHA = "a" * 40
PRS = Finding("PRS_OPEN", REPO, "#3", False, ((3, SHA),), None)
BEGUN = NOW + dt.timedelta(seconds=95)  # the session's process start, after the tick's walk
OK = {"type": "result", "subtype": "success", "is_error": False}
HOUR = dt.timedelta(hours=1)


def headless(**keys: Any) -> AgentsConfig:
    return cfg(Mode.HEADLESS, stall_minutes=0, **keys)


def launched(git: Git, source: Source, agents: AgentsConfig, **flags: Any) -> dict[str, Any]:
    """A tick that launches, its process start read, at NOW: its ticks.jsonl line"""
    decision, _ = tick(git, source, agents, started=lambda pid: "x", clock=lambda: BEGUN, **flags)
    assert decision.action is Action.LAUNCH
    line: dict[str, Any] = journal(state_dir(git))[-1]
    return line


def wait(session: object, subject: int | None, ready: dt.datetime, source: str) -> dict[str, object]:
    seconds = (BEGUN - ready) // dt.timedelta(seconds=1)
    return {"session": str(session), "subject": subject, "ready": ready.isoformat(), "from": source, "seconds": seconds}


def handing(git: Git, hand: Hand) -> None:
    """handed.json with one hand of PRS_OPEN #3, as an earlier tick left it"""
    Handed({"PRS_OPEN #3": hand}).save(state_dir(git) / HANDED)


# -- S-136-1: the waits of a LAUNCH tick's line, and no other read


def test_s136_1_a_launch_line_carries_a_wait_per_subject_and_reads_nothing_more(checkout: Git) -> None:
    updated = NOW - 10 * dt.timedelta(minutes=1)
    source = Source({3: [PRS]}, pulls={3: Pull(Head(SHA, "SUCCESS"), updated)})
    line = launched(checkout, source, headless())
    assert line[history.WAITS] == [wait(FIRST, 3, updated, "updated")]
    assert line[history.WAITS][0]["seconds"] == 695  # 10 min before the tick, plus its 95 s walk
    # the change check, its tiers up to the item, and the first tick's sweep: nothing read for the waits
    assert source.reads == ["changes", "sweep", "tier 1", "tier 2", "tier 3"]
    [read] = history.load_ticks(state_dir(checkout) / history.TICKS)
    assert read.waits == (history.Wait(str(FIRST), 3, updated, history.WaitFrom.UPDATED, 695),)


def test_s136_1_each_session_a_tick_starts_has_its_waits_in_launch_order(checkout: Git) -> None:
    source = Source({1: [INCIDENT], 6: [NEW_TWO]})
    line = launched(checkout, source, headless(max_sessions=3), new_session=ids(FIRST, SECOND, THIRD))
    # the incident has no subjects, the issues no list read: each is ready at the tick's start
    assert line[history.WAITS] == [
        wait(FIRST, None, NOW, "seen"),
        wait(SECOND, 5, NOW, "seen"),
        wait(THIRD, 6, NOW, "seen"),
    ]
    later, _ = tick(
        checkout, source, headless(max_sessions=3), started=lambda pid: "x", now=NOW + HOUR, clock=lambda: NOW + HOUR
    )
    assert later.action is not Action.LAUNCH
    assert history.WAITS not in journal(state_dir(checkout))[-1]


# -- S-136-2: a pull request subject


MINUTE = dt.timedelta(minutes=1)
HANDED_AT = NOW - 25 * HOUR  # past retry_hours (24) by 1 h


@pytest.mark.parametrize(
    ("log_at", "updated", "ready", "expected"),
    [
        (NOW - 30 * MINUTE, NOW - 26 * HOUR, NOW - 30 * MINUTE, "session_end"),
        (NOW - 24 * HOUR, NOW - 26 * HOUR, NOW - HOUR, "due"),  # the replaced hand fell due 1 h ago
        (NOW - 24 * HOUR, NOW - 10 * MINUTE, NOW - 10 * MINUTE, "updated"),
        # its session left no log, so no session_end: it ended error, and fell due at its first backoff
        (None, NOW - 26 * HOUR, HANDED_AT + 15 * MINUTE, "due"),
    ],
)
def test_s136_2_a_pull_request_is_ready_at_the_latest_of_updated_session_end_and_due(
    checkout: Git, log_at: dt.datetime | None, updated: dt.datetime, ready: dt.datetime, expected: str
) -> None:
    handing(checkout, Hand("s0", HANDED_AT, Head("b" * 40, "SUCCESS")))  # its head moved since
    if log_at is not None:
        write_log(state_dir(checkout), "s0", OK, written=log_at)
    source = Source({3: [PRS]}, pulls={3: Pull(Head(SHA, "SUCCESS"), updated)})
    line = launched(checkout, source, headless())
    assert line[history.WAITS] == [wait(FIRST, 3, ready, expected)]


# -- S-136-3: an issue in spec 123's list read


@pytest.mark.parametrize(("closed", "expected"), [(NOW - HOUR, "blocker"), (NOW - 5 * HOUR, "updated")])
def test_s136_3_a_listed_issue_is_ready_at_the_latest_of_updated_and_its_blockers_close(
    checkout: Git, closed: dt.datetime, expected: str
) -> None:
    updated = NOW - 2 * HOUR
    blockers = (Blocker(REPO, 2, True, closed), Blocker(REPO, 4, True, closed - HOUR), Blocker(REPO, 8, False, None))
    source = Listed4({6: [NEEDS_PR]}, listed=Listing({7: item(7, updated=updated, blockers=blockers)}))
    line = launched(checkout, source, headless(state_labels=True))
    assert source.reads.count("list") == 1  # the walk's own list read, made once
    assert line[history.WAITS] == [wait(FIRST, 7, max(updated, closed), expected)]


def test_s136_3_a_listed_issue_whose_replaced_hand_fell_due_reads_due(checkout: Git) -> None:
    hand = Hand("s0", NOW - 25 * HOUR, ended=End.NO_GITHUB)  # no idle hand: handed again past retry_hours
    Handed({"ISSUES NEEDS_PR #7": hand}).save(state_dir(checkout) / HANDED)
    write_log(state_dir(checkout), "s0", OK, written=NOW - 24.5 * HOUR)
    source = Listed4({6: [NEEDS_PR]}, listed=Listing({7: item(7, updated=NOW - 26 * HOUR)}))
    line = launched(checkout, source, headless(state_labels=True))
    assert line[history.WAITS] == [wait(FIRST, 7, NOW - HOUR, "due")]


# -- S-136-4: handed again by the clock, nothing changed since


@pytest.mark.parametrize(
    ("hand", "due"),
    [
        # its error backoff's until passed
        (
            Hand(
                "s0",
                NOW - HOUR,
                Head(SHA, "SUCCESS"),
                ended=End.ERROR,
                errors=1,
                until=NOW - 5 * dt.timedelta(minutes=1),
            ),
            NOW - 5 * dt.timedelta(minutes=1),
        ),
        # retry_hours passed on a hand that can't read idle
        (Hand("s0", NOW - 25 * HOUR, Head(SHA, "SUCCESS"), ended=End.NO_GITHUB), NOW - HOUR),
        # its idle hand's wake after idle_days (7)
        (Hand("s0", NOW - 8 * 24 * HOUR, Head(SHA, "SUCCESS"), idle=True, ended=End.OK), NOW - 24 * HOUR),
    ],
    ids=["backoff", "retry_hours", "idle_days"],
)
def test_s136_4_a_subject_handed_again_by_the_clock_is_ready_when_its_hand_fell_due(
    checkout: Git, hand: Hand, due: dt.datetime
) -> None:
    handing(checkout, hand)
    write_log(state_dir(checkout), "s0", OK, written=hand.at + dt.timedelta(minutes=10))
    untouched = Pull(Head(SHA, "SUCCESS"), hand.at - HOUR)  # nothing on it changed since the hand
    source = Source({3: [PRS]}, pulls={3: untouched})
    line = launched(checkout, source, headless(idle_days=7))
    assert line[history.WAITS] == [wait(FIRST, 3, due, "due")]


# -- S-136-5: no read gives a time


def test_s136_5_an_item_is_ready_when_the_gate_first_saw_the_move_pending_in_precheck_json(checkout: Git) -> None:
    source, forge = Source(), Forge()
    ended = at(16) + dt.timedelta(seconds=30)
    precheck_tick(checkout, source, forge, NOW, clock=lambda: NOW)  # the first: it checks, with nothing to hand
    forge.head = "h2"
    seen = precheck_tick(checkout, source, forge, at(5), clock=lambda: at(5))  # moved, inside --every 15
    assert seen.action is Action.QUIET
    source.tiers[1], source.signature = [INCIDENT], "moved"
    decision = precheck_tick(checkout, source, forge, at(16), clock=lambda: ended)
    assert decision.action is Action.LAUNCH
    line: dict[str, Any] = journal(state_dir(checkout))[-1]
    # an interactive launch has no process start: it counts to its tick's end
    assert [(w["subject"], w["ready"], w["from"], w["seconds"]) for w in line[history.WAITS]] == [
        (None, at(5).isoformat(), "seen", 690)
    ]


def test_s136_5_without_a_pending_move_an_item_is_ready_at_the_ticks_start(checkout: Git) -> None:
    line = launched(checkout, Source({1: [INCIDENT]}), headless())
    assert line[history.WAITS] == [wait(FIRST, None, NOW, "seen")]


# -- S-136-6: the seconds to the session's start


def test_s136_6_a_wait_counts_whole_seconds_and_a_ready_time_after_the_start_reads_as_it() -> None:
    ready = history.Ready("abc", 3, NOW, history.WaitFrom.UPDATED)
    assert ready.wait(NOW + dt.timedelta(seconds=95.9)).seconds == 95
    late = history.Ready("abc", 3, NOW + HOUR, history.WaitFrom.UPDATED).wait(NOW)
    assert (late.ready, late.seconds) == (NOW, 0)


def test_s136_6_a_launch_without_a_process_start_counts_to_its_ticks_end() -> None:
    ready = [history.Ready(s, None, NOW, history.WaitFrom.SEEN) for s in ("run", "gone", "attached")]
    starts = [SessionStart(s, NOW + dt.timedelta(seconds=10)) for s in ("run", "gone", "attached")]
    item = "ISSUES NEW romamo/demo"
    launches = [
        Launch(item, "run", NOW, Process(1, "Tue Oct  6 10:09:01 2026")),
        Launch(item, "gone", NOW, Process(2, None)),  # gone before its start was read
        Launch(item, "attached", NOW, None),  # an interactive launch
    ]
    found = tick_waits(ready, starts, launches, NOW + dt.timedelta(seconds=40))
    assert [w["seconds"] for w in found] == [10, 40, 40]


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
