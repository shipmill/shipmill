"""One way every shipmill script runs gh (S-011-11, #2117; S-011-21 to S-011-23, #2119).

A gh read that fails on a transient GitHub error (a 5xx, a timeout, a cut connection) is run
once more after GH_PAUSE seconds, and a second failure ends its stderr with GH_RERUN; an
auth, not-found, or bad-query failure is returned as it came, and a mutation is never run
twice. Any other command runs once, as given.

A single-page `gh api` read runs with `--include`: the status line and headers come off its
stdout onto the result (`status`, `headers`), so the caller reads the body as before. One
GitHub refused for a rate limit (403 or 429) waits as `Retry-After` says, or until
`X-RateLimit-Reset` once `X-RateLimit-Remaining` is 0, when that is GH_LIMIT_WAIT seconds or
less, and runs once more; a longer wait, or a second refusal, ends its stderr naming it
(`rate limited: resets in <n> s`).

The package reaches it through `forge.call`, so the rule and its tests live in one place; its
patterns are `forge.gh_output`'s (F-9).
docs/retry-policy.md (D-174) is the policy its retries and waits follow.
"""

import contextlib
import datetime as dt
import math
import os
import subprocess
import threading
import time
from collections.abc import Callable, Iterator, Mapping, Sequence
from email.utils import parsedate_to_datetime
from pathlib import Path

from shipmill.domain.errors import ShipmillError
from shipmill.forge.gh_output import GH_BUDGET_WAITED as GH_BUDGET_WAITED
from shipmill.forge.gh_output import GH_CLIENT_ERROR as GH_CLIENT_ERROR
from shipmill.forge.gh_output import GH_LIMIT_NAMED as GH_LIMIT_NAMED
from shipmill.forge.gh_output import GH_STATUS_LINE as GH_STATUS_LINE
from shipmill.forge.gh_output import GH_TRANSIENT as GH_TRANSIENT
from shipmill.host import git

GH_FIELDS = ("-f", "-F", "--field", "--raw-field", "--input")  # make gh api POST unless -X says otherwise
GH_PAUSE = 5.0  # seconds before the one rerun
GH_RERUN = "transient GitHub API error: rerun"  # ends a failure whose rerun failed too

# --include (S-011-21): never beside a flag that already shapes what gh prints (headers of its
# own, nothing, a debug log) or with --paginate, which prints a header block per page
GH_NO_INCLUDE = ("--paginate", "--include", "-i", "--silent", "--verbose")
GH_LIMIT_STATUS = (403, 429)  # GitHub's answers for a rate limit (S-011-22)
GH_LIMIT_WAIT = 60  # the longest wait, in seconds, a rate-limited read waits before its one rerun
GH_LIMITED = "rate limited: resets in {} s"  # ends a rate-limited failure that is not run again
WAIT_UNTIL_ENV = "SHIPMILL_GH_WAIT_UNTIL"  # when the waits of the `shipmill gh` call this gh runs in end (#3842)

Execute = Callable[[list[str]], subprocess.CompletedProcess[str]]


class _Place:
    """The environment a read run in this process gives the children it starts (spec 148,
    S-148-12): the gate's tick reads as the App with its read token in GH_TOKEN, which a child
    process got from its environment, never from os.environ. env None is this process's own"""

    # one read's place at a time; the same thread may enter again. The place is the process's,
    # not a thread's: a read's pool threads take it, and so would any other thread spawning while
    # it is set, so only the gate's tick, which reads on one thread at a time, sets one
    lock = threading.RLock()
    env: Mapping[str, str] | None = None
    execute: Execute | None = None  # what runs a command in place of spawn (executing, #3141)
    pause: Callable[[float], None] = time.sleep  # what waits before a rerun (executing, #3136)
    cwd: str | os.PathLike[str] | None = None  # where a command given no cwd of its own runs (working, #3136)


@contextlib.contextmanager
def environment(env: Mapping[str, str] | None) -> Iterator[None]:
    """While the block runs, every command spawn starts without an env of its own, on any thread,
    runs with env; None keeps this process's own. One block at a time across threads, and
    os.environ is never touched"""
    with _Place.lock:
        before, _Place.env = _Place.env, env
        try:
            yield
        finally:
            _Place.env = before


