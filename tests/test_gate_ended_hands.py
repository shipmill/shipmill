"""Spec 089: what a hand's recorded end means for the walk. Only a hand whose session ended ok
turns idle (S-089-3); one whose session ended limit, auth, or error drops on the tick that
records it, whichever session gate.json names (S-089-4); an ok end that wrote nothing behaves
as before (S-089-14)"""

import datetime as dt

import pytest

from shipmill.domain.gate.change_check import Changes, Pull
from shipmill.domain.gate.gate_records import End, Hand, Handed, Head
from shipmill.domain.gate.gate_session import GateSession
from shipmill.domain.gate.walk_records import Swept
from shipmill.domain.gate.watch_row import WatchRow as Finding

from .test_gate_walk import NOW, REPO, Source
from .tick_parts import walk

SHA = "a" * 40
HEAD = Head(SHA, "SUCCESS")
DAY = dt.timedelta(hours=24)
MINUTES_15 = dt.timedelta(minutes=15)
BEFORE = NOW - dt.timedelta(hours=25)  # a hand past retry_hours (24)
OK = {"type": "result", "subtype": "success", "is_error": False, "result": "Nothing to do on #3"}
FAILED = {"type": "result", "subtype": "error_during_execution", "is_error": True}
REFUSED = {"type": "result", "subtype": "success", "is_error": True, "api_error_status": 401}
# the events a session a usage limit stopped writes, as cf076ed3's and b65d4d03's logs hold them
INIT = {"type": "system", "subtype": "init"}
REJECTED = {
    "type": "rate_limit_event",
    "rate_limit_info": {"status": "rejected", "resetsAt": 1795608000, "rateLimitType": "seven_day"},
}
REFUSED_429 = {"type": "assistant", "api_error_status": 429}
LIMITED = {"type": "result", "subtype": "success", "is_error": True, "api_error_status": 429, "num_turns": 1}
ENDS = {End.OK: (INIT, OK), End.LIMIT: (INIT, REJECTED, REFUSED_429, LIMITED), End.AUTH: (INIT, REFUSED)}
ENDS[End.ERROR] = (INIT, FAILED)


def prs(*numbers: int) -> Finding:
    return Finding(
        "PRS_OPEN", REPO, " ".join(f"#{n}" for n in numbers), False, tuple((n, SHA) for n in numbers), "land"
    )


def unchanged(*numbers: int, at: dt.datetime = BEFORE) -> dict[int, Pull]:
    """Open pull requests nobody wrote on since a hand at at, their head the hand's"""
    return {n: Pull(HEAD, at - dt.timedelta(hours=1)) for n in numbers}


# -- S-089-3: only an ok end turns idle


@pytest.mark.parametrize("end", [End.LIMIT, End.AUTH, End.ERROR])
def test_s089_3_a_walk_never_marks_idle_a_hand_whose_session_didnt_end_ok(end: End) -> None:
    hands = Handed({"PRS_OPEN #3": Hand(GateSession("s0"), BEFORE, HEAD, ended=end)})
    changes = Changes("sig", (), pulls=unchanged(3))
    found = walk(Source({3: [prs(3)]}), changes, Swept(NOW, (), None), hands, NOW, DAY, True)
    assert found.item == prs(3) and not any(h.idle for h in found.handed.hands.values())
    ok = Handed({"PRS_OPEN #3": Hand(GateSession("s0"), BEFORE, HEAD, ended=End.OK)})
    found = walk(Source({3: [prs(3)]}), changes, Swept(NOW, (), None), ok, NOW, DAY, True)
    assert found.item is None and found.handed.hands["PRS_OPEN #3"].idle  # S-061-5, as before


# -- S-089-4: a hand drops on the tick that records its end


def test_s089_4_the_tick_that_records_an_end_drops_limit_and_auth_and_backs_off_error() -> None:
    """A limit or auth hand drops, whichever tick recorded its end (#1602); an error one is held
    for its backoff (S-089-11), an earlier tick's as that tick left it; an ok one ends its run"""
    held = Hand(GateSession("earlier error"), NOW, HEAD, ended=End.ERROR, errors=1, until=NOW + MINUTES_15)
    hands = Handed(
        {
            "PRS_OPEN #3": Hand(GateSession("dead"), NOW, HEAD, ended=End.ERROR),
            "PRS_OPEN #4": Hand(GateSession("limited"), NOW, HEAD, ended=End.LIMIT),
            "PRS_OPEN #5": Hand(GateSession("ok"), NOW, HEAD, ended=End.OK, errors=2),
            "PRS_OPEN #6": Hand(GateSession("running"), NOW, HEAD),
            "PRS_OPEN #7": Hand(GateSession("earlier"), NOW, HEAD, ended=End.AUTH),
            "PRS_OPEN #8": held,
        }
    )
    found = hands.settled(["PRS_OPEN #3", "PRS_OPEN #4", "PRS_OPEN #5", "PRS_OPEN #6"], lambda h: NOW, DAY).hands
    assert set(found) == {"PRS_OPEN #3", "PRS_OPEN #5", "PRS_OPEN #6", "PRS_OPEN #8"}
    assert (found["PRS_OPEN #3"].errors, found["PRS_OPEN #3"].until) == (1, NOW + dt.timedelta(minutes=15))
    assert found["PRS_OPEN #5"].errors == 0
    assert found["PRS_OPEN #8"] == held  # not backed off a second time
