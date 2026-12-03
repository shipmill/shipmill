"""One way every shipmill script runs gh (S-011-11, #2117).

A gh read that fails on a transient GitHub error (a 5xx, a timeout, a cut connection) is run
once more after GH_PAUSE seconds, and a second failure ends its stderr with GH_RERUN; an
auth, not-found, rate-limit, or bad-query failure is returned as it came, and a mutation is
never run twice. Any other command runs once, as given.

Every skill script loads this file by path once, registered as `shipmill_gh_call`, and the
package loads it from its bundled skills (shipmill.gh_call), so the rule and its tests live
in one place. Python 3.10, standard library only, as every skill script.
"""

from __future__ import annotations

import os
import re
import subprocess
import time
from collections.abc import Callable, Mapping, Sequence

# a failure whose stderr names one of these is transient: a server error, a timeout, a reset
# or refused connection, or a cut-off response
GH_TRANSIENT = re.compile(
    r"\bHTTP 5\d\d\b|\btime(?:d )?out\b|deadline exceeded|connection (?:reset|refused)|unexpected EOF",
    re.IGNORECASE,
)
GH_CLIENT_ERROR = re.compile(r"\bHTTP 4\d\d\b")  # auth, not found, a rate limit, a bad query: never retried
GH_FIELDS = ("-f", "-F", "--field", "--raw-field", "--input")  # make gh api POST unless -X says otherwise
GH_PAUSE = 5.0  # seconds before the one rerun
GH_RERUN = "transient GitHub API error: rerun"  # ends a failure whose rerun failed too

Execute = Callable[[list[str]], "subprocess.CompletedProcess[str]"]


def is_gh(program: str) -> bool:
    """gh, by name or by the path a caller found it at"""
    return os.path.basename(program) == "gh"


def gh_read(cmd: Sequence[str]) -> bool:
    """A gh command that only reads GitHub: a list or view, a GET through gh api (its
    default unless a field is passed), or a GraphQL query, never a mutation (spec 046). Only a
    read is ever run twice"""
    if len(cmd) < 3 or not is_gh(cmd[0]):
        return False
    if list(cmd[1:3]) == ["api", "graphql"]:
        queries = [word.partition("=")[2] for word in cmd if word.startswith("query=")]
        return bool(queries) and not any(q.lstrip().startswith("mutation") for q in queries)
    if cmd[1] != "api":
        return cmd[2] in {"list", "view"}
    words = list(cmd)
    method = None  # the last -X wins, as gh reads it: "-X POST", "-XPOST", "--method=POST"
    fields = False  # "-f x", "-fx", "--field=x", "--input=x"
    for at, word in enumerate(words):
        if word in ("-X", "--method"):
            method = words[at + 1] if at + 1 < len(words) else ""
        elif word.startswith("--method="):
            method = word.partition("=")[2]
        elif word.startswith("-X"):
            method = word[2:]
        elif word.split("=")[0] in GH_FIELDS or word[:2] in ("-f", "-F"):
            fields = True
    return method.upper() == "GET" if method is not None else not fields


def transient(cmd: Sequence[str], proc: subprocess.CompletedProcess[str]) -> bool:
    """A gh read that failed on a server or network error, never on auth, a missing
    resource, a rate limit, or a bad query (S-011-11), and never one already run once more:
    status.py's read wraps the gate's runner, which runs through here too"""
    if proc.returncode == 0 or not gh_read(cmd) or GH_CLIENT_ERROR.search(proc.stderr):
        return False
    if proc.stderr.endswith(GH_RERUN):  # already run once more, by a runner this one wraps
        return False
    return GH_TRANSIENT.search(proc.stderr) is not None


def spawn(
    cmd: Sequence[str],
    cwd: object = None,
    env: Mapping[str, str] | None = None,
    stdin: str | None = None,
    timeout: float | None = None,
) -> subprocess.CompletedProcess[str]:
    """The command run once, its output read as UTF-8, as gh writes it whatever the locale"""
    return subprocess.run(
        list(cmd),
        cwd=cwd,  # type: ignore[arg-type]
        env=None if env is None else dict(env),
        input=stdin,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
        timeout=timeout,
    )


def run(
    cmd: Sequence[str],
    cwd: object = None,
    env: Mapping[str, str] | None = None,
    stdin: str | None = None,
    timeout: float | None = None,
    execute: Execute | None = None,
    pause: Callable[[float], None] = time.sleep,
) -> subprocess.CompletedProcess[str]:
    """The command's result; a gh read that failed on a transient error run once more after
    GH_PAUSE seconds, and a second transient failure's stderr on one line ending GH_RERUN.
    `execute` stands in for spawn (a test, a caller's own runner)"""
    words = list(cmd)
    once: Execute = execute or (lambda c: spawn(c, cwd, env, stdin, timeout))
    proc = once(words)
    if not transient(words, proc):
        return proc
    pause(GH_PAUSE)
    proc = once(words)
    if transient(words, proc):
        proc.stderr = f"{' '.join(proc.stderr.split())}; {GH_RERUN}"
    return proc
