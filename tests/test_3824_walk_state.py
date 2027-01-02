"""Issue 3824, step 2: `WalkState`, what the walk has read, picked, met and held, with the few changes allowed
on it; and a walk's reads through it: the claims and the list are each read once, and only when needed"""

import datetime as dt

import pytest

from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.change_check import Changes
from shipmill.domain.gate.claim import Claim, ClaimNumber, Holder, Until
from shipmill.domain.gate.gate_records import Hand, Handed
from shipmill.domain.gate.gate_session import GateSession
from shipmill.domain.gate.start import Room
from shipmill.domain.gate.walk_records import Questions, Swept
from shipmill.domain.gate.walked import Pick, Picked, Walked
from shipmill.domain.gate.watch_row import WatchRow
from shipmill.domain.items.listing import Listing
from shipmill.reconcile.walk import Rows, WalkInput, walk
from shipmill.reconcile.walk_state import WalkState

NOW = dt.datetime(2027, 1, 1, 12, tzinfo=dt.UTC)
RETRY = dt.timedelta(hours=4)
REPO = "acme/app"
HAND = Hand(GateSession("s1"), NOW - dt.timedelta(hours=1))
SOON = Claim(ClaimNumber(7), Holder("someone"), Until(NOW + dt.timedelta(minutes=30)))
LATER = Claim(ClaimNumber(8), Holder("someone"), Until(NOW + dt.timedelta(minutes=50)))
NEW = WatchRow("ISSUES", REPO, "NEW #5 #6", True, (), "triage")
BUILD = WatchRow("ISSUES", REPO, "NEEDS_PR #7 #8", True, (), "triage")
INCIDENT = WatchRow("INCIDENT_OPEN", "#9", "staging is down", True, (), "resolve #9")
LAND_DUE = WatchRow("LAND_DUE", "#5", "the land window is open", False)


def state(**keys: object) -> WalkState:
    return WalkState(NOW, RETRY, **keys)  # type: ignore[arg-type]


def test_the_claims_are_read_once_when_first_asked_for_and_never_without_a_reader() -> None:
    reads: list[int] = []

    def claimed() -> dict[int, Claim]:
        reads.append(1)
        return {7: SOON}

    found = state(claimed=claimed)
    assert reads == []
    assert (found.claim_on(7), found.claim_on(8), found.claim_on(7)) == (SOON, None, SOON)
    assert reads == [1]
    assert state().claim_on(7) is None


def test_the_first_item_found_taken_is_kept() -> None:
    found = state()
    found.found_taken(NEW, HAND, "ISSUES:5", None)
    found.found_taken(BUILD, None, "ISSUES:7", SOON)
    assert found.first == (NEW, HAND, "ISSUES:5", None)


def test_picks_hold_their_subjects_in_walk_order_and_fill_the_room() -> None:
    found = state()
    found.pick(Picked(NEW, 6), (5, 6))
    assert not found.full(2) and found.holds_row(NEW) and not found.holds_row(BUILD)
    found.pick(Picked(BUILD, 6), (7, 8))
    assert found.full(2) and found.picked == {5, 6, 7, 8}
    assert [p.item for p in found.picks] == [NEW, BUILD]
    assert found.building() == 2 and found.holds_build()


def test_the_walk_s_hands_drop_those_a_claim_took_or_a_held_due_idle_hand_freed() -> None:
    found = state()
    found.claim_holds("ISSUES:7", LATER)
    found.claim_holds("ISSUES:8", SOON)
    found.freed.add("ISSUES:9")
    handed = Handed({k: HAND for k in ("ISSUES:7", "ISSUES:8", "ISSUES:9", "ISSUES:10")})
    assert found.ending(handed) == Handed({"ISSUES:10": HAND})
    assert found.lapse() == SOON.until.value
    assert state().lapse() is None


def test_an_idle_hand_keeps_its_mark_with_what_it_waits_on() -> None:
    found = state()
    found.park("ISSUES:5", Hand(GateSession("s1"), NOW, idle=True))
    assert found.marked == {"ISSUES:5": None}


def test_the_questions_limit_names_itself_once_reached() -> None:
    assert state(questions=2).limit() is None
    found = state(questions=2, asked=(3, 4))
    found.back.update({9, 1})
    assert found.limit() == Questions(2, (3, 4), (1, 9))
    assert state(asked=(3, 4)).limit() is None


def test_the_wip_room_counts_the_build_subjects_held() -> None:
    assert state().wip_room() is None
    found = state(wip=3, flying=(11,))
    found.pick(Picked(BUILD, 6), (7, 8))
    assert found.wip_room(1) == Room(3, (11,), 3)
    with pytest.raises(ShipmillError, match="ISSUES_IN_PROGRESS"):
        state(wip=3).wip_room()


class Reads:
    """The claims and the list read, each counting its calls"""

    def __init__(self, claims: dict[int, Claim] | None = None) -> None:
        self.claim_reads = 0
        self.list_reads = 0
        self.found = claims or {}

    def claimed(self) -> dict[int, Claim]:
        self.claim_reads += 1
        return self.found

    def listing(self) -> Listing:
        self.list_reads += 1
        return Listing({})


def walked(
    reads: Reads, *rows: WatchRow, handed: Handed | None = None, room: int = 1, one_each: bool = False
) -> Walked:
    given = WalkInput(
        Rows(rows),
        Changes("rows", forced=True),
        Swept(NOW, (), None),
        handed or Handed(),
        NOW,
        RETRY,
        True,
        claimed=reads.claimed,
        pick=Pick(reads.listing, None, always=True, whole=True),  # tiers 4 and 6 read whatever the list shows
        room=room,
        one_each=one_each,
    )
    return walk(given)


def test_a_walk_that_hands_several_subjects_reads_the_claims_and_the_list_once() -> None:
    reads = Reads()
    found = walked(reads, NEW, room=3, one_each=True)
    assert found.item is not None and len(found.more) == 1
    assert (reads.claim_reads, reads.list_reads) == (1, 1)


def test_a_walk_that_stops_before_any_subject_reads_neither() -> None:
    reads = Reads({5: SOON})
    found = walked(reads, INCIDENT, NEW)
    assert found.item == INCIDENT
    assert (reads.claim_reads, reads.list_reads) == (0, 0)


def test_a_walk_whose_subjects_are_all_handed_within_retry_reads_no_claim() -> None:
    reads = Reads({5: SOON})
    found = walked(reads, NEW, handed=Handed({"ISSUES NEW #5": HAND, "ISSUES NEW #6": HAND}))
    assert found.item is None and found.taken == NEW
    assert (reads.claim_reads, reads.list_reads) == (0, 1)


def test_a_landing_row_another_holder_claims_is_taken_by_the_claim_read_once() -> None:
    claim = Claim(ClaimNumber(5), Holder("someone"), Until(NOW + dt.timedelta(minutes=30)))
    reads = Reads({5: claim})
    found = walked(reads, LAND_DUE, LAND_DUE)
    assert found.item is None and found.taken == LAND_DUE and found.claim == claim
    assert found.claims_until == claim.until.value
    assert reads.claim_reads == 1
