"""#2492 (D-167): a launch preflight that refuses for a cause of the host pauses the host, so one
gate wastes one walk on it and the others none. The first gate HOOKS_FAILED, CLAUDE_AUTH, or a
GITHUB_AUTH outage refuses writes a pause record beside spec 095's; every tick of every gate
reads it before any GitHub read and ends PAUSED, naming it and what lifts it. A refusal of the
gate's own (an App refused on its repo, a self-test failure naming its checkout) pauses only
that gate. Never GitHub or Claude Code: fakes answer every read"""

import subprocess
from pathlib import Path

import pytest

from shipmill import forge
from shipmill.forge.auth_preflight import host_reach

# -- GITHUB_AUTH


@pytest.mark.parametrize(
    ("code", "stderr", "outage"),
    [(1, "gh: Bad Gateway (HTTP 502)", True), (1, "gh: Not Found (HTTP 404)", False), (1, "", False)],
)
def test_the_host_logins_repo_read_is_an_outage_on_a_5xx_or_a_timeout_alone(
    tmp_path: Path, code: int, stderr: str, outage: bool
) -> None:
    def answered(cmd: list[str], cwd: Path) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess(cmd, code, "", stderr)

    def hangs(cmd: list[str], cwd: Path) -> subprocess.CompletedProcess[str]:
        raise subprocess.TimeoutExpired(cmd, 60)

    assert host_reach("romamo/demo", tmp_path, answered).outage is outage
    assert host_reach("romamo/demo", tmp_path, hangs).outage


def test_the_host_logins_repo_read_that_gh_call_runs_past_its_timeout_is_an_outage(tmp_path: Path) -> None:
    """Spec 155: forge.call's budget ends a run its timeout killed with TIMED_OUT rather than
    raising TimeoutExpired, and that is still an outage, not a login to fix"""
    folder = tmp_path / "bin"
    folder.mkdir()
    (folder / "gh").write_text("#!/bin/sh\nsleep 5\n", encoding="utf-8")
    (folder / "gh").chmod(0o700)
    env = {"PATH": f"{folder}:/usr/bin:/bin", "HOME": str(tmp_path), "XDG_STATE_HOME": str(tmp_path / "state")}

    def slow(cmd: list[str], cwd: Path) -> subprocess.CompletedProcess[str]:
        return forge.call(cmd, cwd, env, timeout=0.3, pause=lambda _: None, folder=lambda _: tmp_path / "ledger")

    assert host_reach("romamo/demo", tmp_path, slow).outage
