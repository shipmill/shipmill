"""Spec 166, F-2: `forge.call`, the one function shipmill's code runs gh with (spec 155, D-188),
lifted from `gh_call.run`, which is now its shim. It owns the one loop of attempts: a gh call
reaches `forge.budget`'s `call_ran`, whose `_attempts` runs it by its kind, once per call, and
the host's budget folder comes in from the caller (F-5), so forge reads no state folder of its
own. docs/retry-policy.md (D-174) is the policy its retries and waits follow"""

import os
import shutil
import subprocess
import sys
import time
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path

from shipmill.forge import budget, gh_call, marked
from shipmill.forge.call_ledger import CALLER_ENV, caller_of

Runner = Callable[[list[str]], subprocess.CompletedProcess[str]]


def call(
    cmd: Sequence[str],
    cwd: Path | None = None,
    env: Mapping[str, str] | None = None,
    stdin: str | None = None,
    timeout: float | None = None,
    execute: Runner | None = None,
    pause: Callable[[float], None] = time.sleep,
    *,
    caller: str | None = None,
    folder: budget.StateFolder,
) -> subprocess.CompletedProcess[str]:
    """Spec 155: the one function shipmill's code runs gh with. A call given `execute` (a test's
    stand-in, a caller's own runner) runs by gh_call.py's own rules, as before. A gh call runs
    through spec 114's budget exactly once: as given, once, inside another budget call
    (BUDGET_ENV set); spawned once with SHIPMILL_GH_CALLER set when gh is spec 114's shim or the
    session's gh helper, whose own call runs the policy; else in process, on the bucket
    SHIPMILL_GH_BUCKET names (else `host`), by `budget.call_ran`, a marked write with the call
    pair in its body (`forge.marked`, S-155-8). A GH_TOKEN shipmill's code put in the env with no
    bucket named (a decider's own token, which spends none of shipmill's buckets) isn't the
    host's, so that call runs by gh_call.py's rules outside the budget, as before spec 155.
    Anything but gh runs by gh_call.py's rules. `folder` gives the host's budget folder for the
    call's environment, the caller's environment over this process's (F-5)"""
    script = gh_call
    words = list(cmd)
    if execute is not None or not words or not script.is_gh(words[0]):
        return script.run(words, cwd, env, stdin, timeout, execute, pause)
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
    if not named and _put_token(environ, os.environ):  # outside the budget, as before spec 155
        return script.run(words, cwd, env, stdin, timeout, lambda c: script.spawn(c, cwd, env, stdin, timeout), pause)
    bucket = budget.Bucket(named) if named else budget.HOST
    records = folder({**os.environ, **environ})
    clock = budget.Clock(sleep=pause)
    # S-155-8: a marked write carries its call pair in its body, and its stdin is held to feed again
    mark = marked.mark(words, stdin, marked.reader(where))
    argv, fed = (words, stdin) if mark is None else (list(mark.argv), mark.stdin)

    def attempt(given_argv: Sequence[str], given: Mapping[str, str]) -> budget.Ran:
        return budget.spawn(given_argv, given, stdin=_fed(fed), cwd=where, timeout=timeout)

    ran = budget.call_ran(
        budget.BudgetRecord(records),
        bucket,
        budget.Priority.SESSION,
        argv,
        environ,
        attempt,
        budget.gh_probe(words[0], environ),
        clock,
        graphql=budget.graphql_probe(words[0], environ, clock),
        caller=who,
        mark=mark,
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
    an App token (`forge.writer.as_app`, TickReads, a product read token) or a decider's. D-188 has the
    place that puts an App token name its bucket in SHIPMILL_GH_BUCKET (S-155-3); one that names
    none, a decider's, is not the host's login, so its call is not charged to `host`"""
    token = environ.get("GH_TOKEN", "")
    return bool(token) and token != own.get("GH_TOKEN", "")


def _fed(stdin: str | None) -> bytes | None:
    """stdin's bytes: a text a caller decoded with surrogateescape (`gh_run.feed_gh`'s) goes back
    to the very bytes it read"""
    return None if stdin is None else stdin.encode("utf-8", errors="surrogateescape")


def _done(words: list[str], ran: budget.Ran) -> subprocess.CompletedProcess[str]:
    """A budget run as gh_call.py's Response: stdout the body, its status and headers"""
    return gh_call.Response(words, ran.code, ran.stdout or "", ran.stderr or "", ran.status, dict(ran.headers))
