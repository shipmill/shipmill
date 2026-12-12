"""Spec 138 (#2633): a QUIET line names the pull requests failing CI, conflicting, or waiting to
land that handed.json holds a hand for, and until when, and tick.json's in_flight carries them,
read from handed.json and the config alone"""

import datetime as dt
import json
from dataclasses import dataclass
from pathlib import Path

import pytest

from shipmill.errors import ReleaseError
from shipmill.gate import TICK, HandedPull, HandWhy, InFlight, TickRecord, handed_pulls, load_tick, save_tick, state_dir
from shipmill.gitrepo import Git
from shipmill.walk import CURSOR_OVERLAP, HANDED, Changes, End, Flight, Hand, Handed, Landed, Waited

from .test_gate_in_flight import answering, in_flight_answer
from .test_gate_live_launches import NEWEST, running
from .test_gate_max_sessions import headless, one_live
from .test_gate_max_sessions import tick as live_tick
from .test_gate_precheck import Forge, first, paths
from .test_gate_precheck import tick as pre_tick
from .test_gate_tick_report import gate_line, ticked
from .test_gate_walk import LATER, NOW, REPO, Source, cfg, tick
from .test_sandbox_launch import checkout
from .test_status_picture import NOW as STATUS_NOW

# the fixture, imported for the tests below: a clone with a commit, which a launch above
# max_sessions 1 needs (S-116-10)
__all__ = ["checkout"]

HOUR = dt.timedelta(hours=1)
RETRY = dt.timedelta(hours=24)  # cfg's retry_hours
LIB = Waited("other/lib", 5)


def held(hand: Hand, live: frozenset[str] = frozenset(), idle_days: int = 7) -> tuple[HandedPull, ...]:
    """The one pull request #774, failing CI, as hand holds it"""
    return handed_pulls((774,), Handed({"PRS_OPEN #774": hand}), live, NOW, RETRY, idle_days)


def due(hand: Hand, live: frozenset[str] = frozenset(), idle_days: int = 7) -> str | None:
    found = InFlight((), (), (774,), None, None).holding(Handed({"PRS_OPEN #774": hand}), live, NOW, RETRY, idle_days)
    return found.held(NOW)


# -- S-138-10: each branch of when a hand falls due


def test_s138_10_a_hand_falls_due_at_its_at_plus_retry_hours() -> None:
    assert held(Hand("s1", NOW - 2 * HOUR)) == (HandedPull(774, NOW + 22 * HOUR, HandWhy.RETRY),)
    assert due(Hand("s1", NOW - 2 * HOUR)) == "handed: #774 until 2026-10-28 10:00 UTC"


def test_s138_10_a_hand_with_a_backoff_falls_due_at_its_until_not_retry_hours() -> None:
    backoff = Hand("s1", NOW - HOUR, ended=End.ERROR, errors=1, until=NOW + dt.timedelta(minutes=15))
    assert held(backoff) == (HandedPull(774, NOW + dt.timedelta(minutes=15), HandWhy.RETRY),)
    assert due(backoff) == "handed: #774 until 12:15 UTC"


def test_s138_10_a_hand_whose_session_runs_is_held_while_it_runs() -> None:
    hand = Hand("s1", NOW - 30 * HOUR)  # past retry_hours: its live session holds it all the same
    assert held(hand, frozenset({"s1"})) == (HandedPull(774, None, HandWhy.RUNNING),)
    assert due(hand, frozenset({"s1"})) == "handed: #774 while its session runs"


def test_s138_10_an_idle_hand_that_waits_on_an_item_is_held_until_it_changes() -> None:
    hand = Hand("s1", NOW - 10 * 24 * HOUR, idle=True, waits=LIB)
    assert held(hand) == (HandedPull(774, None, HandWhy.IDLE, LIB),)
    assert due(hand) == "handed: #774 until other/lib#5 changes"


