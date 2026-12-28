"""S-173-37: what the old gate's whole-tick tests held of the pre-check (specs 103, 112, 116 and 138),
straight on `reconcile.precheck`, `forge.precheck.read_one` and the gate's side of it"""

import datetime as dt
from dataclasses import dataclass, replace
from pathlib import Path

import pytest

from shipmill.domain.gate.change_check import Changes
from shipmill.domain.gate.gate_records import Flight, InFlight
from shipmill.domain.gate.launch import Launch, Launches, Process
from shipmill.domain.gate.precheck import (
    WHY_MOVED,
    WHY_OUTSIDE,
    WHY_VERSION,
    Answered,
    KeptRead,
    PrecheckReads,
    Prechecks,
)
from shipmill.domain.gate.proposed import Proposes, WriteRun, WriteRuns
from shipmill.domain.gate.session_launch import Session
from shipmill.domain.gate.walk_records import Cursor, SweepFailed, Swept
from shipmill.domain.release.version import Version
from shipmill.forge.precheck import read_one
from shipmill.policy.agents import AgentsConfig, Mode
from shipmill.reconcile.precheck import Prechecked, prechecked, side_reason
from shipmill.store.precheck_side import GateSide
from shipmill.store.proposed import PROPOSED
from shipmill.store.proposed import save as save_proposed
from shipmill.store.walk_records import CURSOR, SWEEP, SWEEP_FAILED, save_cursor, save_sweep_failed, save_swept

NOW = dt.datetime(2026, 12, 28, 9, 0, tzinfo=dt.UTC)
MINUTE, HOUR = dt.timedelta(minutes=1), dt.timedelta(hours=1)
REPO = "octo/demo"
LATEST = f"repos/{REPO}/releases/latest"
OLD, NEW = KeptRead("p", '"1"', "old"), KeptRead("p", '"2"', "new")


@dataclass(frozen=True)
class NothingDue:
    """A gate with nothing due on its own side"""

    def cursor(self) -> Cursor | None:
        return Cursor(NOW - HOUR, "s")

    def retry_due(self) -> bool:
        return False

    idle_due = session_dead = sweep_due = version_new = window_open = working = retry_due

    def launched_alone(self) -> dt.datetime | None:
        return None

    def held(self, working: bool) -> bool:
        return working


def ticked(kept: Prechecks, moved: bool = False) -> Prechecked:
    found = PrecheckReads((NEW if moved else OLD,), ("p",) if moved else (), 0 if moved else 1)
    return prechecked(kept, "main", found, NothingDue(), NOW, ())


# proves: S-103-5
def test_s173_37_only_a_wait_outside_the_repo_brings_a_change_check_on_time_alone() -> None:
    kept = Prechecks((OLD,), NOW - 2 * HOUR, outside=False)
    found = ticked(kept)
    assert (found.runs, found.wanted, found.run.why) == (False, False, ())
    for ago, runs in ((59 * MINUTE, False), (HOUR, True)):
        found = ticked(Prechecks((OLD,), NOW - ago, outside=True))
        assert (found.runs, found.run.why) == (runs, (WHY_OUTSIDE,) if runs else ())


# proves: S-138-12
@pytest.mark.parametrize("ago", [0, 1, 4, 14])
def test_s173_37_a_move_runs_the_change_check_however_soon_after_the_last(ago: int) -> None:
    found = ticked(Prechecks((OLD,), NOW - ago * MINUTE, outside=False), moved=True)
    assert found.runs and found.run.why == (WHY_MOVED,)
    assert found.kept.reads == (OLD,) and found.kept.checked == NOW - ago * MINUTE  # read again until it went through


