"""A start that raises, as when `claude` can't be started: the next tick walks again (#3665), the item is free for any
holder (#3676), and the sessions the tick did start get their ends (#3675)"""

import datetime as dt
from dataclasses import dataclass, replace

import pytest

from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.claim_hub import RefTip
from shipmill.domain.gate.walk_records import Cursor
from shipmill.ops.session_start import HeadlessStart
from shipmill.policy.agents import Mode as SessionMode

from .claims_hub import FakeHub
from .launch_world import FIRST, LaunchWorld, handing, launch, two
from .run_world import ONE, TWO, RunWorld, Started
from .tick_world import HOUR, NOW, claims, config, issue, moved, own, prechecked, standing


def failing(made: LaunchWorld, at: int) -> None:
    made.starts.fails_at = at
    with pytest.raises(ShipmillError, match="could not be started") as raised:
        launch(made)
    assert raised.value.fix == "claude --version"


# -- the change stays unread (#3665)


@pytest.mark.parametrize("mode", list(SessionMode))
def test_3665_a_start_that_fails_puts_the_pre_check_back(mode: SessionMode) -> None:
    made = handing(issue(3), agents={"mode": mode})
    prechecked(made.world)
    failing(made, 1)
    assert made.world.precheck is not None
    assert made.world.prechecks[-1] == made.world.precheck.kept


@pytest.mark.parametrize("at", [1, 2])
def test_3665_above_max_sessions_1_too(at: int) -> None:
    made = two()
    prechecked(made.world)
    failing(made, at)
    assert made.world.precheck is not None
    assert made.world.prechecks[-1] == made.world.precheck.kept


def test_3665_a_second_start_that_fails_has_the_next_tick_walk_again_and_keeps_the_first_hand() -> None:
    made = two()
    before = Cursor(NOW - HOUR, "before", base_red=False)
    made.world.files.cursor_kept = before
    failing(made, 2)
    walk = made.world.files.kept_walk
    assert walk is not None and walk.cursor is not None
    assert (walk.cursor.at, walk.cursor.signature) == (before.at, before.signature)  # every change since is read again
    assert walk.cursor.lapsed(NOW + dt.timedelta(minutes=5))
    assert made.hands() == {"ISSUES NEW #5": FIRST}


# -- the item is free (#3676)


@pytest.mark.parametrize("mode", list(SessionMode))
def test_3676_a_start_that_fails_releases_its_claims(mode: SessionMode) -> None:
    made = handing(issue(3), agents={"mode": mode})
    hub = claims(made.world)
    failing(made, 1)
    assert hub.refs != {} and standing(hub) == {}


def test_3676_above_max_sessions_1_the_session_that_started_keeps_its_own() -> None:
    made = two()
    hub = claims(made.world)
    failing(made, 2)
    assert {n: holder for n, (holder, _) in standing(hub).items()} == {5: str(own(FIRST))}


@dataclass
class ReadsOnce(FakeHub):
    """GitHub that fails every read of the claims after the walk's"""

    read: bool = False

    def matching_refs(self, prefix: str) -> list[RefTip]:
        if self.read:
            raise ShipmillError("HTTP 502")
        self.read = True
        return []


def test_3676_a_release_that_fails_leaves_the_starts_own_error() -> None:
    made = handing(issue(3))
    claims(made.world)
    hub = ReadsOnce()
    before = made.world.claims
    assert before is not None
    made.world.claims = replace(before, make=lambda: hub)
    failing(made, 1)
    assert list(hub.refs) == ["refs/shipmill/claims/3"]  # it lapses by itself


# -- the sessions it did start (#3675)


@dataclass
class FailsSecond(Started):
    count: int = 0

    def headless(self, start: HeadlessStart[str]) -> int:
        self.count += 1
        if self.count == 2:
            raise ShipmillError("claude could not be started")
        return super().headless(start)


def test_3675_a_tick_whose_second_start_fails_journals_the_first_and_its_end() -> None:
    world = RunWorld()
    moved(world.tick)
    world.tick.agents = config(max_sessions=2)
    world.tick.state.tiers[6] = [issue(5), issue(6)]
    world.starts = FailsSecond(world.seen)
    with pytest.raises(ShipmillError, match="could not be started"):
        world.run()
    [entry] = world.journal.entries
    assert (entry.record.action, entry.session, entry.item) == ("ERROR", ONE, issue(5).brief())
    assert [(one.session, one.at) for one in entry.begun] == [(ONE, world.begun)]
    assert [one.session for one in entry.launches] == [ONE]

    world.tick.state.tiers[6] = []
    world.run(later=HOUR)
    assert list(world.journal.ended) == [ONE] and TWO not in world.journal.ended
    assert world.journal.ended[ONE].item == issue(5).brief()


def test_3675_a_tick_that_fails_before_any_start_names_none() -> None:
    world = RunWorld()
    world.tick.files.held = ShipmillError("held.json is malformed")
    with pytest.raises(ShipmillError, match="malformed"):
        world.run()
    [entry] = world.journal.entries
    assert (entry.session, entry.item, entry.launches, entry.begun) == (None, None, (), ())
