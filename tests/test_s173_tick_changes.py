"""Spec 173, slice 16: whether v2's tick walks. Each reason alone is enough, and nothing else is one. A reason
that works mostly ends in a launch, so the golden cases of a tick that starts nothing can't hold them all"""

import datetime as dt
from dataclasses import replace
from typing import Any

import pytest

from shipmill.domain.gate.change_check import Changes, Pull
from shipmill.domain.gate.depends import ListedPull, held_items
from shipmill.domain.gate.gate_records import End, Hand, Handed, Head
from shipmill.domain.gate.gate_session import GateSession
from shipmill.domain.gate.session_state import DEAD_STREAK, Dead, Deaths
from shipmill.domain.gate.walk_records import Cursor
from shipmill.domain.gate.walked import Live
from shipmill.domain.items.label import Labels
from shipmill.domain.reference import ItemRef
from shipmill.forge.open_pulls import open_pulls
from shipmill.reconcile.deciding import at_streak
from shipmill.reconcile.walking import Before, Hands, Limits, Read, changed

from .old_cases import holds

NOW = dt.datetime(2026, 10, 4, 12, tzinfo=dt.UTC)
HOUR = dt.timedelta(hours=1)
MINE = GateSession("s0")
CURSOR = Cursor(NOW - HOUR, "sig")
LIMITS = Limits(24 * HOUR, 24, True, idle_days=3)
OLD, NEW = Head("a" * 40, "SUCCESS"), Head("b" * 40, "SUCCESS")
KEY = "PRS_OPEN #3"


def changes(**given: Any) -> Changes:
    return replace(Changes("sig", pulls={3: Pull(NEW, NOW)}), **given)


def walks(
    *,
    cursor: Cursor | None = CURSOR,
    freed: bool = False,
    live: Live | None = None,
    hand: Hand | None = None,
    fresh: bool = False,
    unseen: bool = False,
    ended: bool = False,
    read: dict[str, bool] | None = None,
    **found: Any,
) -> bool:
    """`changed` on a tick where nothing is a reason but what is given"""
    handed = Handed({} if hand is None else {KEY: hand})
    seen = {"asked": False, "stirred": False, "moved": False, **(read or {})}
    given = Read(changes(**found), handed, {}, pulls=(), **seen)
    hands = Hands(handed, frozenset({KEY} if fresh else ()), ended, unseen)
    return changed(given, hands, cursor, freed, Before(live=live or Live()), LIMITS, NOW)


PAST_RETRY = Hand(MINE, NOW - 25 * HOUR)
PUSHED = Hand(MINE, NOW - HOUR, OLD, ended=End.OK)
IDLE = Hand(MINE, NOW - 73 * HOUR, idle=True)


@holds(
    "test_gate_walk::test_s046_2_each", "test_gate_uncovered::test_a_lapsed", "test_gate_running_reads::test_s103_33"
)
@pytest.mark.parametrize(
    "reason",
    [
        pytest.param({"forced": True}, id="a source that can't tell"),
        pytest.param({"cursor": None}, id="no walk yet"),
        pytest.param({"signature": "other"}, id="another signature"),
        pytest.param({"cursor": replace(CURSOR, claims_until=NOW)}, id="a claim lapsed"),
        pytest.param({"updated": (7,)}, id="an item updated"),
        pytest.param({"window": True}, id="the land window opened"),
        pytest.param({"hand": PAST_RETRY}, id="a hand past retry_hours"),
        pytest.param({"unseen": True}, id="an interactive session died"),
        pytest.param({"ended": True}, id="an end dropped its hand"),
        pytest.param({"read": {"asked": True}}, id="an ended session left a question"),
        pytest.param({"read": {"stirred": True}}, id="an item a hand waits on moved"),
        pytest.param({"read": {"moved": True}}, id="an item a pull request depends on moved"),
        pytest.param({"hand": PUSHED, "fresh": True}, id="a push finished its checks while the session ran"),
        pytest.param({"freed": True}, id="an issue that an open one links was closed"),
        pytest.param({"hand": IDLE}, id="an idle hand is due"),
    ],
)
def test_each_reason_alone_makes_the_tick_walk(reason: dict[str, Any]) -> None:
    assert walks(**reason)


@holds("test_gate_walk::test_s046_2_a_handed")
@pytest.mark.parametrize(
    "found",
    [
        pytest.param({}, id="nothing"),
        pytest.param({"cursor": replace(CURSOR, claims_until=NOW + HOUR)}, id="a claim that holds"),
        pytest.param({"hand": replace(PAST_RETRY, at=NOW - 23 * HOUR)}, id="a hand within retry_hours"),
        pytest.param({"hand": PAST_RETRY, "live": Live({MINE: NOW - 25 * HOUR})}, id="its session still runs"),
        pytest.param({"hand": PUSHED}, id="a push whose end an earlier tick recorded"),
        pytest.param({"hand": replace(PUSHED, head=NEW), "fresh": True}, id="no push"),
        pytest.param({"hand": replace(IDLE, at=NOW - 71 * HOUR)}, id="an idle hand not due"),
    ],
)
def test_what_is_no_reason_leaves_the_tick_quiet(found: dict[str, Any]) -> None:
    assert not walks(**found)


@pytest.mark.parametrize(
    ("draft", "fork", "depends"),
    [(False, False, (ItemRef("o/lib", 12),)), (True, False, ()), (False, True, ())],
    ids=["own", "draft", "fork"],
)
def test_a_draft_and_a_pull_request_from_a_fork_depend_on_nothing(
    draft: bool, fork: bool, depends: tuple[ItemRef, ...]
) -> None:
    """Anyone can write a fork's text, so no item it names is read (S-092-17)"""
    node = {"number": 4, "isDraft": draft, "isCrossRepository": fork, "depends": ["o/lib#12"]}
    (read,) = open_pulls(Changes("sig", known={"prs": [{**node, "labels": [], "assignees": []}]}))
    assert read.depends == depends


def test_an_item_of_a_repo_no_github_login_can_own_is_never_read() -> None:
    """Its name would go into a query (S-092-17)"""
    named = (ItemRef("o-/lib", 1), ItemRef("o/lib", 2))
    assert held_items([ListedPull(4, named, Labels(), ())], (), "o/app") == [ItemRef("o/lib", 2)]


@pytest.mark.parametrize(
    ("label", "assignee", "merger"),
    [("role:maintainer", "Amy", "Amy"), ("bug", "amy", None), ("role:maintainer", "bob", None)],
    ids=["asked for", "assigned alone", "someone else's"],
)
def test_a_pull_request_waits_on_a_maintainer_only_when_its_label_asks_for_one(
    label: str, assignee: str, merger: str | None
) -> None:
    assert ListedPull(4, (), Labels.of([label]), (assignee,)).merger({"amy"}) == merger


@pytest.mark.parametrize(
    ("end", "count", "held"),
    [(End.ERROR, DEAD_STREAK, True), (End.ERROR, DEAD_STREAK - 1, False), (End.LIMIT, DEAD_STREAK, False)],
    ids=["at the streak", "below it", "ends no attempt caused"],
)
def test_only_deaths_of_the_sessions_own_making_hold_an_item_at_their_streak(end: End, count: int, held: bool) -> None:
    """S-046-15; a limit, auth or host end counts no attempt (S-089-6, S-095-2)"""
    assert at_streak(Dead(MINE, None, 60, False, "", Deaths(count, NOW), end=end)) is held