def test_s138_10_an_idle_hand_naming_nothing_falls_due_after_idle_days_until_handed_on_time() -> None:
    at = NOW - 2 * 24 * HOUR - 30 * dt.timedelta(minutes=1)
    assert held(Hand("s1", at, idle=True), idle_days=7) == (HandedPull(774, at + 7 * 24 * HOUR, HandWhy.IDLE),)
    assert due(Hand("s1", at, idle=True), idle_days=7) == "handed: #774 until 2026-11-01 11:30 UTC"
    # handed on time once (wake, S-092-5): it waits for a change after
    assert due(Hand("s1", at, idle=True, wake=True)) == "handed: #774 until it changes"
    assert held(Hand("s1", at, idle=True, wake=True)) == (HandedPull(774, None, HandWhy.IDLE),)


def test_s138_10_an_idle_hand_under_idle_days_0_is_never_handed_on_time_so_waits_for_a_change() -> None:
    assert due(Hand("s1", NOW - HOUR, idle=True), idle_days=0) == "handed: #774 until it changes"


def test_s138_10_a_hand_past_its_time_holds_nothing() -> None:
    assert held(Hand("s1", NOW - 25 * HOUR)) == ()
    assert due(Hand("s1", NOW - 25 * HOUR)) is None
    assert InFlight((), (), (774,), None, None).line(NOW).startswith("in flight: 1 fails CI (#774); ")


def test_s138_10_only_pull_requests_failing_conflicting_or_waiting_to_land_are_named() -> None:
    hands = Handed({f"PRS_OPEN #{n}": Hand("s1", NOW - HOUR) for n in (771, 772, 774, 775, 776, 912)})
    flight = InFlight(
        (771,), (772,), (774,), None, None, decision=(776,), conflicting=(775,), default_branch="main", drafts=(912,)
    )
    found = flight.holding(hands, frozenset(), NOW, RETRY, 7)
    assert [h.number for h in found.handed] == [772, 774, 775]  # not on CI, a decision, or a draft
    # an issue's hand, and a hand by fingerprint, name no pull request; a pull request with no hand is listed as before
    other = Handed({"ISSUES NEW #774": Hand("s1", NOW - HOUR), "f-incident": Hand("s1", NOW - HOUR)})
    assert InFlight((), (), (774, 777), None, None).holding(other, frozenset(), NOW, RETRY, 7).handed == (
        HandedPull(774, NOW + 23 * HOUR, HandWhy.RETRY),
    )
    assert InFlight((), (), (777,), None, None).holding(other, frozenset(), NOW, RETRY, 7).handed == ()


def test_s138_10_hands_group_by_when_they_fall_due_ordered_by_it_after_the_pull_request_groups() -> None:
    soon, later = (
        NOW - 24 * HOUR + 6 * HOUR + 8 * dt.timedelta(minutes=1),
        NOW - 15 * HOUR + 12 * dt.timedelta(minutes=1),
    )
    hands = Handed(
        {
            "PRS_OPEN #2521": Hand("s1", soon),
            "PRS_OPEN #2523": Hand("s2", soon + dt.timedelta(seconds=20)),  # the same minute
            "PRS_OPEN #2500": Hand("s3", later),  # a lower number, due later
            "PRS_OPEN #2540": Hand("s4", NOW - HOUR, idle=True, wake=True),
            "PRS_OPEN #2541": Hand("s5", NOW - HOUR, idle=True, waits=LIB),
            "PRS_OPEN #2542": Hand("s6", NOW - HOUR),
        }
    )
    flight = InFlight((), (2542,), (2521, 2523), None, None, conflicting=(2500, 2540, 2541), default_branch="main")
    found = flight.holding(hands, frozenset({"s6"}), NOW, RETRY, 7)
    assert found.line(NOW).startswith(
        "in flight: 1 waits to land (#2542), 2 fail CI (#2521, #2523), 3 conflict with main (#2500, #2540, #2541),"
        " handed: #2521, #2523 until 18:08 UTC; #2500 until 21:12 UTC; #2542 while its session runs;"
        " #2541 until other/lib#5 changes; #2540 until it changes; no landed pull request"
    )


