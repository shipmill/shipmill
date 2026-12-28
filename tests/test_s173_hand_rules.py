"""S-173-37: the rules of handed.json, of verify.json's result and of a quiet tick's line that the old
gate's whole-tick tests held, straight on the functions of `domain.gate`"""

import datetime as dt
from collections.abc import Mapping

import pytest

from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.change_check import Changes, Pull
from shipmill.domain.gate.decision import maintainer_holds
from shipmill.domain.gate.depends import ListedPull, cleared_pulls
from shipmill.domain.gate.gate_records import HOLDS_ON_MAINTAINER, End, Hand, Handed, Head, WaitedItem
from shipmill.domain.gate.gate_session import GateSession
from shipmill.domain.gate.hands import handing, idle, unasked, unmet, untouched
from shipmill.domain.gate.item_identity import item_key
from shipmill.domain.gate.launch_preflight import as_app
from shipmill.domain.gate.verified import Result, Verified, VerifyEntry
from shipmill.domain.gate.walk_records import phase_point
from shipmill.domain.gate.watch_row import WatchRow
from shipmill.domain.items.item import Rollup
from shipmill.domain.items.label import Labels
from shipmill.domain.reference import ItemRef

NOW = dt.datetime(2026, 12, 28, 9, 0, tzinfo=dt.UTC)
MINUTE, HOUR = dt.timedelta(minutes=1), dt.timedelta(hours=1)
RETRY = 24 * HOUR
MINE, OTHER = GateSession("s-mine"), GateSession("s-other")
GREEN = Head("a" * 40, Rollup.SUCCESS)
PULL = "PRS_OPEN #7"


def pull(updated: dt.datetime, *, asked: bool = False, answered: dt.datetime | None = None, head: Head = GREEN) -> Pull:
    return Pull(head, updated, asked=asked, answered=answered)


# -- the back-off of an error end


# proves: S-089-11
def test_s173_37_an_error_end_is_held_15_minutes_1_hour_4_hours_then_retry_hours() -> None:
    hand = Hand(MINE, NOW - HOUR, idle=True, waits=ItemRef("acme/app", 40), ended=End.ERROR)
    for run, delay in enumerate((15 * MINUTE, HOUR, 4 * HOUR, RETRY, RETRY), start=1):
        hand = hand.backed_off(NOW, RETRY)
        assert (hand.errors, hand.until, hand.idle, hand.waits) == (run, NOW + delay, False, None)
        assert hand.within(NOW + delay - MINUTE, RETRY) and not hand.within(NOW + delay, RETRY)


# proves: S-089-11
def test_s173_37_only_the_tick_that_records_an_error_end_counts_it() -> None:
    hands = Handed({PULL: Hand(MINE, NOW - HOUR, ended=End.ERROR, errors=1)})
    held = hands.settled([PULL], lambda hand: NOW - 5 * MINUTE, RETRY).hands[PULL]
    assert (held.errors, held.until) == (2, NOW + 55 * MINUTE)  # an hour from its death, not from the tick
    assert Handed({PULL: held}).settled([], lambda hand: NOW, RETRY).hands[PULL] == held


# proves: S-089-11
def test_s173_37_the_run_of_errors_goes_to_the_hand_that_replaces_it() -> None:
    whole = WatchRow("MAIN_RED", "acme/app", "main is red", True)
    old = Hand(OTHER, NOW - HOUR, ended=End.ERROR, errors=2, until=NOW)
    for item, key in ((WatchRow("PRS_OPEN", "acme/app", "#7", True), PULL), (whole, item_key(whole))):
        found = handing(Handed({key: old, "PRS_OPEN #8": old}), item, MINE, NOW).hands
        assert found == {key: Hand(MINE, NOW, errors=2), "PRS_OPEN #8": old}