@contextlib.contextmanager
def executing(execute: Execute | None, pause: Callable[[float], None] = time.sleep) -> Iterator[None]:
    """While the block runs, every run given no execute of its own, on any thread, runs its
    command through execute rather than spawning it, as a caller's own runner (a test's stand-in
    gh, #3141); None spawns, as outside the block. Every run given no pause of its own waits
    before a rerun with pause, the real sleep unless given (a test's no-op wait, #3136). One block
    at a time across threads, as environment's, and nothing outside this module is touched"""
    with _Place.lock:
        before, _Place.execute = _Place.execute, execute
        paused, _Place.pause = _Place.pause, pause
        try:
            yield
        finally:
            _Place.execute = before
            _Place.pause = paused


@contextlib.contextmanager
def working(cwd: str | os.PathLike[str] | None) -> Iterator[None]:
    """While the block runs, every command spawn starts without a cwd of its own, on any thread,
    runs in cwd, as a child started in that folder would have run it; None keeps this process's
    working folder. One block at a time across threads, as environment's, and the process's
    working folder is never changed (#3136)"""
    with _Place.lock:
        before, _Place.cwd = _Place.cwd, cwd
        try:
            yield
        finally:
            _Place.cwd = before


def placed_cwd(cwd: str | os.PathLike[str] | None) -> str | os.PathLike[str] | None:
    """The folder a command starts in: its own when given, else the place's (working)"""
    return cwd if cwd is not None else _Place.cwd


def placed(env: Mapping[str, str] | None) -> Mapping[str, str] | None:
    """The environment a command starts with: its own when given, else the place's"""
    return env if env is not None else _Place.env


def environ() -> dict[str, str]:
    """A copy of the environment a command started now gets: the place's, else os.environ, for a
    caller that adds to it (LC_ALL=C, GITHUB_REPOSITORY) rather than replacing it"""
    return dict(os.environ if _Place.env is None else _Place.env)


class Response(subprocess.CompletedProcess[str]):
    """A gh api read run with --include: stdout is the body alone, as without it; the status
    and the headers (by lower-case name) are what GitHub answered, None and empty when gh
    printed no status line (it failed before an answer)"""

    def __init__(
        self, args: list[str], returncode: int, stdout: str, stderr: str, status: int | None, headers: dict[str, str]
    ) -> None:
        super().__init__(args, returncode, stdout, stderr)
        self.status = status
        self.headers = headers


def is_gh(program: str) -> bool:
    """gh, by name or by the path a caller found it at"""
    return os.path.basename(program) == "gh"


def api_method(words: Sequence[str]) -> tuple[str | None, bool]:
    """A gh api command's last -X (None when none is given) and whether it passes a field"""
    method: str | None = None  # the last -X wins, as gh reads it: "-X POST", "-XPOST", "--method=POST"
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
    return method, fields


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
    method, fields = api_method(list(cmd))
    return method.upper() == "GET" if method is not None else not fields


def includes(cmd: Sequence[str]) -> bool:
    """S-011-21: a single-page `gh api` read, which runs with --include: a GET, by default or
    by an explicit -X GET when it passes a field, never with --paginate or a flag that already
    shapes what gh prints, and never a GraphQL query (a POST with its query as a field)"""
    if len(cmd) < 3 or not is_gh(cmd[0]) or cmd[1] != "api":
        return False
    if any(word == flag or word.startswith(f"{flag}=") for word in cmd for flag in GH_NO_INCLUDE):
        return False
    method, fields = api_method(list(cmd))
    return method.upper() == "GET" if method is not None else not fields


def included(cmd: Sequence[str]) -> list[str]:
    """The command as spawn runs it: --include after `api` on a single-page read"""
    words = list(cmd)
    return [words[0], "api", "--include", *words[2:]] if includes(words) else words