def test_s138_10_a_hands_time_is_said_in_utc() -> None:
    plus_two = dt.timezone(dt.timedelta(hours=2))
    hand = Hand("s1", dt.datetime(2026, 10, 27, 10, 0, tzinfo=plus_two))
    assert due(hand) == "handed: #774 until 2026-10-28 08:00 UTC"


def test_s138_10_the_newest_of_several_hands_on_one_pull_request_holds_it() -> None:
    hands = Handed({"PRS_OPEN #774": Hand("s1", NOW - 25 * HOUR), "AGENT_DRAFT #774": Hand("s2", NOW - HOUR)})
    assert handed_pulls((774,), hands, frozenset(), NOW, RETRY, 7) == (HandedPull(774, NOW + 23 * HOUR, HandWhy.RETRY),)


# -- S-138-10 on a tick: the change check's QUIET, the pre-check's, and a running session's


def write_hands(git: Git, hands: dict[str, Hand]) -> None:
    Handed(hands).save(state_dir(git) / HANDED)


def test_s138_10_a_quiet_tick_names_the_hands_and_makes_no_read_for_them(checkout: Git) -> None:
    source = answering(in_flight_answer(), ticks=2)  # 771 and 773 wait on CI, 772 waits to land, 774 fails CI
    tick(checkout, source)
    write_hands(
        checkout,
        {
            "PRS_OPEN #774": Hand("s1", NOW - HOUR),
            "PRS_OPEN #772": Hand("s1", NOW - HOUR, idle=True, wake=True),
            "PRS_OPEN #771": Hand("s1", NOW - HOUR),  # on CI: no group of the handed
        },
    )
    source.reads.clear()
    source.gh.queries.clear()
    source.gh.paths.clear()
    quiet = tick(checkout, source, LATER)
    cursor = (NOW - CURSOR_OVERLAP).isoformat(timespec="minutes")
    assert quiet.reason == (
        f"no change since {cursor}; in flight: 2 wait on CI (#771, #773), 1 waits to land (#772), 1 fails CI (#774),"
        " handed: #774 until 2026-10-28 11:00 UTC; #772 until it changes; last landed #770 3 h ago;"
        " no session has ended with a result yet"
    )
    # no read beyond the change check's (S-048-23), and its fake has no answer left for one
    assert source.reads == ["changes"]
    assert len(source.gh.queries) == 1
    assert source.gh.paths == [f"repos/{REPO}/actions/workflows/release.yml/runs?per_page=10"]


@dataclass
class Flying(Source):
    """A change check that reads #9 waiting to land, #7 failing CI, and #8 conflicting with main"""

    def changes(self, since: dt.datetime | None) -> Changes:
        self.reads.append("changes")
        flight = Flight(landing=(9,), failing=(7,), conflicting=(8,), default_branch="main")
        return Changes("sig", known={"default_branch": "main"}, flight=flight)


def test_s138_10_a_pre_checks_quiet_names_the_hands_and_reads_nothing_more(checkout: Git) -> None:
    source, forge = Flying(), Forge()
    first(checkout, source, forge)
    backoff = Hand("s1", NOW - HOUR, ended=End.ERROR, errors=1, until=NOW + 15 * dt.timedelta(minutes=1))
    write_hands(
        checkout,
        {
            "PRS_OPEN #7": backoff,
            "PRS_OPEN #8": Hand("s1", NOW - 3 * HOUR, idle=True, waits=LIB),
            "PRS_OPEN #9": Hand("s1", NOW - HOUR, idle=True),
        },
    )
    decision = pre_tick(checkout, source, forge, NOW + 5 * dt.timedelta(minutes=1), agents=cfg(idle_days=3))
    assert decision.reason.endswith(
        "pre-check unchanged; in flight: 1 waits to land (#9), 1 fails CI (#7), 1 conflicts with main (#8),"
        " handed: #7 until 12:15 UTC; #9 until 2026-10-30 11:00 UTC; #8 until other/lib#5 changes;"
        " no landed pull request in the last 10 commits; no session has ended with a result yet"
    )
    assert source.reads == [] and sorted(forge.requests) == sorted(paths())  # the pre-check's reads alone


