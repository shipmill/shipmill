"""#3837: a session's process is known by its start time whatever the machine's time zone, and one recorded before
that, in the zone the machine was in, still reads as running"""

import json
import os
import subprocess
import sys
import uuid
from collections.abc import Iterator
from pathlib import Path

import pytest

from shipmill.domain.gate.launch import Launch, Process
from shipmill.host.processes import start_time
from shipmill.store.launches import load_launch, save_launch

from .test_gate import NOW

SESSION = str(uuid.UUID(int=7 << 96 | 4 << 76 | 8 << 60))
ZONES = ("UTC", "Asia/Tokyo", "America/St_Johns", "Asia/Kathmandu", "Pacific/Kiritimati", "Etc/GMT+12")
READ = "import sys; from shipmill.host.processes import start_time; print(start_time(int(sys.argv[1])))"


@pytest.fixture
def live() -> Iterator[int]:
    """A process that runs until the test ends"""
    with subprocess.Popen(["sleep", "300"]) as proc:
        yield proc.pid
        proc.kill()


def out(*cmd: str, zone: str) -> str:
    env = {**os.environ, "TZ": zone, "LC_ALL": "C"}
    return subprocess.run(cmd, capture_output=True, text=True, check=True, env=env).stdout.strip()


def before(folder: Path, pid: int, started: str) -> Path:
    """gate.json as 0.448.4 wrote it: `started` is what `ps -o lstart=` printed in the machine's zone"""
    path = folder / "gate.json"
    record = {"fingerprint": "f", "session": SESSION, "item": "NEW #1", "at": "2026-12-20T09:00:00+00:00"}
    path.write_text(json.dumps({**record, "mode": "headless", "pid": pid, "started": started}), encoding="utf-8")
    return path


def runs(path: Path, now: str) -> bool:
    launch = load_launch(path)
    assert launch is not None
    return launch.runs(lambda _: now)


def test_one_process_reads_the_same_under_two_zones(live: int) -> None:
    read = {out(sys.executable, "-c", READ, str(live), zone=zone) for zone in ZONES}
    assert read == {start_time(live)}


@pytest.mark.parametrize("zone", ZONES)
def test_a_session_recorded_before_the_upgrade_still_runs_in_whatever_zone(
    tmp_path: Path, live: int, zone: str
) -> None:
    path = before(tmp_path, live, out("ps", "-p", str(live), "-o", "lstart=", zone=zone))
    launch = load_launch(path)
    assert launch is not None and launch.runs(start_time)
    save_launch(path, launch)  # as a renewal of its claims does
    assert load_launch(path) == launch


@pytest.mark.parametrize(
    ("recorded", "now"),
    [
        ("Sun Dec 20 09:00:00 2026", "Sun Dec 20 09:20:00 2026 UTC"),  # no zone is 20 minutes off
        ("Sun Dec 20 09:00:01 2026", "Sun Dec 20 09:00:00 2026 UTC"),
        ("Sun Dec 20 09:00:00 2026", "Sat Dec 19 18:00:00 2026 UTC"),  # 15 hours ahead
        ("Sun Dec 20 09:00:00 2026", "Sun Dec 20 22:00:00 2026 UTC"),  # 13 hours behind
        ("no time", "Sun Dec 20 09:00:00 2026 UTC"),
    ],
)
def test_a_reused_pid_isnt_the_session_recorded_before_the_upgrade(tmp_path: Path, recorded: str, now: str) -> None:
    assert not runs(before(tmp_path, 41, recorded), now)


def test_a_reused_pid_an_hour_later_isnt_a_session_recorded_now(tmp_path: Path) -> None:
    path = tmp_path / "gate.json"
    save_launch(path, Launch("f", SESSION, NOW, Process(41, "Sun Dec 20 09:00:00 2026 UTC")))
    assert runs(path, "Sun Dec 20 09:00:00 2026 UTC")
    assert not runs(path, "Sun Dec 20 10:00:00 2026 UTC")


def test_an_older_shipmill_still_finds_the_session_recorded_now(tmp_path: Path, live: int) -> None:
    """A host may go back to 0.448.4, which compares `started` with what ps prints in the machine's zone"""
    path = tmp_path / "gate.json"
    launch = Launch("f", SESSION, NOW, Process(live, start_time(live)))
    save_launch(path, launch)
    env = {**os.environ, "LC_ALL": "C"}
    ps = subprocess.run(["ps", "-p", str(live), "-o", "lstart="], capture_output=True, text=True, check=True, env=env)
    assert json.loads(path.read_text(encoding="utf-8"))["started"] == ps.stdout.strip()
    assert load_launch(path) == launch