# proves: S-089-11
def test_s173_37_an_error_hand_past_its_hold_drops_once_a_whole_walk_didnt_hand_it() -> None:
    past = Hand(MINE, NOW - HOUR, ended=End.ERROR, errors=1, until=NOW - MINUTE)
    hands = Handed({PULL: past})
    assert hands.expired(NOW, RETRY)  # what makes the tick walk
    assert not hands.kept(NOW, RETRY).hands
    assert hands.stopped(NOW, RETRY).hands  # a walk that stopped above it didn't meet it


# -- what a hand of a pull request reads


# proves: S-061-5
def test_s173_37_a_new_head_or_rollup_or_a_later_write_is_a_change() -> None:
    hand, before = Hand(MINE, NOW, GREEN), NOW - HOUR
    red = Head(GREEN.sha, Rollup.FAILURE)
    assert idle(hand, 7, {7: pull(before)}, {})
    for changed in (pull(before, head=red), pull(before, head=Head("b" * 40, Rollup.SUCCESS)), pull(NOW)):
        assert not idle(hand, 7, {7: changed}, {})


# proves: S-061-6
def test_s173_37_an_update_within_5_minutes_before_the_hand_is_a_change() -> None:
    hand = Hand(MINE, NOW)
    assert untouched(hand, NOW - 5 * MINUTE - dt.timedelta(seconds=1))
    assert not untouched(hand, NOW - 5 * MINUTE)
    assert not idle(hand, 4, {}, {4: NOW - 5 * MINUTE})


@pytest.mark.parametrize(
    ("read", "drops"),
    [
        (pull(NOW - HOUR, answered=NOW), True),  # answered while its session ran
        (pull(NOW + HOUR, answered=NOW + MINUTE), True),
        (pull(NOW + HOUR, answered=NOW - MINUTE), False),  # answered before the hand
        (pull(NOW + HOUR, asked=True), True),  # the session asked there
        (pull(NOW - HOUR, asked=True), False),  # labelled, and the session left it untouched
        (pull(NOW + HOUR), False),
    ],
    ids=["answered at the hand", "answered later", "answered before", "asked", "left untouched", "no question"],
)
def test_1447_an_ended_sessions_hand_drops_on_its_question_or_the_answer(read: Pull, drops: bool) -> None:
    hands = Handed({PULL: Hand(MINE, NOW, GREEN), "PRS_OPEN #8": Hand(OTHER, NOW, GREEN)})
    left = {"PRS_OPEN #8"} if drops else set(hands.hands)
    assert set(unasked(hands, MINE, {7: read, 8: read}).hands) == left


# proves: S-061-8
def test_s173_37_an_idle_hand_a_stopped_walk_didnt_meet_loses_its_mark_when_it_changed() -> None:
    mark = Hand(MINE, NOW - 2 * RETRY, GREEN, idle=True)
    hands = Handed({f"PRS_OPEN #{n}": mark for n in (3, 4, 5, 6, 7)} | {"PRS_OPEN #8": Hand(MINE, NOW, GREEN)})
    old = NOW - 3 * RETRY
    pulls = {n: pull(old) for n in (3, 5, 6, 7, 8)}
    pulls[4] = pull(old, head=Head("b" * 40, None))
    pulls[6] = Pull(GREEN, old, conflicting=True)
    changes = Changes("s", updated=(3, 7, 8), pulls=pulls)
    lost = unmet(hands, {"PRS_OPEN #7"}, changes)
    assert lost == ["PRS_OPEN #3", "PRS_OPEN #4", "PRS_OPEN #6"]  # 5 didn't change, 7 was met, 8 isn't idle
    left = hands.unmarked(lost).hands
    assert {key for key, hand in left.items() if hand.idle} == {"PRS_OPEN #5", "PRS_OPEN #7"}


# -- a quiet tick that holds on the maintainer


def holds(hands: Mapping[str, Hand], pulls: Mapping[int, Pull], listed: tuple[ListedPull, ...] = ()) -> str | None:
    return maintainer_holds(Handed(hands), Changes("s", pulls=pulls), listed, ("Amy",))


