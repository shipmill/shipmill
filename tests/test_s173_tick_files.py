"""Spec 173, slice 16: the state files a tick keeps for people and for the next tick: the sessions and the items that
wait, the tools a session was denied, the questions limit, and the candidates the start predicate held. That a file's
bytes are the last release's, and a malformed one is refused, is `test_s173_state_files.py`'s. `holds` names the old
whole-tick cases each test holds"""

import json
from collections.abc import Sequence
from dataclasses import dataclass, replace
from pathlib import Path

import pytest

from shipmill.domain.gate.session_launch import Session
from shipmill.domain.gate.session_waits import Asked
from shipmill.domain.gate.walk_records import HELD_TIER, WAITING_TIER, Questions, StartHeld
from shipmill.domain.items.clause import Clause
from shipmill.ops.session_stop import attend
from shipmill.store.session_waits import WaitingFile, ask, denied_step
from shipmill.store.walk_records import HELD, QUESTIONS, keep_held, keep_questions, load_held, load_questions

from .old_cases import holds
from .tick_world import HOUR, NOW, config, listed


def entry(hours_ago: float, notified: float | None = None) -> dict[str, str | None]:
    told = None if notified is None else (NOW - notified * HOUR).isoformat()
    return {"since": (NOW - hours_ago * HOUR).isoformat(), "notified": told}


def on_disk(path: Path) -> object:
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None


# -- waiting.json, the sessions that wait on the user. `test_session_stop.py` holds the stops and the dry run


def waiting(
    path: Path, sessions: Sequence[Session], minutes: int = 15, dry_run: bool = False
) -> list[tuple[str, int, bool]]:
    """What a tick reports of them: the session, the minutes it waited, and whether it was stopped"""
    agents = replace(config(), max_wait_minutes=minutes)
    stopped: list[str] = []
    found = attend(WaitingFile(path), sessions, lambda: agents, NOW, dry_run, stopped.append)
    assert stopped == ([] if dry_run else [w.session for w in found if w.stopped])
    return [(w.session, w.waited_minutes, w.stopped) for w in found]


@holds(
    "test_gate_waiting::test_s003_4",
    "test_gate_waiting::test_s003_5",
    "test_gate_waiting::test_s003_7",
    "test_gate_waiting::test_s003_9_an_entry",
    "test_gate_waiting::test_2487",
)
def test_a_waiting_sessions_time_starts_at_the_first_tick_that_saw_it_and_goes_with_it(tmp_path: Path) -> None:
    path = tmp_path / "waiting.json"
    path.write_text(json.dumps({"a": entry(0.1, notified=0.1), "gone": entry(9)}), encoding="utf-8")
    assert waiting(path, [listed("a", "blocked"), listed("b", "blocked"), listed("c")]) == [
        ("a", 6, False),
        ("b", 0, False),
    ]
    assert on_disk(path) == {"a": entry(0.1, notified=0.1), "b": entry(0)}


@holds("test_gate_waiting::test_s003_11")
@pytest.mark.parametrize(
    ("limit", "stops"), [(30, True), (31, False), (0, False)], ids=["at it", "under it", "no limit"]
)
def test_a_session_is_stopped_once_it_waited_max_wait_minutes(tmp_path: Path, limit: int, stops: bool) -> None:
    path = tmp_path / "waiting.json"
    path.write_text(json.dumps({"a": entry(0.5)}), encoding="utf-8")
    assert waiting(path, [listed("a", "blocked")], limit) == [("a", 30, stops)]
    assert on_disk(path) == ({} if stops else {"a": entry(0.5)})


# -- needs-decision.json, the items that wait on the maintainer


@holds(
    "test_gate_decisions::test_s005_12_a_new",
    "test_gate_decisions::test_2487",
    "test_gate_decisions::test_s005_13_a_dry_run_writes",
)
@pytest.mark.parametrize("dry_run", [False, True])
def test_an_item_keeps_the_time_it_was_first_seen_waiting(tmp_path: Path, dry_run: bool) -> None:
    path = tmp_path / "needs-decision.json"
    before = {"5": entry(1), "7": entry(3, notified=3)}
    path.write_text(json.dumps(before), encoding="utf-8")
    assert ask(path, (7, 9), NOW, dry_run) == (Asked(7, NOW - 3 * HOUR, 3), Asked(9, NOW, 0))
    assert on_disk(path) == (before if dry_run else {"7": entry(3, notified=3), "9": entry(0)})


