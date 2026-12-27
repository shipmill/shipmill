"""One command of the gate's in its checkout: gh through the one gh path, on the budget and in the ledger
(S-166-28), any other by `host`"""

import subprocess
from collections.abc import Mapping
from pathlib import Path

from shipmill.domain.errors import ShipmillError
from shipmill.forge import gh_call
from shipmill.forge.budget import TIMED_OUT
from shipmill.host.claude_session import run_command as host_run


def run_command(cmd: list[str], cwd: Path, env: Mapping[str, str] | None = None, timeout: float | None = None) -> str:
    """Its stdout, run in the gate's own environment or in env when given; ShipmillError naming its first words
    when it fails, or runs past timeout seconds (None waits for it)"""
    if not cmd or not gh_call.is_gh(cmd[0]):
        return host_run(cmd, cwd, env, timeout)
    try:
        done = gh_call.run(cmd, cwd, env, timeout=timeout)
    except subprocess.TimeoutExpired:  # run outside the budget, as a decider's token is
        done = subprocess.CompletedProcess(cmd, TIMED_OUT, "", "gh timed out")
    if timeout is not None and done.returncode == TIMED_OUT and done.stderr.startswith("gh timed out"):
        raise ShipmillError(f"{' '.join(cmd[:3])} didn't answer in {timeout:g} s")
    if done.returncode != 0:
        raise ShipmillError(f"{' '.join(cmd[:3])} failed: {(done.stderr or done.stdout).strip()[:500]}")
    return done.stdout
