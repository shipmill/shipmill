"""#2023: watch_state.py --now replaces the wall clock, so two runs compared row for row read
one time. The fake gh's incident #30 and hold #40 opened at 2026-11-20T09:00:00Z, so their
ages turn from 11 d to 12 d at 2026-12-02T09:00:00Z"""

import json
import subprocess
import sys
from pathlib import Path

import pytest

from tests import watch_out
from tests.test_watch_item import BOT, SCRIPT, Host

BEFORE = "2026-12-02T08:59:59Z"
AFTER = "2026-12-02T09:00:01Z"


def watch(host: Host, *flags: str) -> subprocess.CompletedProcess[str]:
    """One run in the checkout, its gh calls logged to host.log"""
    host.log.write_text("", encoding="utf-8")
    cmd = [sys.executable, str(SCRIPT), "o/r", "--repo-dir", str(host.work), "--json", "--no-host"]
    return watch_out.watched(
        subprocess.run([*cmd, *flags, "--bot-login", BOT], capture_output=True, text=True, env=host.env, cwd=host.work)
    )


def aging(lines: list[str]) -> list[str]:
    """The fixture's incident #30 and hold #40 rows, whose ages --now sets"""
    return [line for line in lines if json.loads(line)["state"] in ("INCIDENT_OPEN", "HOLD")]


def test_2023_now_is_the_clock_every_run_reads(tmp_path: Path) -> None:
    host = Host(tmp_path)
    full = watch(host, "--now", BEFORE)
    assert full.returncode in (0, 1), full.stderr
    read = aging(full.stdout.splitlines())
    (incident,) = [line for line in read if json.loads(line)["state"] == "INCIDENT_OPEN"]
    (hold,) = [line for line in read if json.loads(line)["state"] == "HOLD"]
    assert "open 11 d" in json.loads(incident)["detail"]
    assert "opened by @maria 11 d ago" in json.loads(hold)["detail"]
    later = watch(host, "--now", AFTER)
    assert later.returncode in (0, 1), later.stderr
    aged = [line.replace("open 11 d", "open 12 d").replace(" 11 d ago", " 12 d ago") for line in read]
    assert aged != read
    assert aging(later.stdout.splitlines()) == aged
    same = watch(host, "--now", BEFORE)
    assert same.returncode in (0, 1), same.stderr
    assert aging(same.stdout.splitlines()) == read


@pytest.mark.parametrize(
    "value",
    ["2026-12-02T08:59:59", "2026-12-02", "2026-12-02T08:59:59+01:00", "yesterday", "", "2026-13-02T08:59:59Z"],
)
def test_2023_a_malformed_or_naive_now_is_refused_before_any_read(tmp_path: Path, value: str) -> None:
    host = Host(tmp_path)
    proc = watch(host, "--now", value)
    assert proc.returncode == 2, proc.stderr
    assert "--now" in proc.stderr
    assert host.log.read_text(encoding="utf-8") == ""
