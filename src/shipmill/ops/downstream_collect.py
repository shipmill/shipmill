"""`downstream collect` (spec 032): each run `downstream start` dispatched, found by its shipmill-id and read back
into its check"""

import datetime as dt
from collections.abc import Callable
from dataclasses import dataclass, replace
from typing import Protocol

from shipmill.domain.errors import ShipmillError
from shipmill.domain.grammar import SHA
from shipmill.domain.release.downstream import (
    RUN_NAME_RULE,
    WORKFLOW,
    CheckRun,
    Conclusion,
    DispatchRefused,
    Run,
    RunConclusion,
    check_name,
    one_line,
    parse_external_id,
    shipmill_id,
)
from shipmill.ops.downstream_checks import Library, ended, named
from shipmill.ops.result import Result
from shipmill.policy.downstream import Downstream, DownstreamConfig

NAME = "downstream collect"
NO_RUN_WITHIN = dt.timedelta(minutes=2)  # a dispatched run shows within this, or its run-name lacks the id
POLL_SECONDS = 30
UNREAD_FIX = (
    f"read the error in the log of this repository's {WORKFLOW} run that collected the result, "
    "then start the downstream tests again"
)


UNREACHABLE = "GitHub's API is unreachable"  # forge.app_api's error for a call that got no answer


def answered_status(text: str) -> int | None:
    """The HTTP status an error names as `answered <status>`, None when it names none"""
    _, found, rest = text.partition(" answered ")
    code = rest[:3]
    if found and len(code) == 3 and code.isdigit() and not rest[3:4].isdigit():
        return int(code)
    return None


def transient(exc: ShipmillError) -> bool:
    """A failed read docs/retry-policy.md calls transient: no answer from GitHub, or a 5xx. A client
    4xx or a malformed answer is not, and reading again wouldn't change it"""
    text = str(exc)
    status = answered_status(text)
    return text.startswith(UNREACHABLE) or (status is not None and status >= 500)


class _Unread(Exception):
    """A transient failure of a read of the downstream's runs or jobs: collect looks again on the next poll"""

    def __init__(self, error: ShipmillError) -> None:
        super().__init__(str(error))
        self.error = error


def _read[T](read: Callable[[], T]) -> T:
    """One read of the downstream's runs; a transient failure becomes _Unread, any other error stays as it is"""
    try:
        return read()
    except ShipmillError as exc:
        if transient(exc):
            raise _Unread(exc) from exc
        raise


@dataclass(frozen=True, slots=True, kw_only=True)
class DownstreamCollected(Result):
    """How each downstream's check ended, a line each"""

    said: str


class Runs(Protocol):
    """The downstream repositories' workflow runs, as the App reads them"""

    def find(self, downstream: Downstream, sid: str, since: dt.datetime) -> Run | DispatchRefused | None:
        """The newest workflow_dispatch run of the downstream's workflow created at or after
        since whose run-name carries sid; None while there is none; a DispatchRefused when GitHub
        refuses the read for the App's installation or the workflow"""
        ...

    def failed_jobs(self, downstream: Downstream, run: Run) -> tuple[str, ...]:
        """The names of the run's failed jobs, made safe to show"""
        ...


@dataclass(frozen=True, slots=True)
class _Watch:
    """A check collect waits on: as it last wrote it, and what start recorded in it"""

    downstream: Downstream
    check_id: int
    check: CheckRun
    sid: str
    dispatched: dt.datetime


def _result(library: str, sha: str, d: Downstream, run: Run, jobs: tuple[str, ...], how: str) -> str:
    """S-032-10: the SHA tested, the run's link, and its failed jobs' names; no line of its logs"""
    lines = [f"Tested {library} at {sha} with {d.workflow} in {d.repo}{how}.", "", f"Downstream run: {run.url}", ""]
    if jobs:
        lines += ["Failed jobs:", *(f"- `{name}`" for name in jobs)]
    else:
        lines.append("Failed jobs: none")
    lines += ["", f"The run's logs stay in {d.repo}; this check copies none of them."]
    return "\n".join(lines)


def _conclude(library: Library, w: _Watch, check: CheckRun) -> str:
    """Write the check's result, once: collect stops watching it"""
    library.update_check(w.check_id, replace(check, external_id=w.check.external_id))
    return f"{check.name}: {check.title}"


