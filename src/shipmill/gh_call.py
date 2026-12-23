"""The package's way to run gh: shipmill.scripts.gh_call (S-011-11, #2117), the logic the skills'
gh_call.py held until spec 148 moved it (S-148-4), so the package and every skill script share one
rule for a transient error. docs/retry-policy.md (D-174) is the policy its retries and waits
follow, and a new path that retries joins this one rather than adding its own; land.py's pushes predate
it and keep theirs.

Spec 166 (F-2, F-6, build 9) lifted the call path into forge: `run` is a shim over `forge.call`,
passing it the host's budget folder (F-5), and the rules are `forge.gh_call`'s, which
shipmill.scripts.gh_call is. This module keeps the registration under the skill scripts' name."""

import subprocess
import sys
import time
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from types import ModuleType

from shipmill import forge
from shipmill.forge import gh_call as _module
from shipmill.forge.call_path import BUCKET_ENV as BUCKET_ENV
from shipmill.forge.call_path import Runner as Runner
from shipmill.forge.call_path import wrapped as wrapped

_NAME = "shipmill_gh_call"  # the name each skill script registers it under, so all share one copy
sys.modules.setdefault(_NAME, _module)  # a skill script run in this process finds it, loading no file


def module() -> ModuleType:
    """shipmill.scripts.gh_call, registered under the name each skill script loads gh_call.py by,
    so a script run in this process shares the package's module itself"""
    sys.modules[_NAME] = _module
    return _module


def pause_seconds() -> float:
    """The pause before a transient read's one rerun"""
    return float(_module.GH_PAUSE)


def run(
    cmd: Sequence[str],
    cwd: Path | None = None,
    env: Mapping[str, str] | None = None,
    stdin: str | None = None,
    timeout: float | None = None,
    execute: Runner | None = None,
    pause: Callable[[float], None] = time.sleep,
    *,
    caller: str | None = None,
    ledger: Path | None = None,
) -> subprocess.CompletedProcess[str]:
    """Spec 155: the one function shipmill's code runs gh with, `forge.call` (S-166-25), its
    ledger line naming caller when given, else the running script or command. `ledger`
    is the host's budget folder, None the real one: under the call's XDG_STATE_HOME, else this
    process's, else the home folder's (`github_budget.ledger_dir`)"""
    module()

    def folder(environ: Mapping[str, str]) -> Path:
        from shipmill.github_budget import ledger_dir  # here: its claude_pause reaches modules importing this one

        return ledger_dir(environ, Path.home()) if ledger is None else ledger

    return forge.call(cmd, cwd, env, stdin, timeout, execute, pause, caller=caller, folder=folder)