def test_s138_10_a_malformed_handed_json_fails_the_pre_checks_quiet_tick(checkout: Git) -> None:
    source, forge = Flying(), Forge()
    first(checkout, source, forge)
    (state_dir(checkout) / HANDED).write_text('{"PRS_OPEN #7": {"session": ""}}\n', encoding="utf-8")
    with pytest.raises(ReleaseError, match=r"handed\.json is malformed"):
        pre_tick(checkout, source, forge, NOW + 5 * dt.timedelta(minutes=1))


@dataclass
class Failing(Source):
    """A change check that reads #774 failing CI"""

    def changes(self, since: dt.datetime | None) -> Changes:
        self.reads.append("changes")
        return Changes("sig", known={"default_branch": "main"}, flight=Flight(failing=(774,)))


def test_s138_10_a_pull_request_a_live_session_was_handed_is_held_while_it_runs(checkout: Git) -> None:
    one_live(checkout, checkout.root.absolute())
    write_hands(checkout, {"PRS_OPEN #774": Hand(str(NEWEST), NOW - 20 * dt.timedelta(minutes=1))})
    decision, launched = live_tick(checkout, Failing(), headless(2), started=running(NEWEST))
    assert launched is None and decision.in_flight is not None
    assert "1 fails CI (#774), handed: #774 while its session runs;" in decision.reason
    assert decision.in_flight.handed == (HandedPull(774, None, HandWhy.RUNNING),)
    assert decision.in_flight.record()["handed"] == [{"number": 774, "until": None, "why": "running", "waits": None}]


# -- S-138-11: tick.json's in_flight carries handed


def test_s138_11_tick_json_carries_each_handed_pull_request_with_its_until_and_why(checkout: Git) -> None:
    source = answering(in_flight_answer(), ticks=2)
    tick(checkout, source)
    write_hands(
        checkout,
        {"PRS_OPEN #774": Hand("s1", NOW - HOUR), "PRS_OPEN #772": Hand("s1", NOW - HOUR, idle=True, wake=True)},
    )
    tick(checkout, source, LATER)
    written = json.loads((state_dir(checkout) / TICK).read_text(encoding="utf-8"))
    assert written["in_flight"]["handed"] == [
        {"number": 772, "until": None, "why": "idle", "waits": None},
        {"number": 774, "until": (NOW + 23 * HOUR).isoformat(), "why": "retry", "waits": None},
    ]


def test_s138_11_tick_json_round_trips_handed_and_reads_one_written_before_it(tmp_path: Path) -> None:
    handed = (
        HandedPull(772, None, HandWhy.IDLE),
        HandedPull(774, NOW + HOUR, HandWhy.RETRY),
        HandedPull(775, None, HandWhy.RUNNING),
    )
    flight = InFlight((), (772,), (774, 775), Landed(770, NOW), None, handed=handed)
    record = TickRecord(NOW, "QUIET", "no change since x; in flight: ...", None, None, None, flight)
    path = tmp_path / TICK
    save_tick(path, record)
    assert load_tick(path) == record
    data = json.loads(path.read_text(encoding="utf-8"))
    del data["in_flight"]["handed"]  # a tick.json a shipmill before spec 138 wrote
    path.write_text(json.dumps(data), encoding="utf-8")
    loaded = load_tick(path)
    assert loaded is not None and loaded.in_flight == InFlight((), (772,), (774, 775), Landed(770, NOW), None)