# proves: S-103-1, S-103-8
def test_s173_37_a_change_check_that_went_through_keeps_its_flight_and_branch() -> None:
    before = Prechecks((OLD,), NOW - HOUR, flight=InFlight(ci=(1,)), default="main")
    kept: list[Prechecks] = []
    tick = ticked(before, moved=True)
    flight = Flight(failing=(8,), default_branch="trunk")
    tick.checked(Changes("s", flight=flight, known={"default_branch": "trunk"}), NOW, kept.append, False)
    tick.checked(Changes("s"), NOW, kept.append, True)
    read, unread = kept
    assert (read.flight, read.default) == (InFlight.of(flight, None), "trunk")
    assert (read.reads, read.checked, read.outside) == ((NEW,), NOW, False)
    assert (unread.flight, unread.default, unread.outside) == (InFlight(ci=(1,)), "main", True)


# proves: S-103-2
def test_s173_37_a_repo_without_a_release_doesnt_move_until_it_has_one() -> None:
    def answers(status: int, body: str = "") -> object:
        def transport(path: str, etag: str | None) -> Answered:
            return status, '"3"', body

        return transport

    none = read_one(LATEST, None, answers(404))  # type: ignore[arg-type]
    assert none.moved and not none.failed  # the first read of it
    again = read_one(LATEST, none.kept, answers(404))  # type: ignore[arg-type]
    assert not again.moved and again.kept.digest == none.kept.digest
    released = read_one(LATEST, again.kept, answers(200, '{"tag_name": "v1"}'))  # type: ignore[arg-type]
    assert released.moved
    assert read_one(LATEST, released.kept, answers(404)).moved  # type: ignore[arg-type]


def side(state: Path, cap: int = 1, launches: Launches | None = None, *listed: Session) -> GateSide:
    config = AgentsConfig(prompt="/t", prs=False, retry_hours=24, max_sessions=cap, mode=Mode.HEADLESS)
    return GateSide(state, lambda: config, launches, listed, NOW, lambda now: False, REPO, {41: "then"}.get)


# proves: S-112-14
def test_s173_37_a_failed_sweep_is_due_for_the_pre_check_once_its_back_off_passed(tmp_path: Path) -> None:
    save_swept(tmp_path / SWEEP, Swept(NOW - 48 * HOUR, (), None))
    assert side(tmp_path).sweep_due()
    for ago, due in ((10 * MINUTE, False), (90 * MINUTE, True)):
        save_sweep_failed(tmp_path / SWEEP_FAILED, SweepFailed(NOW - ago, 2, "boom"))
        assert side(tmp_path).sweep_due() is due


# proves: S-116-6
def test_s173_37_the_gates_live_sessions_hold_the_change_check_at_their_cap(tmp_path: Path) -> None:
    running = Launch("f1", "s1", NOW - HOUR, Process(41, "then"))
    launches = Launches(running, ())
    assert side(tmp_path, 1, launches).held(True) and not side(tmp_path, 1, launches).held(False)
    assert not side(tmp_path, 2, launches).held(True)  # room for one more, whatever the one does
    two = Launches(running, (Launch("f2", "s2", NOW - HOUR, Process(41, "then")),))
    assert side(tmp_path, 2, two).held(False)
    blocked = Session("s3", f"shipmill {REPO}", "waiting", "blocked")
    assert side(tmp_path, 2, launches, blocked).held(False)


# proves: S-047-21
def test_s173_37_a_gate_at_a_new_version_wants_a_change_check(tmp_path: Path) -> None:
    save_cursor(tmp_path / CURSOR, Cursor(NOW - HOUR, "s"))
    save_swept(tmp_path / SWEEP, Swept(NOW, (), None))
    ran = WriteRun(Version(0, 1, 0), None, False)
    save_proposed(tmp_path / PROPOSED, WriteRuns(ran, ran))

    def why(proposes: Proposes | None) -> str | None:
        return side_reason(replace(side(tmp_path), proposes=proposes), NOW)

    assert why(Proposes(Version(0, 2, 0), True, True)) == WHY_VERSION
    assert why(Proposes(Version(0, 1, 0), True, True)) is None and why(None) is None
