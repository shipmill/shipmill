"""The package's way to run gh: shipmill.scripts.gh_call (S-011-11, #2117), the logic the skills'
gh_call.py held until spec 148 moved it (S-148-4), so the package and every skill script share one
rule for a transient error. docs/retry-policy.md (D-174) is the policy its retries and waits
follow, and a new path that retries joins this one rather than adding its own; land.py's pushes and
metrics.py's waits predate it and keep theirs"""

import importlib.util
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from types import ModuleType

from shipmill.errors import ReleaseError
from shipmill.scripts import gh_call as _module

_NAME = "shipmill_gh_call"  # the name each skill script registers it under, so all share one copy
sys.modules.setdefault(_NAME, _module)  # a skill script run in this process finds it, loading no file

Runner = Callable[[list[str]], subprocess.CompletedProcess[str]]


_LOADING = threading.Lock()  # one load at a time, so no thread sees a module still running


def load(name: str, script: Path) -> ModuleType:
    """The script loaded once under `name`, whole: a thread that asks while another loads it
    waits for the load, and a load that fails registers nothing (#2129)"""
    with _LOADING:
        loaded = sys.modules.get(name)
        if loaded is not None:
            return loaded
        spec = importlib.util.spec_from_file_location(name, script)
        if spec is None or spec.loader is None:
            raise ReleaseError(f"can't load {script}")
        found = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(found)
        sys.modules[name] = found  # only once it ran to the end
        return found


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
) -> subprocess.CompletedProcess[str]:
    """The command's result, a gh read that failed on a transient error run once more
    (shipmill.scripts.gh_call's run)"""
    return _module.run(cmd, cwd, env, stdin, timeout, execute, pause)
