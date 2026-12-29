"""Spec 137: a pull request subject's hand ends when every item it depends on (S-160-23: its
reading's depends= or a waits-on pair) closed after the hand, or when a push to it finished its
checks after its session ended ok; otherwise it holds for retry_hours and is read idle as before
(S-137-7 to S-137-14)"""

import datetime as dt
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from shipmill.domain.gate.change_check import Changes, Pull
from shipmill.domain.gate.gate_records import Action, End, Hand, Handed, Head, WaitedItem
from shipmill.domain.gate.gate_session import GateSession
from shipmill.domain.gate.walk_records import CURSOR_OVERLAP, Cursor, Swept
from shipmill.domain.gate.walked import Live
from shipmill.domain.gate.watch_row import WatchRow as Finding
from shipmill.domain.reference import ItemRef
from shipmill.policy.autonomy import Autonomy
from shipmill.store.gate_records import HANDED, save_handed
from shipmill.store.walk_records import CURSOR, save_cursor

from .test_gate_parked_holds import pr
from .test_gate_walk import NOW, REPO, Source
from .tick_parts import Decision, cleared_pulls, tick_walk, walk

OLD = "a" * 40  # the head the hand recorded
NEW = "b" * 40  # a head pushed after it
RETRY = dt.timedelta(hours=24)
WITHIN = NOW - dt.timedelta(hours=2)  # a hand within retry_hours
BEFORE = NOW - dt.timedelta(hours=25)  # a hand past them
UPSTREAM = ItemRef("o/lib", 12)
OWN = ItemRef(REPO, 40)  # an issue, or a merged pull request, of the gate's own repo
OPENED = Finding("PRS_OPEN", REPO, "#4", False, ((4, OLD),), "land")


@dataclass
class Bodies(Source):
    """A state read whose change check lists pull request #4 with what it depends on and this
    head, updated before every hand below unless told otherwise"""

    depends: tuple[str, ...] = ("o/lib#12", f"{REPO}#40")
    head: Head = field(default_factory=lambda: Head(OLD, "SUCCESS"))
    pull_updated: dt.datetime = BEFORE - dt.timedelta(hours=1)

    def changes(self, since: dt.datetime | None) -> Changes:
        self.reads.append("changes")
        pulls = {4: Pull(self.head, self.pull_updated)}
        return Changes(self.signature, self.updated, tag=self.tag, known={"prs": [pr(4, self.depends)]}, pulls=pulls)


def closed(at: dt.datetime) -> WaitedItem:
    return WaitedItem(at, True, at)


def source(*, items: dict[ItemRef, WaitedItem] | None = None, **keys: Any) -> Bodies:
    found = Bodies({3: [OPENED]}, **keys)
    found.items |= items or {}
    return found


def ok(at: dt.datetime, head: str = OLD) -> Hand:
    return Hand(GateSession("s0"), at, Head(head, "SUCCESS"), ended=End.OK)


# -- S-137-7, S-137-8, S-137-9: the wake when the wait clears


def test_s137_7_cleared_pulls_reads_the_latest_close_of_open_non_draft_pull_requests_lines() -> None:
    late, early = NOW - dt.timedelta(hours=1), NOW - dt.timedelta(hours=3)
    read = {UPSTREAM: closed(early), OWN: closed(late), ItemRef("x/y", 7): WaitedItem(NOW, False)}
    own = f"{REPO}#40"
    prs = [pr(4, ("o/lib#12", own)), pr(5, ("o/lib#12", "x/y#7")), pr(6)]
    prs += [pr(7, (own,), draft=True), pr(8, (own,), fork=True), pr(9, (f"{REPO}#4",))]
    pulls = {int(p["number"]): Pull(Head(OLD, "SUCCESS"), NOW) for p in prs}
    # #5 names an open item, #6 none, #7 is a draft, #8 a fork's (D-16), #9 an open pull request the check lists
    assert cleared_pulls(Changes("sig", known={"prs": prs}, pulls=pulls), read) == {4: late}


# -- S-137-10, S-137-11, S-137-12: the review after a push


def pushed(rollup: str | None) -> Bodies:
    """#4 depending on nothing, pushed to NEW since its hand, updated after it"""
    return source(depends=(), head=Head(NEW, rollup), pull_updated=NOW - dt.timedelta(minutes=30))


def test_s137_10_the_tick_recording_its_ok_end_is_a_change_once(tmp_path: Path) -> None:
    """At max_sessions above 1 the checks' own change may be read while the session still ran:
    the tick that records its ok end walks, and hands it"""
    save_handed(tmp_path / HANDED, Handed({"PRS_OPEN #4": Hand(GateSession("s0"), WITHIN, Head(OLD, "SUCCESS"))}))
    save_cursor(tmp_path / CURSOR, Cursor(NOW - CURSOR_OVERLAP, "sig"))

    def ticked(ended: End | None) -> Decision:
        found = tick_walk(
            pushed("SUCCESS"),
            tmp_path,
            (),
            None,
            None,
            False,
            NOW,
            RETRY,
            48,
            Autonomy.PROPOSE,
            ends=lambda session: ended,
            repo=REPO,
        )
        return found.decision

    unended = ticked(None)
    assert unended.walk is not None and not unended.walk.change and unended.action is Action.UNCHANGED
    done = ticked(End.OK)
    assert done.walk is not None and done.walk.change and done.action is Action.LAUNCH


def test_s137_12_a_live_sessions_subject_is_not_handed_by_its_new_head() -> None:
    hands = Handed({"PRS_OPEN #4": ok(WITHIN)})
    changes = Changes("sig", pulls={4: Pull(Head(NEW, "SUCCESS"), NOW)})
    found = walk(
        Source({3: [OPENED]}),
        changes,
        Swept(NOW, (), None),
        hands,
        NOW,
        RETRY,
        True,
        live=Live({GateSession("s0"): WITHIN}, numbers={4: GateSession("s0")}),
        cleared={4: NOW - dt.timedelta(minutes=5)},
    )
    assert found.item is None and found.taken == OPENED