@pytest.mark.parametrize(
    ("entry", "error"),
    [
        ({"number": 774, "until": None}, r"in_flight\.handed: expected number, until, why, and optionally waits"),
        ({"number": 774, "until": None, "why": "later"}, r"in_flight\.handed\.why must be one of retry, running, idle"),
        ({"number": "#774", "until": None, "why": "idle"}, r"in_flight\.handed\.number must be a pull request number"),
        ({"number": 774, "until": None, "why": "retry"}, "a hand held for retry falls due at a time"),
        ({"number": 774, "until": "soon", "why": "retry"}, "Invalid isoformat string: 'soon'"),
    ],
)
def test_s138_11_a_malformed_handed_entry_fails_tick_json(tmp_path: Path, entry: object, error: str) -> None:
    flight = InFlight((), (), (774,), None, None)
    path = tmp_path / TICK
    save_tick(path, TickRecord(NOW, "QUIET", "x", None, None, None, flight))
    data = json.loads(path.read_text(encoding="utf-8"))
    data["in_flight"]["handed"] = [entry]
    path.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(ReleaseError, match=error):
        load_tick(path)


# -- S-138-10 (#2641): a time on another UTC day than the tick's names its date


def test_s138_10_a_time_on_another_utc_day_than_the_ticks_names_its_date() -> None:
    def said(until: dt.datetime, tick: dt.datetime = NOW) -> str:
        return HandedPull(774, until, HandWhy.RETRY).due(tick)

    assert said(dt.datetime(2026, 10, 27, 23, 59, tzinfo=dt.UTC)) == "until 23:59 UTC"
    assert said(dt.datetime(2026, 10, 28, 0, 0, tzinfo=dt.UTC)) == "until 2026-10-28 00:00 UTC"
    assert said(NOW + 3 * 24 * HOUR) == "until 2026-10-30 12:00 UTC"
    # both read in UTC: a tick at 01:00 +02:00 is on 2026-10-27 UTC, as is a time at 23:30 UTC
    plus_two = dt.timezone(dt.timedelta(hours=2))
    tick = dt.datetime(2026, 10, 28, 1, 0, tzinfo=plus_two)
    assert said(dt.datetime(2026, 10, 27, 23, 30, tzinfo=dt.UTC), tick) == "until 23:30 UTC"
    assert said(dt.datetime(2026, 10, 28, 0, 30, tzinfo=plus_two), tick) == "until 22:30 UTC"
    assert said(dt.datetime(2026, 10, 28, 2, 30, tzinfo=plus_two), tick) == "until 2026-10-28 00:30 UTC"


def test_s138_10_hands_due_at_one_time_on_another_day_still_group_and_order_by_it() -> None:
    soon = NOW - HOUR  # retry: 2026-10-28 11:00
    hands = Handed(
        {
            "PRS_OPEN #2521": Hand("s1", soon),
            "PRS_OPEN #2523": Hand("s2", soon + dt.timedelta(seconds=20)),  # the same minute
            "PRS_OPEN #2500": Hand("s3", NOW - 3 * 24 * HOUR, idle=True),  # idle_days 7: 2026-10-31 12:00
            "PRS_OPEN #2540": Hand("s4", NOW - 20 * HOUR),  # today, 16:00
        }
    )
    flight = InFlight((), (), (2500, 2521, 2523, 2540), None, None).holding(hands, frozenset(), NOW, RETRY, 7)
    assert flight.held(NOW) == (
        "handed: #2540 until 16:00 UTC; #2521, #2523 until 2026-10-28 11:00 UTC; #2500 until 2026-10-31 12:00 UTC"
    )


def test_s138_10_an_idle_hand_due_days_away_names_its_date_on_the_quiet_line() -> None:
    hand = Hand("s1", NOW - HOUR, idle=True)
    flight = InFlight((), (), (774,), None, None).holding(Handed({"PRS_OPEN #774": hand}), frozenset(), NOW, RETRY, 3)
    assert "1 fails CI (#774), handed: #774 until 2026-10-30 11:00 UTC; " in flight.line(NOW)


# -- S-138-11 (#2641): tick.json's handed entries carry waits, which status prints as the gate does


def test_s138_11_a_handed_entry_carries_waits_and_round_trips(tmp_path: Path) -> None:
    handed = (HandedPull(772, None, HandWhy.IDLE, LIB), HandedPull(774, NOW + HOUR, HandWhy.RETRY))
    flight = InFlight((), (772,), (774,), None, None, handed=handed)
    assert flight.record()["handed"] == [
        {"number": 772, "until": None, "why": "idle", "waits": "other/lib#5"},
        {"number": 774, "until": (NOW + HOUR).isoformat(), "why": "retry", "waits": None},
    ]
    record = TickRecord(NOW, "QUIET", "no change since x; in flight: ...", None, None, None, flight)
    path = tmp_path / TICK
    save_tick(path, record)
    assert load_tick(path) == record


