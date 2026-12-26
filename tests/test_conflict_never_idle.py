"""#2590 (D-168): a pull request whose mergeable state reads CONFLICTING is never read idle. A
hand whose session ended ok and wrote nothing on it is handed again once retry_hours pass, like
any hand, so the next session rebases it or writes on it why it can't; a mergeable pull request
in the same place still reads idle (D-87, spec 092), and GitHub's UNKNOWN (not computed yet) is
no conflict"""

import datetime as dt

import pytest

from shipmill.domain.gate.change_check import Pull
from shipmill.domain.gate.gate_records import End, Hand, Handed, Head
from shipmill.domain.gate.gate_session import GateSession
from shipmill.domain.gate.walk_records import Swept
from shipmill.domain.gate.watch_row import WatchRow as Finding
from shipmill.gate import Action, state_dir
from shipmill.host.git import Git
from shipmill.store.gate_records import HANDED, save_handed

from .test_gate import checkout
from .test_gate_walk import NOW, REPO, Source, cfg, changed, graphql_answer, handed, pull, tick
from .tick_cases import walk

__all__ = ["checkout"]  # the fixture, imported for the tests below

HEAD = "a" * 40
RETRY = dt.timedelta(hours=24)
PAST = NOW - dt.timedelta(hours=25)  # a hand past retry_hours
OPENED = Finding("PRS_OPEN", REPO, "#4", False, ((4, HEAD),), "land")
KEY = "PRS_OPEN #4"


def ok(at: dt.datetime) -> Hand:
    return Hand(GateSession("s0"), at, Head(HEAD, "SUCCESS"), ended=End.OK)


def read(conflicting: bool) -> dict[int, Pull]:
    """#4 as the change check read it: its head the hand's, nobody wrote on it since"""
    return {4: Pull(Head(HEAD, "SUCCESS"), PAST - dt.timedelta(hours=1), conflicting=conflicting)}


def walked(conflicting: bool, hand: Hand) -> tuple[Finding | None, Hand]:
    source = Source({3: [OPENED]}, pulls=read(conflicting))
    found = walk(source, source.changes(None), Swept(NOW, (), None), Handed({KEY: hand}), NOW, RETRY, True, idle_days=3)
    return found.item, found.handed.hands[KEY]


def test_2590_a_conflicting_pull_request_past_retry_hours_is_handed_again_not_read_idle() -> None:
    item, hand = walked(True, ok(PAST))
    assert item == OPENED
    assert not hand.idle


def test_2590_a_conflicting_pull_request_an_old_walk_marked_idle_is_handed_again() -> None:
    """A handed.json an older shipmill wrote, its hand marked idle, still reads as it was (D-63)"""
    item, _ = walked(True, Hand(GateSession("s0"), PAST, Head(HEAD, "SUCCESS"), idle=True, ended=End.OK))
    assert item == OPENED


def test_2590_a_mergeable_pull_request_in_the_same_place_still_reads_idle() -> None:
    item, hand = walked(False, ok(PAST))
    assert item is None
    assert hand.idle


def test_2590_a_conflicting_pull_request_within_retry_hours_keeps_its_hand() -> None:
    item, hand = walked(True, ok(NOW - dt.timedelta(hours=2)))
    assert item is None and hand.session == "s0" and not hand.idle


@pytest.mark.parametrize(("conflicting", "action"), [(True, Action.LAUNCH), (False, Action.UNCHANGED)])
def test_2590_the_gate_hands_a_conflicting_pull_request_again_and_never_marks_it_idle(
    checkout: Git, conflicting: bool, action: Action
) -> None:
    save_handed(state_dir(checkout) / HANDED, Handed({KEY: ok(PAST)}))
    decision = tick(checkout, Source({3: [OPENED]}, pulls=read(conflicting)), NOW, cfg(sweep_hours=48))
    assert decision.action is action
    found = handed(checkout)[KEY]
    if conflicting:
        assert found["session"] != "s0" and "idle" not in found
    else:
        assert found["session"] == "s0" and found["idle"] is True


@pytest.mark.parametrize(("state", "conflicting"), [("CONFLICTING", True), ("MERGEABLE", False), ("UNKNOWN", False)])
def test_2590_the_change_check_reads_a_conflict_from_its_one_query(state: str, conflicting: bool) -> None:
    found = changed(graphql_answer(pulls=[pull(3, mergeable=state)]))
    assert found.pulls[3].conflicting is conflicting