@holds("test_gate_decisions::test_s005_13_the_file", "test_gate_decisions::test_s005_13_a_dry_run_leaves")
@pytest.mark.parametrize("dry_run", [False, True])
def test_with_no_item_waiting_the_record_goes(tmp_path: Path, dry_run: bool) -> None:
    path = tmp_path / "needs-decision.json"
    path.write_text(json.dumps({"7": entry(1)}), encoding="utf-8")
    assert ask(path, (), NOW, dry_run) == ()
    assert path.exists() is dry_run


# -- denied.json, the tools a session was denied


@dataclass(frozen=True, slots=True)
class Denial:
    tool: str
    command: str


@holds(
    "test_gate_outside_ends::test_2487",
    "test_gate_outside_ends::test_s095_7_a_denied",
    "test_gate_outside_ends::test_s095_7_a_dead",
)
@pytest.mark.parametrize("dry_run", [False, True])
def test_a_denied_tool_is_recorded_and_said_once(tmp_path: Path, dry_run: bool) -> None:
    denials = [Denial("Bash", "rm -rf tmp"), Denial("WebFetch", "https://example.com")]

    def step(session: str | None, found: list[Denial]) -> tuple[str, ...]:
        return denied_step(tmp_path, session, lambda state, name: found, NOW, dry_run)

    assert step(None, denials) == ()
    first = step("s1", denials)
    verb = "would record" if dry_run else "recorded"
    assert [line.split(":")[0] for line in first] == [f"{verb} denied"] * 2
    assert "session s1 was denied Bash (rm -rf tmp)" in first[0]
    again = step("s2", [Denial("Bash", "git push"), Denial("Read", "/x")])
    assert len(again) == (2 if dry_run else 1)
    kept = on_disk(tmp_path / "denied.json")
    if dry_run:
        assert kept is None
    else:
        assert isinstance(kept, dict) and {t: e["session"] for t, e in kept.items()} == {
            "Bash": "s1",
            "Read": "s2",
            "WebFetch": "s1",
        }


# -- questions.json and held.json, what a walk held back


REACHED = Questions(2, (8, 12), (7,))


@holds("test_questions_limit::test_s120_7_a_dry_run", "test_questions_limit::test_s120_7_a_walk_that_stops")
@pytest.mark.parametrize(
    ("limit", "walked", "found", "kept"),
    [
        (2, (WAITING_TIER,), Questions(2, (8, 9)), Questions(2, (8, 9))),
        (2, (WAITING_TIER,), None, None),
        (2, (1,), None, None),
        (2, (), None, REACHED),
        (3, (), None, None),
        (None, (), None, None),
    ],
    ids=["reached", "not reached", "stopped above", "no walk", "another limit", "no limit"],
)
def test_the_limit_on_record_is_the_last_walks_while_the_config_sets_it(
    tmp_path: Path, limit: int | None, walked: tuple[int, ...], found: Questions | None, kept: Questions | None
) -> None:
    path = tmp_path / QUESTIONS
    keep_questions(tmp_path, 2, (WAITING_TIER,), REACHED, False)
    keep_questions(tmp_path, limit, walked, found, True)
    assert load_questions(path) == REACHED  # a dry run leaves it
    keep_questions(tmp_path, limit, walked, found, False)
    assert load_questions(path) == kept


@holds(
    "test_gate_held::test_s130_14_a_dry_run",
    "test_gate_held::test_s130_14_a_walk",
    "test_gate_held::test_s130_14_a_tick",
)
@pytest.mark.parametrize(
    ("walked", "again", "kept"),
    [((HELD_TIER,), True, True), ((HELD_TIER,), False, False), ((1,), False, None), ((), False, None)],
    ids=["held one", "held none", "tier 6 unread", "no walk"],
)
def test_the_held_candidates_on_record_are_the_last_walks_that_read_tier_6(
    tmp_path: Path, walked: tuple[int, ...], again: bool, kept: bool | None
) -> None:
    """kept: whether the later walk's stand; None while the earlier one's do"""
    first, later = StartHeld(((7, (Clause.QUESTIONS,)),)), StartHeld(((9, (Clause.CLAIM,)),))
    keep_held(tmp_path, (HELD_TIER,), first, NOW - HOUR, False)
    found = later if again else None
    keep_held(tmp_path, walked, found, NOW, True)
    assert load_held(tmp_path / HELD) == (NOW - HOUR, first)
    keep_held(tmp_path, walked, found, NOW, False)
    assert load_held(tmp_path / HELD) == {True: (NOW, later), False: None, None: (NOW - HOUR, first)}[kept]