def split_response(stdout: str) -> tuple[int | None, dict[str, str], str]:
    """gh api --include's stdout as its status, its headers by lower-case name, and the body.
    The block ends at its first empty line, so a body that looks like a header stays the body;
    no status line (gh failed before an answer, or a stand-in printed none) leaves stdout as
    the body. A header line without a colon fails: that is not gh's --include block"""
    found = GH_STATUS_LINE.match(stdout)
    if found is None:
        return None, {}, stdout
    headers: dict[str, str] = {}
    at = found.end()
    while at < len(stdout):
        end = stdout.find("\n", at)
        line = stdout[at:] if end < 0 else stdout[at:end]
        at = len(stdout) if end < 0 else end + 1
        line = line.rstrip("\r")
        if not line:
            break
        name, colon, value = line.partition(":")
        if not colon or not name.strip():
            raise ValueError(f"gh api --include printed a header line without a name: {line!r}")
        headers[name.strip().lower()] = value.strip()
    return int(found.group(1)), headers, stdout[at:]


def transient(cmd: Sequence[str], proc: subprocess.CompletedProcess[str]) -> bool:
    """A gh read that failed on a server or network error, never on auth, a missing
    resource, a rate limit, or a bad query (S-011-11), and never one already run once more:
    status.py's read wraps the gate's runner, which runs through here too"""
    if proc.returncode == 0 or not gh_read(cmd) or GH_CLIENT_ERROR.search(proc.stderr):
        return False
    if proc.stderr.endswith(GH_RERUN):  # already run once more, by a runner this one wraps
        return False
    return GH_TRANSIENT.search(proc.stderr) is not None


def seconds_until(value: str, now: float, header: str) -> int:
    """Whole seconds from now to a header's time, never below 0: Retry-After's delay in
    seconds or its HTTP date, X-RateLimit-Reset's epoch seconds. A value that is neither fails"""
    text = value.strip()
    if text.isdigit():
        moment = float(text) if header == "x-ratelimit-reset" else now + int(text)
    elif header == "retry-after":
        try:
            moment = parsedate_to_datetime(text).timestamp()
        except (TypeError, ValueError) as exc:
            raise ValueError(f"GitHub's Retry-After is neither seconds nor a date: {value!r}") from exc
    else:
        raise ValueError(f"GitHub's {header} is not a whole number: {value!r}")
    return max(0, math.ceil(moment - now))


def limit_wait(cmd: Sequence[str], proc: subprocess.CompletedProcess[str], now: float) -> int | None:
    """S-011-22: the seconds GitHub's headers say a read it refused for a rate limit waits,
    None when it is not one: a success, a command that runs without --include (a mutation, a
    GraphQL query, a --paginate read: their callers' own back-off is the only wait, S-011-23),
    an answer without the headers (a 403 for a permission), one the gh budget shim already
    waited on, or one a runner this one wraps already named"""
    headers: dict[str, str] | None = getattr(proc, "headers", None)
    if proc.returncode == 0 or not headers or getattr(proc, "status", None) not in GH_LIMIT_STATUS:
        return None
    if not includes(cmd) or GH_LIMIT_NAMED.search(proc.stderr) or GH_BUDGET_WAITED.search(proc.stderr):
        return None
    if "retry-after" in headers:
        return seconds_until(headers["retry-after"], now, "retry-after")
    if headers.get("x-ratelimit-remaining", "").strip() == "0" and "x-ratelimit-reset" in headers:
        return seconds_until(headers["x-ratelimit-reset"], now, "x-ratelimit-reset")
    return None


def wait_until(environ: Mapping[str, str]) -> dt.datetime | None:
    """When the waits of the `shipmill gh` call these run in end (WAIT_UNTIL_ENV), None outside one"""
    given = environ.get(WAIT_UNTIL_ENV, "")
    if not given:
        return None
    try:
        found = dt.datetime.fromisoformat(given)
    except ValueError:
        found = None
    if found is None or found.tzinfo is None:
        raise ShipmillError(f"{WAIT_UNTIL_ENV} must be an ISO 8601 time with its offset, got {given!r}")
    return found


def named(proc: subprocess.CompletedProcess[str], wait: int) -> subprocess.CompletedProcess[str]:
    """A rate-limited failure that is not run again, its stderr on one line naming the wait"""
    proc.stderr = f"{' '.join(proc.stderr.split())}; {GH_LIMITED.format(wait)}"
    return proc


