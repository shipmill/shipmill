"""S-173-27, S-173-28: a gate takes over from another version. The last release's gate starts a session and v2's
ticks read it, and the way back, v2's starts one and the release's ticks read it: running, then ended with its claim
freed. Both run as commands in a `World`, the release from its published wheel through uvx, the one download here"""

import json
import os
import shutil
import subprocess
import sys
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from .gate_world import HERE, NEW, World

RELEASED = "0.420.0"  # the last release with the old gate, the one the way back returns to
REL = (shutil.which("uvx") or "uvx", f"shipmill=={RELEASED}")  # by its path: a world has a `uvx` of its own


@pytest.fixture(scope="module")
def uv() -> dict[str, str]:
    """What uvx needs in a home of the test's own: the host's cache and this Python. Offline the wheel can't be had,
    and the test is skipped; CI has it always"""
    cache = subprocess.run(["uv", "cache", "dir"], capture_output=True, text=True, check=True).stdout.strip()
    env = {"UV_CACHE_DIR": cache, "UV_PYTHON": sys.executable}
    got = subprocess.run([*REL, "--version"], capture_output=True, text=True, env=os.environ | env)
    if got.returncode and "CI" not in os.environ:
        pytest.skip(f"shipmill {RELEASED} can't be fetched: {got.stderr.strip()[-200:]}")
    assert got.returncode == 0, got.stderr
    return env


def kept(world: World, name: str = "gate.json") -> dict[str, Any]:
    found: dict[str, Any] = json.loads((world.state / name).read_text(encoding="utf-8"))
    return found


def ended(world: World) -> None:
    """The session's process gone, as its log's last line says"""
    [log] = (world.state / "sessions").glob("*.log")
    world.end()
    world.until(lambda: '"result"' in log.read_text(encoding="utf-8"))


def freed(world: World) -> bool:
    """Whether #9's claim has lapsed, by the time its newest commit gives"""
    until = world.claim(NEW).split("until: ")[1].split()[0]
    return datetime.fromisoformat(until) <= datetime.now(UTC)


def started(world: World, by: Sequence[str], env: dict[str, str]) -> str:
    done = world.gate(by=by, more=env)
    assert (done.returncode, done.stderr) == (0, ""), done.stderr
    assert "LAUNCH: ISSUES UNREAD acme/web" in done.stdout
    record = kept(world)
    assert record["claims"]["numbers"] == [NEW] and not freed(world)
    return str(record["session"])


@pytest.mark.parametrize(
    ("before", "after"),
    [
        pytest.param(REL, HERE, id="S-173-27-the-release-then-v2"),
        pytest.param(HERE, REL, id="S-173-28-v2-then-the-release"),
    ],
)
def test_s173_27_s173_28_a_gate_reads_the_other_versions_session_running_then_ended(
    tmp_path: Path, uv: dict[str, str], before: Sequence[str], after: Sequence[str]
) -> None:
    world = World.made(tmp_path)
    session = started(world, before, uv)

    running = world.gate(by=after, more=uv)
    assert (running.returncode, running.stderr) == (0, "")
    assert f"RUNNING: session {session} on ISSUES UNREAD acme/web" in running.stdout
    assert kept(world)["session"] == session and not freed(world)

    ended(world)
    over = world.gate(by=after, more=uv)
    assert (over.returncode, over.stderr) == (0, "")
    assert "checked: session ended" in over.stdout
    assert freed(world), "the ended session's claim is freed"
    assert kept(world)["session"] != session, "the next work went to a session of its own"

    last = world.gate(by=after, more=uv)
    assert (last.returncode, last.stderr) == (0, "")
    assert world.calls("unknown") == [], "every read had its recorded answer"


def test_s173_28_the_way_back_reads_what_v2_left_after_a_sessions_end(tmp_path: Path, uv: dict[str, str]) -> None:
    """v2 started a session and recorded its end, and only then the release's gate comes back"""
    world = World.made(tmp_path)
    started(world, HERE, uv)
    ended(world)
    assert world.gate(more=uv).returncode == 0
    assert freed(world)

    back = world.gate(by=REL, more=uv)
    assert (back.returncode, back.stderr) == (0, "")
    assert world.calls("unknown") == []
    assert [json.loads(line)["action"] for line in world.journal()][:2] == ["LAUNCH", "LAUNCH"]
