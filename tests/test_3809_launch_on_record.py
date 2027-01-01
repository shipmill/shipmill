"""#3809: a headless launch is in gate.json before its process starts and completed after, so a session whose record
can't be completed keeps its worktree and its place; a launch that didn't start is taken back whole"""

import datetime as dt
import errno
import json
import os
import shlex
import signal
import subprocess
import sys
import uuid
from pathlib import Path

import pytest

from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.launch import Launch, Launches, Process
from shipmill.host.claude_session import spawn_detached
from shipmill.host.processes import start_time
from shipmill.ops.session_start import HeadlessStart
from shipmill.ops.session_stop import stop_stalled
from shipmill.store.launches import load_launch, load_launches, running_launches, save_launch, save_launches
from shipmill.store.live_sessions import still_running
from shipmill.store.session_log import SessionLog

from .gate_world import CONFIG, NEW, Worlds
from .launch_world import FIRST, SECOND, TICK, LaunchWorld, Starts, handing, launch, two
from .tick_world import NOW, claims, issue, launched, own, standing

FULL = OSError(errno.ENOSPC, "No space left on device")
FAILURES = [FULL, ShipmillError("gate.json can't be written")]


def failing(made: LaunchWorld, save: int, error: Exception) -> None:
    made.world.launches.fails = {save: error}
    with pytest.raises(type(error)):
        launch(made)


def begun(made: LaunchWorld) -> list[str]:
    return [str(start.session) for start in made.starts.begun]


# the launch itself


class Watching(Starts):
    """Claude Code that looks at gate.json as it starts a session"""

    made: LaunchWorld
    found: list[Launches | None]

    def headless(self, start: HeadlessStart[str]) -> int:
        self.found.append(self.made.world.launches.kept)
        return super().headless(start)


@pytest.mark.parametrize("cap", [1, 2])
def test_a_launch_is_on_record_before_its_process_starts_and_completed_after(cap: int) -> None:
    made = handing(issue(5), max_sessions=cap)
    claims(made.world)
    starts = Watching(made.world.seen)
    starts.made, starts.found = made, []
    made.starts = starts
    launch(made)
    [before] = starts.found
    after = made.kept()
    assert before is not None and before.newest.starting and before.newest.process == TICK
    assert (before.newest.session, before.newest.item) == (after.session, after.item)
    assert (before.newest.claims, before.newest.worktree) == (after.claims, after.worktree)
    assert not after.starting and after.process == Process(101, "Sun Oct  4 12:00:00 2026")


@pytest.mark.parametrize("error", FAILURES)
@pytest.mark.parametrize("cap", [1, 2])
def test_a_launch_that_cant_be_recorded_starts_nothing_and_gives_everything_back(cap: int, error: Exception) -> None:
    made = handing(issue(5), max_sessions=cap)
    hub, before = claims(made.world), launched("old", "NEW #4")
    made.world.launches.kept = Launches(before)
    failing(made, 1, error)
    assert begun(made) == [] and standing(hub) == {} and made.trees.there == []
    assert made.world.launches.kept == Launches(before) and made.world.files.kept_walk is None


@pytest.mark.parametrize("error", FAILURES)
def test_a_second_launch_that_cant_be_recorded_leaves_the_first_alone(error: Exception) -> None:
    made = two()
    hub = claims(made.world)
    failing(made, 3, error)
    assert begun(made) == [FIRST] and made.kept().session == FIRST and not made.kept().starting
    assert {n: holder for n, (holder, _) in standing(hub).items()} == {5: str(own(FIRST))}
    assert [path.name for path in made.trees.there] == [f"gate-{FIRST}"]
    assert made.hands() == {"ISSUES NEW #5": FIRST}


@pytest.mark.parametrize("cap", [1, 2])
def test_a_start_that_fails_puts_back_the_launch_before_it(cap: int) -> None:
    made = handing(issue(5), max_sessions=cap)
    before = Launches(launched("old", "NEW #4"))
    made.world.launches.kept = before
    made.starts.fails_at = 1
    with pytest.raises(ShipmillError, match="could not be started"):
        launch(made)
    assert made.world.launches.kept == before


