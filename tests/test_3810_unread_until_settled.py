"""#3810: a tick marks the change read in precheck.json once it settled, so after any failure between its walk and the
end of its launch the next tick walks again"""

from collections.abc import Callable, Sequence
from dataclasses import dataclass

import pytest

from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.change_check import Changes
from shipmill.domain.gate.gate_records import Action
from shipmill.domain.gate.walk_records import Swept
from shipmill.domain.gate.watch_row import WatchRow
from shipmill.policy.agents import Mode
from shipmill.reconcile.launching import WalkRead
from shipmill.reconcile.tick import tick

from .launch_world import FIRST, LaunchedFiles, LaunchWorld, handing, launch, two
from .tick_world import NOW, Files, State, World, calm, ended, issue, moved, prechecked

FULL = OSError(28, "No space left on device")


def digests(world: World) -> list[str | None]:
    """The reads each precheck.json the tick kept holds: old, the change is still to be read; new, it was"""
    return [read.digest for kept in world.prechecks for read in kept.reads]


class FailedTier4(State):
    """A state whose read of the items waiting on a decision fails"""

    def tier(self, number: int, changes: Changes) -> list[WatchRow]:
        if number == 4:
            raise ShipmillError("HTTP 502")
        return super().tier(number, changes)


@dataclass
class FullDisk(Files):
    """State files where sweep.json can't be saved"""

    def keep_swept(self, swept: Swept) -> None:
        raise FULL


@dataclass
class NoSnapshot(LaunchedFiles):
    """A launch whose snapshot.json can't be saved"""

    def keep_snapshot(self, read: WalkRead) -> None:
        raise FULL


# proves: S-138-13
def test_3810_a_failed_read_of_tier_4_after_the_walk_leaves_the_change_unread() -> None:
    world = moved(calm())
    prechecked(world)
    world.state = FailedTier4(**vars(world.state))
    world.state.tiers[1] = [WatchRow("INCIDENT_OPEN", "#9", "production: down 1 h", True)]
    world.state.found = Changes("sig", updated=(3,), asked=True)
    world.github.source = world.state
    with pytest.raises(ShipmillError, match="HTTP 502"):
        tick(world.ports(), world.given())
    assert "tier 1" in world.seen and set(digests(world)) == {"old"}


# proves: S-138-13
def test_3810_a_failed_save_after_the_walk_leaves_the_change_unread() -> None:
    world = moved(calm())
    prechecked(world)
    world.files = FullDisk(**vars(world.files))
    with pytest.raises(OSError, match="No space left"):
        tick(world.ports(), world.given(sweep=True))
    assert set(digests(world)) == {"old"}


# proves: S-138-13
@pytest.mark.parametrize(
    "made", [lambda: handing(issue(3)), lambda: handing(issue(3), agents={"mode": Mode.INTERACTIVE}), two]
)
def test_3810_a_failed_save_at_the_launch_never_marks_the_change_read(made: Callable[[], LaunchWorld]) -> None:
    """Never, rather than read and put back: on a full disk the put back fails as the save did"""
    world = made()
    prechecked(world.world)
    world.files = NoSnapshot(world.world)
    with pytest.raises(OSError, match="No space left"):
        launch(world)
    assert world.starts.begun == [] and world.starts.texts == []
    assert set(digests(world.world)) == {"old"}


def after(seen: Sequence[str], first: str, then: str) -> bool:
    return seen.index(first) < seen.index(then)


def noting(world: World) -> None:
    """Each precheck.json kept is named in `seen`, with whether it marks the change read"""

    class Kept(list):  # type: ignore[type-arg]
        def append(self, kept) -> None:  # type: ignore[no-untyped-def]
            world.seen.append(f"precheck {kept.reads[0].digest}")
            super().append(kept)

    world.prechecks = Kept()


# proves: S-103-8
def test_3810_a_tick_that_starts_nothing_marks_the_change_read_after_its_walk_is_on_record() -> None:
    world = moved(calm())
    prechecked(world)
    noting(world)
    assert ended(tick(world.ports(), world.given())).decision.action is Action.QUIET
    assert after(world.seen, "write the walk", "precheck new")
    assert digests(world)[-1] == "new" and world.prechecks[-1].checked == NOW


# proves: S-103-8
@pytest.mark.parametrize("made", [lambda: handing(issue(3)), two])
def test_3810_a_launch_marks_the_change_read_once_its_sessions_started(made: Callable[[], LaunchWorld]) -> None:
    world = made()
    prechecked(world.world)
    noting(world.world)
    assert launch(world).chosen.session == FIRST
    assert after(world.world.seen, f"start {world.starts.begun[-1].session}", "precheck new")
    assert digests(world.world).count("new") == 1 and world.world.prechecks[-1].checked == NOW
