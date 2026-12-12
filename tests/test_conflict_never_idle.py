"""#2590 (D-168): a pull request whose mergeable state reads CONFLICTING is never read idle. A
hand whose session ended ok and wrote nothing on it is handed again once retry_hours pass, like
any hand, so the next session rebases it or writes on it why it can't; a mergeable pull request
in the same place still reads idle (D-87, spec 092), and GitHub's UNKNOWN (not computed yet) is
no conflict. `status --item` on a conflicting pull request names that hand, never an idle wait"""

import datetime as dt
from pathlib import Path

import pytest

from shipmill.findings import Finding
from shipmill.gate import Action, state_dir
from shipmill.gitrepo import Git
from shipmill.item_status import Who
from shipmill.status import Pull as StatusPull
from shipmill.status import Row
from shipmill.walk import HANDED, End, Hand, Handed, Head, Pull, Swept, walk

from .test_gate import checkout
from .test_gate_walk import NOW, REPO, Source, cfg, changed, graphql_answer, handed, pull, tick
from .test_status_item import whos
from .test_status_picture import facts, gate

__all__ = ["checkout"]  # the fixture, imported for the tests below

HEAD = "a" * 40
RETRY = dt.timedelta(hours=24)
PAST = NOW - dt.timedelta(hours=25)  # a hand past retry_hours
OPENED = Finding("PRS_OPEN", REPO, "#4", False, ((4, HEAD),), "land")
KEY = "PRS_OPEN #4"


def ok(at: dt.datetime) -> Hand:
    return Hand("s0", at, Head(HEAD, "SUCCESS"), ended=End.OK)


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
    item, _ = walked(True, Hand("s0", PAST, Head(HEAD, "SUCCESS"), idle=True, ended=End.OK))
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
    Handed({KEY: ok(PAST)}).save(state_dir(checkout) / HANDED)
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


# -- status --item: the step the walk really takes

SESSION = "ed3fe4e3-00a4-4665-a8b1-197c2aef15d7"
IDLE_ROW = Row(
    "GATE_IDLE",
    "PRS_OPEN #41",
    f"idle since 2026-10-07 09:05 UTC (175 min ago): session {SESSION} wrote nothing on it; waits for a change,"
    " or is handed again 2026-10-10 09:05 UTC to name what it waits on",
    False,
)
WROTE_NOTHING = "the gate handed it to a session that wrote nothing on it"


def reasons(merge: str, row: Row = IDLE_ROW) -> list[tuple[str, Who]]:
    found = facts(Row("PRS_OPEN", REPO, "#41", False), row, pulls=[StatusPull(41, False, merge, "main")])
    return whos(found, 41)


def test_2590_status_item_names_the_gates_next_hand_of_a_conflicting_pull_request() -> None:
    found = reasons("DIRTY")
    assert (
        "the gate hands it to a session again after 2026-10-08 09:05 UTC, [agents] retry_hours after its last hand:"
        " a pull request that conflicts with main is never read idle (D-168)",
        Who.AGENT,
    ) in found
    assert not any(why.startswith(WROTE_NOTHING) for why, _ in found)


def test_2590_status_item_on_a_conflicting_pull_request_past_its_hand_names_a_coming_tick() -> None:
    old = Row("GATE_IDLE", "PRS_OPEN #41", IDLE_ROW.detail.replace("2026-10-07 09:05", "2026-10-05 09:05"), False)
    found = reasons("DIRTY", old)
    assert (
        "the gate hands it to a session again on a coming tick, its last hand past [agents] retry_hours:"
        " a pull request that conflicts with main is never read idle (D-168)",
        Who.AGENT,
    ) in found
    assert not any(why.startswith(WROTE_NOTHING) for why, _ in found)


def test_2590_status_item_on_a_clean_pull_request_still_reads_the_idle_wait() -> None:
    found = reasons("CLEAN")
    assert any(why.startswith(WROTE_NOTHING) for why, _ in found)
    assert not any("(D-168)" in why for why, _ in found)


# -- #2608: the watch prints no GATE_IDLE row for a conflicting pull request, so status --item
# reads its hand's time from the gate's handed.json (D-168)

HANDED_AT = dt.datetime(2026, 10, 7, 9, 5, tzinfo=dt.UTC)  # facts' NOW is 2026-10-07 12:00 UTC


def handed_reasons(checkout: Git, home: Path, merge: str, at: dt.datetime = HANDED_AT) -> list[tuple[str, Who]]:
    """#41's reasons with no GATE_IDLE row, its hand (session ended ok) in the checkout's handed.json"""
    Handed({"PRS_OPEN #41": Hand(SESSION, at, Head(HEAD, "SUCCESS"), ended=End.OK)}).save(state_dir(checkout) / HANDED)
    found = facts(
        Row("PRS_OPEN", REPO, "#41", False),
        pulls=[StatusPull(41, False, merge, "main")],
        checkout=checkout.root,
        gate=gate(home=home),  # no launchd job nor gate folder in this home: the checkout is the gate's
    )
    return whos(found, 41)


def test_2608_status_item_reads_a_conflicting_pull_requests_next_hand_from_handed_json(
    checkout: Git, tmp_path: Path
) -> None:
    assert (
        "the gate hands it to a session again after 2026-10-08 09:05 UTC, [agents] retry_hours after its last hand:"
        " a pull request that conflicts with main is never read idle (D-168)",
        Who.AGENT,
    ) in handed_reasons(checkout, tmp_path / "home", "DIRTY")


def test_2608_status_item_on_a_conflicting_pull_request_whose_hand_is_past_names_a_coming_tick(
    checkout: Git, tmp_path: Path
) -> None:
    found = handed_reasons(checkout, tmp_path / "home", "DIRTY", HANDED_AT - dt.timedelta(days=2))
    assert (
        "the gate hands it to a session again on a coming tick, its last hand past [agents] retry_hours:"
        " a pull request that conflicts with main is never read idle (D-168)",
        Who.AGENT,
    ) in found


def test_2608_status_item_on_a_clean_pull_request_reads_no_hand_from_handed_json(checkout: Git, tmp_path: Path) -> None:
    assert not any("(D-168)" in why for why, _ in handed_reasons(checkout, tmp_path / "home", "CLEAN"))
