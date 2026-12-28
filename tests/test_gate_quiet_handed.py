"""Spec 138 (#2633): a QUIET line names the pull requests failing CI, conflicting, or waiting to
land that handed.json holds a hand for, and until when, and tick.json's in_flight carries them,
read from handed.json and the config alone"""

import datetime as dt
import json
from pathlib import Path

import pytest

from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.gate_records import (
    End,
    Hand,
    Handed,
    HandedPull,
    HandWhy,
    InFlight,
    Landed,
    TickRecord,
    handed_pulls,
)
from shipmill.domain.gate.gate_session import GateSession
from shipmill.domain.reference import ItemRef
from shipmill.store.gate_records import TICK, save_tick

from .test_gate_walk import NOW
from .tick_parts import load_tick

# the fixture, imported for the tests below: a clone with a commit, which a launch above
# max_sessions 1 needs (S-116-10)

HOUR = dt.timedelta(hours=1)
RETRY = dt.timedelta(hours=24)  # cfg's retry_hours
LIB = ItemRef("other/lib", 5)


def held(hand: Hand, live: frozenset[str] = frozenset(), idle_days: int = 7) -> tuple[HandedPull, ...]:
    """The one pull request #774, failing CI, as hand holds it"""
    return handed_pulls((774,), Handed({"PRS_OPEN #774": hand}), live, NOW, RETRY, idle_days)


def due(hand: Hand, live: frozenset[str] = frozenset(), idle_days: int = 7) -> str | None:
    found = InFlight((), (), (774,), None, result=None).holding(
        Handed({"PRS_OPEN #774": hand}), live, NOW, RETRY, idle_days
    )
    return found.held(NOW)


# -- S-138-10: each branch of when a hand falls due


def test_s138_10_a_hand_falls_due_at_its_at_plus_retry_hours() -> None:
    assert held(Hand(GateSession("s1"), NOW - 2 * HOUR)) == (HandedPull(774, NOW + 22 * HOUR, HandWhy.RETRY),)
    assert due(Hand(GateSession("s1"), NOW - 2 * HOUR)) == "handed: #774 until 2026-10-28 10:00 UTC"


def test_s138_10_a_hand_with_a_backoff_falls_due_at_its_until_not_retry_hours() -> None:
    backoff = Hand(GateSession("s1"), NOW - HOUR, ended=End.ERROR, errors=1, until=NOW + dt.timedelta(minutes=15))
    assert held(backoff) == (HandedPull(774, NOW + dt.timedelta(minutes=15), HandWhy.RETRY),)
    assert due(backoff) == "handed: #774 until 12:15 UTC"


def test_s138_10_a_hand_whose_session_runs_is_held_while_it_runs() -> None:
    hand = Hand(GateSession("s1"), NOW - 30 * HOUR)  # past retry_hours: its live session holds it all the same
    assert held(hand, frozenset({"s1"})) == (HandedPull(774, None, HandWhy.RUNNING),)
    assert due(hand, frozenset({"s1"})) == "handed: #774 while its session runs"


def test_s138_10_an_idle_hand_that_waits_on_an_item_is_held_until_it_changes() -> None:
    hand = Hand(GateSession("s1"), NOW - 10 * 24 * HOUR, idle=True, waits=LIB)
    assert held(hand) == (HandedPull(774, None, HandWhy.IDLE, LIB),)
    assert due(hand) == "handed: #774 until other/lib#5 changes"


def test_s138_10_an_idle_hand_naming_nothing_falls_due_after_idle_days_until_handed_on_time() -> None:
    at = NOW - 2 * 24 * HOUR - 30 * dt.timedelta(minutes=1)
    assert held(Hand(GateSession("s1"), at, idle=True), idle_days=7) == (
        HandedPull(774, at + 7 * 24 * HOUR, HandWhy.IDLE),
    )
    assert due(Hand(GateSession("s1"), at, idle=True), idle_days=7) == "handed: #774 until 2026-11-01 11:30 UTC"
    # handed on time once (wake, S-092-5): it waits for a change after
    assert due(Hand(GateSession("s1"), at, idle=True, wake=True)) == "handed: #774 until it changes"
    assert held(Hand(GateSession("s1"), at, idle=True, wake=True)) == (HandedPull(774, None, HandWhy.IDLE),)


def test_s138_10_an_idle_hand_under_idle_days_0_is_never_handed_on_time_so_waits_for_a_change() -> None:
    assert due(Hand(GateSession("s1"), NOW - HOUR, idle=True), idle_days=0) == "handed: #774 until it changes"


def test_s138_10_a_hand_past_its_time_holds_nothing() -> None:
    assert held(Hand(GateSession("s1"), NOW - 25 * HOUR)) == ()
    assert due(Hand(GateSession("s1"), NOW - 25 * HOUR)) is None
    assert InFlight((), (), (774,), None, result=None).line(NOW).startswith("in flight: 1 fails CI (#774); ")