def spawn(
    cmd: Sequence[str],
    cwd: str | os.PathLike[str] | None = None,
    env: Mapping[str, str] | None = None,
    stdin: str | None = None,
    timeout: float | None = None,
) -> subprocess.CompletedProcess[str]:
    """The command run once, its output read as UTF-8, as gh writes it whatever the locale. A
    single-page gh api read runs with --include and comes back a Response, its stdout the body
    alone (S-011-21). git's network commands end after their limit, or timeout when given, as a
    failure and never TimeoutExpired (#3799)"""
    words = list(cmd)
    given = placed(env)
    if words[:1] == ["git"] and git.is_network(words[1:]):
        limits = git.LIMITS if timeout is None else {words[1]: timeout}
        return git.run_git_text((), words[1:], env=given, cwd=placed_cwd(cwd), limits=limits)
    proc = subprocess.run(
        included(words),
        cwd=placed_cwd(cwd),
        env=None if given is None else dict(given),
        input=stdin,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
        timeout=timeout,
    )
    if not includes(words):
        return proc
    status, headers, body = split_response(proc.stdout)
    return Response(words, proc.returncode, body, proc.stderr, status, headers)


def environ_with(extra: Mapping[str, str]) -> dict[str, str]:
    """This process's environment (the place's in a spec 148 read, S-148-12) with extra set: for a
    caller that reads no environment of its own (metrics.py, S-066-6) and still names its call's
    priority (spec 155)"""
    return {**environ(), **extra}


def run(
    cmd: Sequence[str],
    cwd: str | os.PathLike[str] | None = None,
    env: Mapping[str, str] | None = None,
    stdin: str | None = None,
    timeout: float | None = None,
    execute: Execute | None = None,
    pause: Callable[[float], None] | None = None,
    clock: Callable[[], float] = time.time,
    *,
    caller: str | None = None,
) -> subprocess.CompletedProcess[str]:
    """The command's result; a gh read that failed on a transient error run once more after
    GH_PAUSE seconds, and a second transient failure's stderr on one line ending GH_RERUN. A
    read refused for a rate limit waits as its headers say, up to GH_LIMIT_WAIT seconds, and
    runs once more; a longer wait, or a second refusal, ends its stderr naming the wait.
    `execute` stands in for spawn (a test, a caller's own runner), else the one `executing`
    placed; `pause` waits, else the one `executing` placed, the real sleep outside it; `clock`
    is the epoch time. No wait goes past env's WAIT_UNTIL_ENV (#3842): a rate limit's is named
    as a longer one is, and a transient failure ends with GH_RERUN, not run again. Spec 155: a
    gh call with neither execute goes to `forge.call` with the host's budget folder (F-5), which
    runs it through spec 114's budget once, its ledger line naming caller when given; these rules
    are for a caller's own runner"""
    words = list(cmd)
    pause = _Place.pause if pause is None else pause
    if execute is None and _Place.execute is None and words and is_gh(words[0]):
        from shipmill.forge.call_ledger import host_records  # here: both import this module
        from shipmill.forge.call_path import call

        where = None if cwd is None else Path(cwd)
        return call(
            words, where, env, stdin, timeout, None, pause, caller=caller, folder=lambda e: host_records(e, Path.home())
        )
    once: Execute = execute or _Place.execute or (lambda c: spawn(c, cwd, env, stdin, timeout))
    until = wait_until(env or {})
    proc = once(words)
    left = math.inf if until is None else until.timestamp() - clock()
    wait = limit_wait(words, proc, clock())
    if wait is not None:
        if wait > min(GH_LIMIT_WAIT, left):
            return named(proc, wait)
        pause(wait)
        proc = once(words)
        again = limit_wait(words, proc, clock())
        return proc if again is None else named(proc, again)
    if not transient(words, proc):
        return proc
    if left >= GH_PAUSE:
        pause(GH_PAUSE)
        proc = once(words)
    if transient(words, proc):
        proc.stderr = f"{' '.join(proc.stderr.split())}; {GH_RERUN}"
    return proc


def script_caller(script: str, env: Mapping[str, str] | None = None) -> str:
    """S-155-2, S-155-10: who a skill script's gh call names as its caller: SHIPMILL_GH_CALLER
    when the call's environment (the place's, else this process's) sets it, else the script's
    file name, however the script was started (`python <script>.py` or `shipmill script`)"""
    from shipmill.forge.call_ledger import CALLER_ENV  # here: call_ledger imports this module through gh_kind

    given = placed(env)
    named = (os.environ if given is None else given).get(CALLER_ENV, "").strip()
    return named or script
