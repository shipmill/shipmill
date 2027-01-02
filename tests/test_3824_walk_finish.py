"""Issue 3824, step 1: `finish` builds the walk's `Walked` by field names, for a walk that stopped at
the items it holds and for one that read every tier, each field in the slot `walk` filled before"""

import datetime as dt

from shipmill.domain.gate.claim import Claim, ClaimNumber, Holder, Until
from shipmill.domain.gate.gate_records import Hand, Handed
from shipmill.domain.gate.gate_session import GateSession
from shipmill.domain.gate.start import Held, Room
from shipmill.domain.gate.walk_records import Questions, Swept
from shipmill.domain.gate.walked import Picked, Walked
from shipmill.domain.gate.watch_row import WatchRow
from shipmill.domain.items.clause import Clause
from shipmill.domain.items.holder import Holder as ItemHolder
from shipmill.reconcile.walk import finish

NOW = dt.datetime(2027, 1, 1, 12, tzinfo=dt.UTC)
FIRST = WatchRow("ISSUES", "#7 #8", "", True)
SECOND = WatchRow("PRS_OPEN", "#20", "", True)
ROWS = (FIRST, SECOND)
SWEPT = Swept(NOW, (), None)
HAND = Hand(GateSession("s1"), NOW - dt.timedelta(hours=1))
HANDED = Handed({"ISSUES:7": HAND})
CLAIM = Claim(ClaimNumber(8), Holder("someone"), Until(NOW + dt.timedelta(minutes=30)))
LAPSE = NOW + dt.timedelta(minutes=30)
QUESTIONS = Questions(2, (3, 4), (9,))
KEPT = frozenset({"ISSUES:5"})
LISTED = frozenset({5, 7, 8})
HELD = ((9, (Held(Clause.WIP, "no room", "a slot frees", ItemHolder.MAINTAINER),)),)
ROOM = Room(1, (11,), 0)


def test_a_walk_that_stopped_at_its_picks_hands_the_first_and_names_the_rest() -> None:
    first = Picked(FIRST, 3, (7,), ((7, 4),))
    rest = Picked(SECOND, 5)
    taken = (SECOND, HAND, "PRS_OPEN:20", None)
    walked = finish(
        [first, rest],
        taken,
        tiers=(1, 2, 3),
        rows=ROWS,
        swept=SWEPT,
        handed=HANDED,
        claims_until=LAPSE,
        questions=QUESTIONS,
        kept=KEPT,
        listed=LISTED,
        checks={"PRS_OPEN:20": "abc1234"},
        held=HELD,
        wip=ROOM,
    )
    assert walked == Walked(
        FIRST,
        3,
        None,
        None,
        (1, 2, 3),
        ROWS,
        SWEPT,
        None,
        (7,),
        HANDED,
        ((7, 4),),
        None,
        LAPSE,
        QUESTIONS,
        KEPT,
        LISTED,
        (rest,),
        None,
        HELD,
        ROOM,
    )


def test_a_walk_that_read_every_tier_names_the_first_item_it_found_taken() -> None:
    taken = (FIRST, None, "ISSUES:8", CLAIM)
    walked = finish(
        (),
        taken,
        tiers=(1, 2, 3),
        rows=ROWS,
        swept=SWEPT,
        handed=HANDED,
        claims_until=LAPSE,
        questions=QUESTIONS,
        kept=KEPT,
        listed=LISTED,
        checks={"ISSUES:8": "abc1234", "ISSUES:7": "def5678"},
        held=HELD,
        wip=ROOM,
    )
    assert walked == Walked(
        None,
        None,
        FIRST,
        None,
        (1, 2, 3),
        ROWS,
        SWEPT,
        "ISSUES:8",
        (),
        HANDED,
        (),
        CLAIM,
        LAPSE,
        QUESTIONS,
        KEPT,
        LISTED,
        (),
        "abc1234",
        HELD,
        ROOM,
    )


def test_a_walk_that_found_nothing_taken_names_no_item_no_hand_and_no_checks() -> None:
    walked = finish(
        (),
        None,
        tiers=(1, 2, 3),
        rows=ROWS,
        swept=SWEPT,
        handed=HANDED,
        claims_until=None,
        questions=None,
        kept=frozenset(),
        listed=None,
        checks={"ISSUES:8": "abc1234"},
        held=(),
        wip=None,
    )
    assert walked == Walked(None, None, None, None, (1, 2, 3), ROWS, SWEPT, handed=HANDED)
