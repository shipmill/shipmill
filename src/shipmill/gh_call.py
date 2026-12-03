"""The package's way to run gh: the skills' gh_call.py (S-011-11, S-011-21, #2117), loaded
from the bundled skills so the package and every skill script share one rule for a transient
error. This module only types it"""

import functools
import importlib.util
import subprocess
import sys
import time
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from types import ModuleType
from typing import cast

from shipmill.bundle import skills_dir
from shipmill.errors import ReleaseError

_SCRIPT = ("github-ship-watch", "scripts", "gh_call.py")
_NAME = "shipmill_gh_call"  # the name each skill script registers it under, so all share one copy

Runner = Callable[[list[str]], subprocess.CompletedProcess[str]]


@functools.cache
def module() -> ModuleType:
    """gh_call.py, loaded once"""
    loaded = sys.modules.get(_NAME)
    if loaded is not None:
        return loaded
    script = skills_dir().joinpath(*_SCRIPT)
    spec = importlib.util.spec_from_file_location(_NAME, script)
    if spec is None or spec.loader is None:
        raise ReleaseError(f"can't load {script}")
    found = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = found
    spec.loader.exec_module(found)
    return found


def pause_seconds() -> float:
    """The pause before a transient read's one rerun"""
    return float(module().GH_PAUSE)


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
    (gh_call.py's run)"""
    found = module().run(cmd, cwd, env, stdin, timeout, execute, pause)
    return cast(subprocess.CompletedProcess[str], found)