def test_s138_10_only_pull_requests_failing_conflicting_or_waiting_to_land_are_named() -> None:
    hands = Handed({f"PRS_OPEN #{n}": Hand(GateSession("s1"), NOW - HOUR) for n in (771, 772, 774, 775, 776, 912)})
    flight = InFlight(
        (771,),
        (772,),
        (774,),
        None,
        result=None,
        decision=(776,),
        conflicting=(775,),
        default_branch="main",
        drafts=(912,),
    )
    found = flight.holding(hands, frozenset(), NOW, RETRY, 7)
    assert [h.number for h in found.handed] == [772, 774, 775]  # not on CI, a decision, or a draft
    # an issue's hand, and a hand by fingerprint, name no pull request; a pull request with no hand is listed as before
    other = Handed(
        {"ISSUES NEW #774": Hand(GateSession("s1"), NOW - HOUR), "f-incident": Hand(GateSession("s1"), NOW - HOUR)}
    )
    assert InFlight((), (), (774, 777), None, result=None).holding(other, frozenset(), NOW, RETRY, 7).handed == (
        HandedPull(774, NOW + 23 * HOUR, HandWhy.RETRY),
    )
    assert InFlight((), (), (777,), None, result=None).holding(other, frozenset(), NOW, RETRY, 7).handed == ()


def test_s138_10_hands_group_by_when_they_fall_due_ordered_by_it_after_the_pull_request_groups() -> None:
    soon, later = (
        NOW - 24 * HOUR + 6 * HOUR + 8 * dt.timedelta(minutes=1),
        NOW - 15 * HOUR + 12 * dt.timedelta(minutes=1),
    )
    hands = Handed(
        {
            "PRS_OPEN #2521": Hand(GateSession("s1"), soon),
            "PRS_OPEN #2523": Hand(GateSession("s2"), soon + dt.timedelta(seconds=20)),  # the same minute
            "PRS_OPEN #2500": Hand(GateSession("s3"), later),  # a lower number, due later
            "PRS_OPEN #2540": Hand(GateSession("s4"), NOW - HOUR, idle=True, wake=True),
            "PRS_OPEN #2541": Hand(GateSession("s5"), NOW - HOUR, idle=True, waits=LIB),
            "PRS_OPEN #2542": Hand(GateSession("s6"), NOW - HOUR),
        }
    )
    flight = InFlight(
        (), (2542,), (2521, 2523), None, result=None, conflicting=(2500, 2540, 2541), default_branch="main"
    )
    found = flight.holding(hands, frozenset({"s6"}), NOW, RETRY, 7)
    assert found.line(NOW).startswith(
        "in flight: 1 waits to land (#2542), 2 fail CI (#2521, #2523), 3 conflict with main (#2500, #2540, #2541),"
        " handed: #2521, #2523 until 18:08 UTC; #2500 until 21:12 UTC; #2542 while its session runs;"
        " #2541 until other/lib#5 changes; #2540 until it changes; no landed pull request"
    )


def test_s138_10_a_hands_time_is_said_in_utc() -> None:
    plus_two = dt.timezone(dt.timedelta(hours=2))
    assert (
        due(Hand(GateSession("s1"), dt.datetime(2026, 10, 27, 10, 0, tzinfo=plus_two)))
        == "handed: #774 until 2026-10-28 08:00 UTC"
    )


def test_s138_10_the_newest_of_several_hands_on_one_pull_request_holds_it() -> None:
    hands = Handed(
        {
            "PRS_OPEN #774": Hand(GateSession("s1"), NOW - 25 * HOUR),
            "AGENT_DRAFT #774": Hand(GateSession("s2"), NOW - HOUR),
        }
    )
    assert handed_pulls((774,), hands, frozenset(), NOW, RETRY, 7) == (HandedPull(774, NOW + 23 * HOUR, HandWhy.RETRY),)


# -- S-138-11: tick.json's in_flight carries handed


def test_s138_11_tick_json_round_trips_handed_and_reads_one_written_before_it(tmp_path: Path) -> None:
    handed = (
        HandedPull(772, None, HandWhy.IDLE),
        HandedPull(774, NOW + HOUR, HandWhy.RETRY),
        HandedPull(775, None, HandWhy.RUNNING),
    )
    flight = InFlight((), (772,), (774, 775), Landed(770, NOW), result=None, handed=handed)
    record = TickRecord(NOW, "QUIET", "no change since x; in flight: ...", None, None, None, flight)
    path = tmp_path / TICK
    save_tick(path, record)
    assert load_tick(path) == record
    data = json.loads(path.read_text(encoding="utf-8"))
    del data["in_flight"]["handed"]  # a tick.json a shipmill before spec 138 wrote
    path.write_text(json.dumps(data), encoding="utf-8")
    loaded = load_tick(path)
    assert loaded is not None and loaded.in_flight == InFlight((), (772,), (774, 775), Landed(770, NOW), result=None)


@pytest.mark.parametrize(
    ("entry", "error"),
    [
        ({"number": 774, "until": None}, r"in_flight\.handed: expected exactly number, until, why, and waits or not"),
        ({"number": 774, "until": None, "why": "later"}, r"in_flight\.handed\.why must be one of retry, running, idle"),
        ({"number": "#774", "until": None, "why": "idle"}, r"in_flight\.handed\.number must be a pull request number"),
        ({"number": 774, "until": None, "why": "retry"}, "a hand held for retry falls due at a time"),
        ({"number": 774, "until": "soon", "why": "retry"}, "Invalid isoformat string: 'soon'"),
    ],
)
def test_s138_11_a_malformed_handed_entry_fails_tick_json(tmp_path: Path, entry: object, error: str) -> None:
    flight = InFlight((), (), (774,), None, result=None)
    path = tmp_path / TICK
    save_tick(path, TickRecord(NOW, "QUIET", "x", None, None, None, flight))
    data = json.loads(path.read_text(encoding="utf-8"))
    data["in_flight"]["handed"] = [entry]
    path.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(ShipmillError, match=error):
        load_tick(path)