@pytest.mark.parametrize("error", FAILURES)
@pytest.mark.parametrize("cap", [1, 2])
def test_a_session_whose_record_cant_be_completed_keeps_all_it_has(cap: int, error: Exception) -> None:
    made = handing(issue(5), max_sessions=cap)
    hub = claims(made.world)
    failing(made, 2, error)
    assert begun(made) == [FIRST] and made.kept().session == FIRST and made.kept().starting
    assert {n: holder for n, (holder, _) in standing(hub).items()} == {5: str(own(FIRST))}
    assert [path.name for path in made.trees.there] == ([] if cap == 1 else [f"gate-{FIRST}"])
    assert made.hands() == {"ISSUES NEW #5": FIRST}
    assert SECOND not in begun(made)


# what a reader finds in gate.json between the two saves


def gone() -> Process:
    """A process that ended, as the tick that started a session"""
    with subprocess.Popen(["sleep", "30"]) as proc:
        found = Process(proc.pid, start_time(proc.pid))
        proc.kill()
    return found


def starting(state: Path, tick: Process) -> Path:
    path = state / "gate.json"
    save_launch(path, Launch("f", FIRST, NOW, tick, item="NEW #5", starting=True))
    return path


def running(path: Path) -> set[str]:
    return running_launches(load_launches(path), start_time, NOW + dt.timedelta(minutes=5))


def test_a_starting_launch_runs_while_its_tick_does(tmp_path: Path) -> None:
    path = starting(tmp_path, Process(os.getpid(), start_time(os.getpid())))
    assert running(path) == {FIRST}


def test_once_its_tick_is_gone_a_starting_launch_runs_while_its_session_holds_its_log(tmp_path: Path) -> None:
    path = starting(tmp_path, gone())
    assert running(path) == set()  # no process was ever started
    log = SessionLog.of(tmp_path, FIRST).path
    pid = spawn_detached(["sleep", "30"], tmp_path, log, os.environ)
    try:
        assert running(path) == {FIRST}
        found = load_launch(path)
        assert found is not None
        save_launch(path, found)  # as a renewal of its claims does
        assert running(path) == {FIRST}
        still = still_running(found, tmp_path, start_time, NOW)
        assert still is not None and still.running.session == FIRST
    finally:
        os.kill(pid, signal.SIGKILL)
        os.waitpid(pid, 0)
    assert running(path) == set()


def test_a_session_outlives_the_process_that_started_it_and_still_holds_its_log(tmp_path: Path) -> None:
    """The tick killed right after its start, before it could complete the record"""
    path = starting(tmp_path, gone())
    code = (
        "import os, sys; from pathlib import Path; from shipmill.host.claude_session import spawn_detached;"
        "print(spawn_detached(['sleep', '30'], Path(sys.argv[1]), Path(sys.argv[2]), os.environ), flush=True);"
        "os._exit(9)"
    )
    log = SessionLog.of(tmp_path, FIRST).path
    tick = subprocess.run([sys.executable, "-c", code, str(tmp_path), str(log)], capture_output=True, text=True)
    try:
        assert tick.returncode == 9 and running(path) == {FIRST}
    finally:
        os.kill(int(tick.stdout), signal.SIGKILL)


@pytest.mark.parametrize("dry_run", [False, True])  # a dry run says what a real one does
def test_a_stalled_session_whose_pid_isnt_on_record_is_never_signalled(tmp_path: Path, dry_run: bool) -> None:
    path = starting(tmp_path, Process(os.getpid(), start_time(os.getpid())))
    found, signalled = load_launch(path), list[int]()

    def stop(pid: int) -> bool:
        signalled.append(pid)
        return True

    assert found is not None
    said = stop_stalled(found, tmp_path / "x.log", start_time, stop, NOW, dry_run)
    assert signalled == [] and said.first is None and "nothing is stopped" in said.said


