"""#4018: a stand-in `claude -p` session of a `World` ends with its test, whatever the test's outcome, and on its own
deadline when nothing ends it"""

import subprocess
import sys
from pathlib import Path

from .gate_world import HOME, Worlds, noted

FAILING = """from tests.gate_world import World


def test_fails_after_it_started_a_session(worlds) -> None:
    world = worlds.made()
    assert world.gate().returncode == 0
    world.until(lambda: len(world.calls("started")) == 1)
    raise AssertionError("on purpose")
"""


def alive(pid: int) -> bool:
    ran = subprocess.run(["ps", "-o", "stat=", "-p", str(pid)], capture_output=True, text=True, check=False)
    return ran.returncode == 0 and not ran.stdout.startswith("Z")


def stand_ins(under: Path) -> list[str]:
    """The stand-in sessions still running whose root is under a folder, and no other run's"""
    ran = subprocess.run(["ps", "-A", "-o", "pid=,args="], capture_output=True, text=True, check=True)
    return [line for line in ran.stdout.splitlines() if f"gate_world.py claude {under}" in line]


def test_4018_a_test_that_fails_after_it_started_a_session_leaves_no_stand_in_running(tmp_path: Path) -> None:
    inner, base = tmp_path / "inner", (tmp_path / "base").resolve()
    inner.mkdir()
    (inner / "pytest.ini").write_text("[pytest]\n", encoding="utf-8")
    (inner / "conftest.py").write_text("from tests.conftest import worlds  # noqa: F401\n", encoding="utf-8")
    (inner / "test_failing.py").write_text(FAILING, encoding="utf-8")
    cmd = [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "-c", str(inner / "pytest.ini")]
    cmd += ["--rootdir", str(inner), "--basetemp", str(base), str(inner / "test_failing.py")]
    ran = subprocess.run(cmd, capture_output=True, text=True, cwd=HOME, timeout=120, check=False)

    assert ran.returncode == 1 and "1 failed" in ran.stdout and "on purpose" in ran.stdout, ran.stdout + ran.stderr
    [started] = base.rglob("started.jsonl")
    [pid] = [int(line.strip('[]"\n')) for line in started.read_text(encoding="utf-8").splitlines()]
    assert not alive(pid) and stand_ins(base) == []


def test_4018_a_stand_in_session_ends_by_itself_past_its_deadline(worlds: Worlds) -> None:
    world = worlds.made(deadline=1)
    assert world.gate().returncode == 0
    world.until(lambda: len(world.calls("started")) == 1)
    [[pid]] = world.calls("started")
    world.until(lambda: not alive(int(pid)))  # no end(): the fixture's teardown comes after this


def test_4018_teardown_leaves_alone_a_process_that_took_an_ended_stand_ins_pid(tmp_path: Path) -> None:
    """A stand-in that exited mid-test leaves its pid free for any process, another run's or the host's"""
    with subprocess.Popen(["sleep", "60"]) as other:
        try:
            with Worlds(tmp_path) as made:
                world = made.made()
                noted(world.root, "started", [str(other.pid)])  # as though a stand-in's pid were taken
            assert other.poll() is None
        finally:
            other.kill()