def test_2602_a_quiet_line_names_what_each_hand_waits_on_the_maintainer_for() -> None:
    waits = Hand(MINE, NOW, idle=True, waits=ItemRef("acme/app", 40))
    held = Hand(MINE, NOW, GREEN)
    merge = ListedPull(3, (), Labels.of(["role:maintainer"]), ("bob", "amy"))
    assert holds({"PRS_OPEN #5": waits, PULL: waits}, {}) == (
        f"{HOLDS_ON_MAINTAINER}: #5 waits on acme/app#40, #7 waits on acme/app#40"
    )
    found = holds({PULL: held, "PRS_OPEN #3": held}, {7: pull(NOW, asked=True), 3: pull(NOW)}, (merge,))
    assert found == f"{HOLDS_ON_MAINTAINER}: #3 waits on its merge by @amy, #7 waits on a decision"
    unlabelled = ListedPull(3, (), Labels(), ("amy",))
    assert holds({"PRS_OPEN #3": held}, {3: pull(NOW)}, (unlabelled,)) is None  # any session may merge it
    assert holds({PULL: waits, "PRS_OPEN #3": held}, {}) is None and holds({}, {}) is None


# -- verify.json's result

PASSED = Verified("f1", NOW, (VerifyEntry("a", Result.OK, ""), VerifyEntry("b", Result.OK, "")))
FAILED = Verified("f1", NOW, (VerifyEntry("a", Result.OK, ""), VerifyEntry("b", Result.NOT_FOUND, "exit 127")))


# proves: S-064-7
def test_s173_37_a_failing_check_is_due_after_retry_hours_and_a_passing_one_on_a_change() -> None:
    assert not FAILED.due("f1", NOW + 23 * HOUR, RETRY) and FAILED.due("f1", NOW + RETRY, RETRY)
    assert not PASSED.due("f1", NOW + 7 * RETRY, RETRY)
    assert PASSED.due("f2", NOW, RETRY) and FAILED.due("f2", NOW, RETRY)


# proves: S-064-6
def test_s173_37_a_checks_line_counts_its_commands_and_names_the_first_that_fails() -> None:
    assert PASSED.line() == "2 commands pass"
    assert FAILED.line() == "1 of 2 commands fail: b (not found)"


# -- the sweep's time, and who a session writes as


# proves: S-112-12
def test_s173_37_a_sweep_is_due_at_the_repos_own_phase_points() -> None:
    at = phase_point("octo/demo", NOW, 24)
    assert at <= NOW < at + RETRY
    assert phase_point("Octo/Demo", NOW, 24) == at
    assert phase_point("octo/demo", at, 24) == at
    assert phase_point("octo/demo", at - dt.timedelta(seconds=1), 24) == at - RETRY
    # the first 8 hex digits of sha256("octo/demo"), as seconds past the epoch's day
    assert int(at.timestamp()) % 86400 == 63319


# proves: S-005-11
def test_s173_37_an_app_id_without_an_app_check_never_starts_a_session_as_the_host() -> None:
    with pytest.raises(ShipmillError, match="app_id 7 is set, but no App check was given; no session starts"):
        as_app(7, None)


# proves: S-092-7
def test_s173_37_a_hand_made_on_a_change_carries_no_wake_of_the_one_it_replaces() -> None:
    woken = Handed({PULL: Hand(OTHER, NOW - HOUR, wake=True)})
    item = WatchRow("PRS_OPEN", "acme/app", "#7", True)
    assert not handing(woken, item, MINE, NOW).hands[PULL].wake
    assert handing(woken, item, MINE, NOW, woke=(7,)).hands[PULL].wake


# proves: S-137-7
def test_s173_37_a_pull_request_is_cleared_only_once_every_item_it_names_reads_closed() -> None:
    first, second = ItemRef("acme/app", 4), ItemRef("acme/app", 5)
    read = {first: WaitedItem(NOW, closed=True, closed_at=NOW)}
    named = [ListedPull(7, (first, second), Labels(), ())]
    assert cleared_pulls(named, read) == {}
    earlier = WaitedItem(NOW, closed=True, closed_at=NOW - HOUR)
    assert cleared_pulls(named, read | {second: earlier}) == {7: NOW}