def _look(library: Library, runs: Runs, repo: str, sha: str, w: _Watch, now: dt.datetime) -> _Watch | str:
    """One look at a check's downstream run: the watch while it waits, else the line saying
    how its check was concluded"""
    d = w.downstream
    found = _read(lambda: runs.find(d, w.sid, w.dispatched))
    if isinstance(found, DispatchRefused):
        refused = (
            f"Testing {repo} at {sha}: GitHub answered {found.status} to reading the runs of {d.workflow} "
            f"in {d.repo}.\n\nFix: {found.fix}."
        )
        return _conclude(library, w, ended(d, Conclusion.FAILURE, f"couldn't read: {found.status}", refused))
    if found is None:
        if now - w.dispatched < NO_RUN_WITHIN:
            return w
        missing = (
            f"Testing {repo} at {sha}: no run of {d.workflow} in {d.repo} has {w.sid} in its run-name within "
            f"2 minutes of the dispatch; {RUN_NAME_RULE}."
        )
        return _conclude(library, w, ended(d, Conclusion.FAILURE, "couldn't start: no run", missing))
    if w.check.details_url != found.url:
        linked = replace(
            w.check,
            details_url=found.url,
            summary=f"Testing {repo} at {sha} with {d.workflow} in {d.repo}.\n\nDownstream run: {found.url}",
        )
        library.update_check(w.check_id, linked)
        w = replace(w, check=linked)
    if found.conclusion is RunConclusion.SUCCESS:
        summary = _result(repo, sha, d, found, _read(lambda: runs.failed_jobs(d, found)), "")
        return _conclude(library, w, ended(d, Conclusion.SUCCESS, "passed", summary, found.url))
    if found.conclusion is not None:
        summary = _result(repo, sha, d, found, _read(lambda: runs.failed_jobs(d, found)), "")
        return _conclude(library, w, ended(d, Conclusion.FAILURE, f"failed: {found.conclusion}", summary, found.url))
    if now - w.dispatched < dt.timedelta(minutes=d.timeout_minutes):
        return w
    how = f"; the run didn't complete within {d.timeout_minutes} minutes of the dispatch and is left running"
    summary = _result(repo, sha, d, found, _read(lambda: runs.failed_jobs(d, found)), how)
    title = f"timed out after {d.timeout_minutes} minutes"
    return _conclude(library, w, ended(d, Conclusion.TIMED_OUT, title, summary, found.url))


def collect(
    config: DownstreamConfig,
    library: Library,
    runs: Runs,
    pr: int,
    sha: str,
    clock: Callable[[], dt.datetime],
    sleep: Callable[[float], None],
) -> DownstreamCollected:
    """Each `downstream: <name>` check on sha still without a
    result is linked to the downstream run start dispatched, found by its shipmill-id, and
    concluded once that run completes, its timeout passes, or no run shows within 2 minutes.
    It looks every POLL_SECONDS. The answer says how each ended. A read of the downstream's runs that
    fails transiently (no answer, or a 5xx) is tried again on the next poll until the downstream's
    timeout, then its check fails with GitHub's status and the fix, and collect raises the error once
    every other check has ended. Any other error, a failed write of a check or a malformed answer
    included, raises at once"""
    if not SHA.fullmatch(sha):
        raise ShipmillError(f"--head is the full 40-character head SHA, got {sha!r}")
    pull = library.pull(pr)
    lines = []
    watching = []
    for d in config.downstreams:
        name = check_name(d.name)
        written = library.read_check(sha, name)
        if written is None:
            lines.append(f"{name}: no check on {sha}; nothing to collect")
            continue
        if not written.check.waiting:
            lines.append(f"{name}: already concluded: {one_line(written.check.title)}")
            continue
        sid, dispatched = parse_external_id(written.check.external_id, d.name)
        expected = shipmill_id(pull.repo, pr, sha, d.name)
        if sid != expected:
            raise ShipmillError(f"the check {name} on {sha} records the shipmill-id {sid}, not {expected}; rerun start")
        watching.append(_Watch(d, written.id, written.check, sid, dispatched))
    failed: list[ShipmillError] = []
    while watching:
        now = clock()
        still = []
        for w in watching:
            try:
                looked = _look(library, runs, pull.repo, sha, w, now)
            except _Unread as unread:  # this downstream's read alone; the others are still looked at (#3830)
                looked = _unread(library, pull.repo, sha, w, now, unread.error, failed)
            if isinstance(looked, str):
                lines.append(looked)
            else:
                still.append(looked)
        watching = still
        if watching:
            sleep(POLL_SECONDS)
    if len(failed) == 1:
        raise failed[0]
    if failed:
        raise ShipmillError("\n".join(str(e) for e in failed))
    return DownstreamCollected(command=NAME, said="\n".join(lines))


def _unread(
    library: Library, repo: str, sha: str, w: _Watch, now: dt.datetime, exc: ShipmillError, failed: list[ShipmillError]
) -> _Watch | str:
    """A look that failed: the watch, to look again on the next poll, until the downstream's timeout; then
    its check fails with GitHub's status and the fix, and the error is kept for collect's exit 2.
    The check shows on the library's pull request and the downstream may be private, so its summary
    carries nothing of GitHub's reply: the full error goes to the exit 2 alone"""
    d = w.downstream
    if now - w.dispatched < dt.timedelta(minutes=d.timeout_minutes):
        return w
    failed.append(named(w.check.name, exc))
    status = answered_status(str(exc))
    answer = f"; GitHub answered {status}" if status is not None else ""
    fix = exc.fix if exc.fix is not None else UNREAD_FIX
    summary = (
        f"Testing {repo} at {sha}: shipmill couldn't read the run of {d.workflow} in {d.repo} for "
        f"downstream {d.name} within {d.timeout_minutes} minutes of the dispatch{answer}.\n\nFix: {fix}."
    )
    try:
        return _conclude(library, w, ended(d, Conclusion.FAILURE, "couldn't read", summary))
    except ShipmillError as again:  # the check stays as it was; the exit 2 names both errors
        failed.append(named(w.check.name, again))
        return f"{w.check.name}: couldn't write its check"
