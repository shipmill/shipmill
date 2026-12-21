"""The package's way to run gh: shipmill.scripts.gh_call (S-011-11, #2117), the logic the skills'
gh_call.py held until spec 148 moved it (S-148-4), so the package and every skill script share one
rule for a transient error. docs/retry-policy.md (D-174) is the policy its retries and waits
follow, and a new path that retries joins this one rather than adding its own; land.py's pushes predate
it and keep theirs"""

import os
import shutil
import subprocess
import sys
import time
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from types import ModuleType
from typing import cast

from shipmill.call_ledger import CALLER_ENV, caller_of
from shipmill.scripts import gh_call as _module

_NAME = "shipmill_gh_call"  # the name each skill script registers it under, so all share one copy
sys.modules.setdefault(_NAME, _module)  # a skill script run in this process finds it, loading no file

Runner = Callable[[list[str]], subprocess.CompletedProcess[str]]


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
    """Spec 155: the one function shipmill's code runs gh with. A call given `execute` (a test's
    stand-in, a caller's own runner) runs by gh_call.py's own rules, as before. A gh call runs
    through spec 114's budget exactly once: as given, once, inside another budget call
    (BUDGET_ENV set); spawned once with SHIPMILL_GH_CALLER set when gh is spec 114's shim or the
    session's gh helper, whose own call runs the policy; else in process, on the bucket
    SHIPMILL_GH_BUCKET names (else `host`), by `github_budget.call_ran`. A GH_TOKEN shipmill's
    code put in the env with no bucket named (`app_gh.as_app`'s until #2818) isn't the host's, so
    that call runs by gh_call.py's rules outside the budget, as before spec 155. Anything but gh
    runs by gh_call.py's rules. `ledger` is the host's budget folder, None the real one: under the
    call's XDG_STATE_HOME, else this process's, else the home folder's"""
    script = module()
    words = list(cmd)
    if execute is not None or not words or not script.is_gh(words[0]):
        found = script.run(words, cwd, env, stdin, timeout, execute, pause)
        return cast(subprocess.CompletedProcess[str], found)
    from shipmill import github_budget as budget  # here: github_budget imports this module

    given = script.placed(env)  # spec 148: a read in process runs gh in the place's env (S-148-12)
    environ = os.environ if given is None else given
    placed = script.placed_cwd(cwd)  # and in the place's folder, as gh_call.py's spawn runs it (#3136)
    where = None if placed is None else Path(placed)
    who = caller or caller_of(environ, sys.argv)
    if environ.get(budget.BUDGET_ENV):
        ran = budget.spawn(words, environ, stdin=_fed(stdin), cwd=where, timeout=timeout)
        return _done(words, ran)
    gh = shutil.which(words[0], path=environ.get("PATH", os.defpath))
    if gh is not None and wrapped(Path(gh)):
        ran = budget.spawn(words, {**environ, CALLER_ENV: who}, stdin=_fed(stdin), cwd=where, timeout=timeout)
        return _done(words, ran)
    named = environ.get(BUCKET_ENV, "").strip()
    if not named and _put_token(environ, os.environ):  # outside the budget, as before spec 155 (#2818)
        found = script.run(words, cwd, env, stdin, timeout, lambda c: script.spawn(c, cwd, env, stdin, timeout), pause)
        return cast(subprocess.CompletedProcess[str], found)
    bucket = budget.Bucket(named) if named else budget.HOST
    folder = budget.ledger_dir({**os.environ, **environ}, Path.home()) if ledger is None else ledger
    clock = budget.Clock(sleep=pause)

    def attempt(argv: Sequence[str], given: Mapping[str, str]) -> budget.Ran:
        return budget.spawn(argv, given, stdin=_fed(stdin), cwd=where, timeout=timeout)

    ran = budget.call_ran(
        budget.Ledger(folder),
        bucket,
        budget.Priority.SESSION,
        words,
        environ,
        attempt,
        budget.gh_probe(words[0], environ),
        clock,
        graphql=budget.graphql_probe(words[0], environ, clock),
        caller=who,
    )
    return _done(words, ran)


BUCKET_ENV = "SHIPMILL_GH_BUCKET"  # names the bucket of the App token in GH_TOKEN (S-155-3)
_WRAPPER = "# Written by shipmill"  # the second line of spec 114's shim and the session's gh helper


def wrapped(gh: Path) -> bool:
    """S-155-1: whether gh is spec 114's shim or the session's gh helper: a file starting
    `#!/bin/sh` whose second line starts `# Written by shipmill`"""
    try:
        with gh.open("rb") as handle:
            head = handle.read(256)
    except OSError:
        return False
    lines = head.decode("utf-8", errors="replace").split("\n")
    return len(lines) > 1 and lines[0].startswith("#!/bin/sh") and lines[1].startswith(_WRAPPER)


def _put_token(environ: Mapping[str, str], own: Mapping[str, str]) -> bool:
    """Whether the call's GH_TOKEN is one shipmill's code put there rather than the process's own:
    an App token (`app_gh.as_app`, TickReads, a product read token) or a decider's. D-188 has the
    place that puts it name its bucket in SHIPMILL_GH_BUCKET; one that names none yet (#2818) is
    not the host's login, so its call is not charged to `host`"""
    token = environ.get("GH_TOKEN", "")
    return bool(token) and token != own.get("GH_TOKEN", "")


def _fed(stdin: str | None) -> bytes | None:
    return None if stdin is None else stdin.encode("utf-8")


def _done(words: list[str], ran: object) -> subprocess.CompletedProcess[str]:
    """A budget run as gh_call.py's Response: stdout the body, its status and headers"""
    from shipmill.github_budget import Ran  # here: github_budget imports this module

    assert isinstance(ran, Ran)
    found = module().Response(words, ran.code, ran.stdout or "", ran.stderr or "", ran.status, dict(ran.headers))
    return cast(subprocess.CompletedProcess[str], found)