def test_s138_11_a_handed_entry_without_waits_loads_with_null(tmp_path: Path) -> None:
    flight = InFlight((), (), (774,), None, None, handed=(HandedPull(774, None, HandWhy.IDLE),))
    path = tmp_path / TICK
    save_tick(path, TickRecord(NOW, "QUIET", "x", None, None, None, flight))
    data = json.loads(path.read_text(encoding="utf-8"))
    data["in_flight"]["handed"] = [{"number": 774, "until": None, "why": "idle"}]  # written before #2641
    path.write_text(json.dumps(data), encoding="utf-8")
    loaded = load_tick(path)
    assert loaded is not None and loaded.in_flight is not None
    assert loaded.in_flight.handed == (HandedPull(774, None, HandWhy.IDLE, None),)


@pytest.mark.parametrize(
    ("entry", "error"),
    [
        ({"number": 774, "until": None, "why": "idle", "waits": "lib"}, r"in_flight\.handed\.waits must be"),
        ({"number": 774, "until": None, "why": "idle", "waits": 5}, r"in_flight\.handed\.waits must be"),
        (
            {"number": 774, "until": None, "why": "running", "waits": "other/lib#5"},
            "only an idle hand with no time waits on an item",
        ),
    ],
)
def test_s138_11_a_malformed_waits_fails_tick_json(tmp_path: Path, entry: object, error: str) -> None:
    path = tmp_path / TICK
    save_tick(path, TickRecord(NOW, "QUIET", "x", None, None, None, InFlight((), (), (774,), None, None)))
    data = json.loads(path.read_text(encoding="utf-8"))
    data["in_flight"]["handed"] = [entry]
    path.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(ReleaseError, match=error):
        load_tick(path)


def status_quiet(tmp_path: Path, at: dt.datetime, handed: tuple[HandedPull, ...]) -> str:
    """The status gate line for a QUIET tick.json written at at, read back from the file"""
    flight = InFlight((), (), tuple(h.number for h in handed), None, None, handed=handed)
    reason = f"no change since x; {flight.line(at)}"
    path = tmp_path / TICK
    save_tick(path, TickRecord(at, "QUIET", reason, None, None, None, flight))
    loaded = load_tick(path)
    return gate_line(ticked(loaded, f"QUIET: {reason}", exit_code="0")).value


def test_s138_11_status_prints_the_item_an_idle_hand_waits_on_as_the_gate_does(tmp_path: Path) -> None:
    at = STATUS_NOW - 5 * dt.timedelta(minutes=1)
    handed = (HandedPull(774, None, HandWhy.IDLE, LIB), HandedPull(775, None, HandWhy.IDLE))
    gate_says = InFlight((), (), (774, 775), None, None, handed=handed).held(at)
    assert gate_says == "handed: #774 until other/lib#5 changes; #775 until it changes"
    assert f"2 fail CI (#774, #775), {gate_says}; " in status_quiet(tmp_path, at, handed)


def test_s138_10_status_dates_a_time_by_the_ticks_own_day_not_the_read(tmp_path: Path) -> None:
    at = dt.datetime(2026, 10, 6, 23, 50, tzinfo=dt.UTC)  # the day before status reads it (STATUS_NOW)
    today = HandedPull(774, dt.datetime(2026, 10, 6, 23, 55, tzinfo=dt.UTC), HandWhy.RETRY)
    tomorrow = HandedPull(775, dt.datetime(2026, 10, 7, 0, 30, tzinfo=dt.UTC), HandWhy.RETRY)
    shown = status_quiet(tmp_path, at, (today, tomorrow))
    assert "handed: #774 until 23:55 UTC; #775 until 2026-10-07 00:30 UTC; " in shown