def test_an_older_shipmill_reads_a_starting_launch_as_its_ticks_process(tmp_path: Path) -> None:
    """It ignores the key it doesn't know, and finds a pid and a start time, as in any headless record"""
    data = json.loads(starting(tmp_path, TICK).read_text(encoding="utf-8"))
    assert data.pop("starting") is True
    assert (data["mode"], data["pid"], data["session"]) == ("headless", TICK.pid, FIRST)
    assert data["started"] == TICK.started
    (tmp_path / "gate.json").write_text(json.dumps(data), encoding="utf-8")
    assert load_launch(tmp_path / "gate.json") == Launch("f", FIRST, NOW, TICK, item="NEW #5")


def test_a_save_the_disk_refuses_is_a_shipmill_error_and_leaves_the_record(tmp_path: Path) -> None:
    path = tmp_path / "gate.json"
    before = Launches(Launch("f", FIRST, NOW, TICK))
    save_launches(path, before)
    tmp_path.chmod(0o500)  # no temporary file of the write's own can be made beside it (#3871)
    try:
        with pytest.raises(ShipmillError, match="gate.json can't be written") as raised:
            save_launches(path, Launches(Launch("f", str(uuid.UUID(SECOND)), NOW, TICK)))
    finally:
        tmp_path.chmod(0o755)
    assert raised.value.fix is not None and load_launches(path) == before


# the whole gate, its tick cut between the two saves


@pytest.mark.parametrize(("cap", "how"), [(1, "refused"), (2, "killed")])  # each runs three whole ticks
def test_the_next_tick_finds_a_session_whose_tick_couldnt_complete_its_record(
    worlds: Worlds, tmp_path: Path, cap: int, how: str
) -> None:
    world = worlds.made(CONFIG + f"max_sessions = {cap}\n")
    # refused: the state folder takes no temporary file of the write's own (#3871)
    cut = "kill -9 $PPID" if how == "killed" else f"chmod a-w {shlex.quote(str(world.state))}"
    kept = shlex.quote(str(world.state / "gate.json"))
    # the tick reads the session's start time once its launch is on record and before it completes it
    world.program("ps", f'if grep -qs \'"starting"\' {kept}; then {cut}; fi\nexec /bin/ps "$@"')
    try:
        first = world.gate()
        assert first.returncode == (2 if how == "refused" else -signal.SIGKILL)
        # the folder refuses tick.json's write after gate.json's, and the last refusal is the one said
        assert how == "killed" or "can't be written" in first.stderr
        (tmp_path / "bin" / "ps").unlink()
        world.state.chmod(0o755)
        record = json.loads((world.state / "gate.json").read_text(encoding="utf-8"))
        assert record["starting"] is True and record["claims"]["numbers"] == [NEW]
        draft = world.checkout / "tmp" / "comment.md"
        draft.parent.mkdir(exist_ok=True)
        draft.write_text("the session's", encoding="utf-8")
        world.until(lambda: len(world.calls("started")) == 1)

        second = world.gate()
        assert second.returncode == 0 and record["session"][:8] in second.stdout and draft.exists()
        assert cap == 2 or "RUNNING: " in second.stdout
        assert cap == 1 or Path(record["worktree"]).is_dir()
        found = load_launches(world.state / "gate.json")
        assert found is not None
        items = {launch.session: launch.item for launch in (found.newest, *found.others)}
        assert items.pop(record["session"]) == record["item"]
        assert record["item"] not in items.values()  # above 1 the room left may take another
    finally:
        world.end()

    log = SessionLog.of(world.state, record["session"])
    world.until(lambda: not log.held())
    third = world.gate()
    assert third.returncode == 0 and "RUNNING" not in third.stdout  # its place is free again
    assert cap == 1 or not Path(record["worktree"]).exists()
