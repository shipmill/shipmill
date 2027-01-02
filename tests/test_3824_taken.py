"""Issue 3824, step 2: `Taken`, the walk's one answer for whether a subject is taken, asked through
`WalkState.take` in one order for an item that names subjects and for a landing row, whose subject has no
hand of its own; a handed subject's answer is `taken_again`'s (#4028), unchanged"""

import datetime as dt

import pytest

from shipmill.domain.gate.claim import Claim, ClaimNumber, Holder, Until
from shipmill.domain.gate.gate_records import End, Hand
from shipmill.domain.gate.gate_session import GateSession
from shipmill.domain.gate.taken_again import AgainOn, Seen, taken_again
from shipmill.domain.reference import ItemRef
from shipmill.reconcile.walk_state import Taken, TakenBy, WalkState

NOW = dt.datetime(2027, 1, 1, 12, tzinfo=dt.UTC)
RETRY = dt.timedelta(hours=4)
SESSION = GateSession("s1")
LIVE = Hand(GateSession("s2"), NOW - dt.timedelta(minutes=5))
CLAIM = Claim(ClaimNumber(7), Holder("someone"), Until(NOW + dt.timedelta(minutes=30)))
FRESH = Hand(SESSION, NOW - dt.timedelta(hours=1))  # within retry
OLD = Hand(SESSION, NOW - dt.timedelta(days=9), ended=End.OK)  # past retry, ended ok
WAITS = ItemRef("acme/app", 40)


def state(**keys: object) -> WalkState:
    return WalkState(NOW, RETRY, 7, **keys)  # type: ignore[arg-type]


def claims(found: dict[int, Claim], reads: list[int]) -> dict[int, Claim]:
    reads.append(1)
    return found


def unchanged(had: Hand) -> Seen:
    return Seen(True)


def changed(had: Hand) -> Seen:
    return Seen(False)


def test_an_earlier_item_of_the_walk_holds_it_before_anything_else() -> None:
    reads: list[int] = []
    walk = state(picked={7}, live={7: LIVE}, claimed=lambda: claims({7: CLAIM}, reads))
    assert walk.take(7, FRESH, unchanged) == Taken(TakenBy.PICKED)
    assert reads == []


def test_a_live_session_holds_it_whatever_its_hand_says_and_no_claim_is_read() -> None:
    reads: list[int] = []
    walk = state(live={7: LIVE}, claimed=lambda: claims({7: CLAIM}, reads))
    assert walk.take(7, OLD, changed) == Taken(TakenBy.RUNNING, LIVE)
    assert reads == []


def test_a_hand_within_retry_holds_it_and_no_claim_is_read() -> None:
    reads: list[int] = []
    walk = state(claimed=lambda: claims({7: CLAIM}, reads))
    assert walk.take(7, FRESH, unchanged) == Taken(TakenBy.HANDED, FRESH)
    assert reads == []


def test_a_hand_past_retry_whose_subject_is_unchanged_is_idle_with_the_item_it_waits_on() -> None:
    found = state().take(7, OLD, lambda had: Seen(True, waits=WAITS))
    assert found.by is TakenBy.IDLE and found.hand is not None
    assert (found.hand.idle, found.hand.waits, found.hand.at) == (True, WAITS, OLD.at)


def test_a_due_idle_hand_is_free_and_names_its_whole_days() -> None:
    parked = Hand(SESSION, NOW - dt.timedelta(days=9), idle=True, ended=End.OK)
    assert state().take(7, parked, unchanged) == Taken(TakenBy.FREE, days=9)


def test_a_subject_changed_since_its_hand_is_free_unless_a_claim_holds_it() -> None:
    reads: list[int] = []
    walk = state(claimed=lambda: claims({7: CLAIM}, reads))
    assert walk.take(7, OLD, changed) == Taken(TakenBy.CLAIMED, claim=CLAIM)
    assert walk.take(8, OLD, changed) == Taken(TakenBy.FREE)
    assert reads == [1]  # read once, for the first subject that would be handed


def test_a_landing_row_s_subject_has_no_hand_and_is_asked_the_same_way() -> None:
    reads: list[int] = []
    walk = state(picked={5}, live={6: LIVE}, claimed=lambda: claims({7: CLAIM}, reads))
    assert [walk.take(n, None).by for n in (5, 6, 7, 8)] == [
        TakenBy.PICKED,
        TakenBy.RUNNING,
        TakenBy.CLAIMED,
        TakenBy.FREE,
    ]
    assert reads == [1]


def test_the_claim_asked_through_the_callers_reader_when_one_is_given() -> None:
    walk = state(claimed=lambda: {7: CLAIM})
    assert walk.take(7, None, claim=lambda n: None) == Taken(TakenBy.FREE)
    assert walk.claims is None  # the state's own reader wasn't asked


def test_a_hand_asked_about_without_what_is_seen_of_it_is_refused() -> None:
    with pytest.raises(ValueError, match="what is seen"):
        state().take(7, OLD)


HANDS = [
    FRESH,
    OLD,
    Hand(SESSION, NOW - dt.timedelta(days=9), ended=End.ERROR, errors=1),
    Hand(SESSION, NOW - dt.timedelta(days=9), idle=True, ended=End.OK),
    Hand(SESSION, NOW - dt.timedelta(days=2), idle=True, ended=End.OK),
    Hand(SESSION, NOW - dt.timedelta(days=9), idle=True, ended=End.OK, waits=WAITS),
    Hand(SESSION, NOW - dt.timedelta(days=9), idle=True, ended=End.OK, wake=True),
]
SEEN = [Seen(True), Seen(False), Seen(None), Seen(True, ends=True), Seen(True, waits=WAITS)]


@pytest.mark.parametrize("had", HANDS)
@pytest.mark.parametrize("seen", SEEN)
def test_a_handed_subject_s_answer_is_taken_again_s(had: Hand, seen: Seen) -> None:
    """#4030's rule, kept exactly: taken now is free (idle: with its days), else held, idle or not"""
    again = taken_again(had, NOW, RETRY, 7, seen)
    found = state().take(7, had, lambda h: seen)
    if again.on is AgainOn.NOW:
        assert found == Taken(TakenBy.FREE, days=(NOW - had.at).days if again.idle else None)
    elif again.idle:
        assert found.by is TakenBy.IDLE and found.hand is not None
        assert found.hand.waits == again.waits
    else:
        assert found == Taken(TakenBy.HANDED, had)


@pytest.mark.parametrize(
    "keys",
    [
        {"by": TakenBy.FREE, "hand": FRESH},
        {"by": TakenBy.HANDED},
        {"by": TakenBy.CLAIMED},
        {"by": TakenBy.RUNNING, "hand": LIVE, "claim": CLAIM},
        {"by": TakenBy.HANDED, "hand": FRESH, "days": 3},
        {"by": TakenBy.IDLE, "hand": FRESH},
    ],
)
def test_an_answer_carries_only_what_its_kind_names(keys: dict[str, object]) -> None:
    with pytest.raises(ValueError):
        Taken(**keys)  # type: ignore[arg-type]


def test_only_a_free_answer_is_free() -> None:
    assert Taken(TakenBy.FREE).free
    assert not Taken(TakenBy.PICKED).free
