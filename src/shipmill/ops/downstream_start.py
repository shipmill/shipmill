"""`downstream start` (spec 032): a check per downstream on a pull request's head, and each downstream's own
workflow started as the App.

It never reads, checks out, or runs the pull request's code: it reads the pull request's head SHA and
repository through the API, and a fork's head is dispatched only when a person starts the run (D-16, D-37)"""

import datetime as dt
from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
from typing import Protocol

from shipmill.domain.errors import ShipmillError
from shipmill.domain.grammar import SHA
from shipmill.domain.release.downstream import (
    REPORT_RUNNING,
    SERVER,
    WORKFLOW,
    CheckRun,
    CommitSha,
    Conclusion,
    DispatchRefused,
    Pull,
    Status,
    check_name,
    external_id,
    shipmill_id,
)
from shipmill.ops.downstream_checks import Library, ended, named, put, ref_text
from shipmill.ops.result import Result
from shipmill.policy.downstream import Downstream, DownstreamConfig

NAME = "downstream start"
FORK_TITLE = "a fork's pull request runs downstream tests only by hand"
RUNNING = "running"  # a required check's title until collect concludes it
OLD_CALLER_FIX = "shipmill init --downstream --force"  # rewrites a caller written before the sha input


@dataclass(frozen=True, slots=True, kw_only=True)
class DownstreamStarted(Result):
    """What start did, a line each. `moved` is true when a person's start named a head the pull request no
    longer has: then nothing was written, minted or dispatched, and `said` names the new head"""

    said: str
    moved: bool = False


class Dispatcher(Protocol):
    def dispatch(self, downstream: Downstream, inputs: Mapping[str, str]) -> DispatchRefused | None:
        """Start the downstream's workflow on its ref with the inputs; a DispatchRefused when GitHub
        refuses it for the App's installation or the workflow, None once it is started"""
        ...


type KeyCheck = Callable[[], str | None]
"""What is wrong with the App's key, or None"""


def dispatched_sha(text: str | None) -> CommitSha:
    """--sha of a workflow_dispatch start: the head SHA the person read; missing or malformed is
    a caller written before the sha input, or a bad dispatch"""
    if text is None or not SHA.fullmatch(text):
        got = "no --sha" if text is None else f"--sha {text!r}"
        raise ShipmillError(
            f"a workflow_dispatch start names the head SHA the person read with --sha, the 40 lowercase "
            f"hexadecimal characters of the workflow's sha input; got {got}. Dispatch it with "
            f"-f sha=<head SHA>, and rewrite a caller without the sha input with `{OLD_CALLER_FIX}`"
        )
    return CommitSha(text)


def moved(pr: int, current: str, named: CommitSha) -> str:
    """The line a dispatched start prints when the head moved after the person read it"""
    return f"the head of #{pr} is {current}, not {named}; read the new commits and start again with -f sha={current}"


def start(
    config: DownstreamConfig,
    library: Library,
    dispatcher: Dispatcher,
    key: KeyCheck,
    pr: int,
    actor: str | None,
    origin: str,
    clock: Callable[[], dt.datetime],
    pinned: CommitSha | None = None,
) -> DownstreamStarted:
    """A check per downstream on the pull request's head, each
    downstream's workflow dispatched, then collect dispatched on the library's default branch.
    actor is the person or bot who started a workflow_dispatch run, None on pull_request_target.
    pinned is the head SHA that person read, which a workflow_dispatch start needs: when the
    head is another, start writes, mints, and dispatches nothing and says so.
    origin is the library's own repository"""
    if actor is not None and pinned is None:
        dispatched_sha(None)  # raises: a person's start names the head it is for
    if actor is None and pinned is not None:
        raise ShipmillError("--sha pins a workflow_dispatch start, which names its --actor; omit it otherwise")
    for d in config.downstreams:
        if d.repo.lower() == origin.lower():
            raise ShipmillError(
                f"[downstream.{d.name}] names {d.repo}, this library's own repository; "
                "a downstream is another repository that depends on it"
            )
    pull = library.pull(pr)
    sha = pull.head_sha
    if pull.fork and actor is not None and actor.endswith("[bot]"):
        raise ShipmillError(f"a fork's downstream run is started by a person, not {actor}")
    if pinned is not None and pinned.value != sha:  # before any check, token, or dispatch (S-032-18)
        return DownstreamStarted(command=NAME, said=moved(pr, sha, pinned), moved=True)
    if pull.fork and actor is None:
        return _started(_hold_fork(config, library, pull))
    problem = key()
    if problem is not None:
        for d in config.downstreams:
            summary = f"Testing {pull.repo} at {sha}: shipmill couldn't start {d.workflow} in {d.repo}: {problem}"
            put(library, sha, ended(d, Conclusion.FAILURE, "couldn't start: the App's key", summary))
        raise ShipmillError(problem)
    lines: list[str] = []
    started = 0
    for d in config.downstreams:
        try:
            if _start_one(library, dispatcher, pull, d, clock, lines):
                started += 1
        except ShipmillError as exc:  # any write or dispatch after a run started (#3830)
            if started:  # the runs already started still get a collector, or their checks never end
                library.dispatch_collect(pull.default_branch, pr, sha)
            raise named(check_name(d.name), exc) from exc
    if started:
        library.dispatch_collect(pull.default_branch, pr, sha)
        lines.append(f"started {WORKFLOW} on {pull.default_branch} to collect the results for {sha}")
    return _started(lines)


def _start_one(
    library: Library,
    dispatcher: Dispatcher,
    pull: Pull,
    d: Downstream,
    clock: Callable[[], dt.datetime],
    lines: list[str],
) -> bool:
    """Write the downstream's running check and dispatch its workflow; true once its run is started.
    A dispatch GitHub refuses fails the check and start goes on; any other error is recorded on the
    check and raised"""
    sha = pull.head_sha
    sid = shipmill_id(pull.repo, pull.number, sha, d.name)
    summary = (
        f"Testing {pull.repo} at {sha} with {d.workflow} in {d.repo} on {ref_text(d)}, "
        f"for up to {d.timeout_minutes} minutes.\n\nshipmill-id: `{sid}`"
    )
    if d.report_only:
        summary += "\n\nThis downstream is report-only: its result never holds the merge."
        running = CheckRun(check_name(d.name), Status.COMPLETED, Conclusion.NEUTRAL, REPORT_RUNNING, summary)
    else:
        running = CheckRun(check_name(d.name), Status.IN_PROGRESS, None, RUNNING, summary)
    when = clock()
    check_id = put(library, sha, replace(running, external_id=external_id(sid, when)))
    inputs = {"library-repo": pull.repo, "library-ref": sha, "shipmill-id": sid}
    try:
        refusal = dispatcher.dispatch(d, inputs)
    except ShipmillError as exc:  # recorded on the check before the exit 2
        failed = f"Testing {pull.repo} at {sha}: shipmill couldn't start {d.workflow} in {d.repo}: {exc}"
        library.update_check(check_id, ended(d, Conclusion.FAILURE, "couldn't start", failed))
        raise
    if refusal is None:
        lines.append(f"{check_name(d.name)}: started {d.workflow} in {d.repo} on {ref_text(d)} ({sid})")
        return True
    refused = (
        f"Testing {pull.repo} at {sha}: GitHub answered {refusal.status} to the dispatch of {d.workflow} "
        f"in {d.repo}.\n\nFix: {refusal.fix}."
    )
    library.update_check(check_id, ended(d, Conclusion.FAILURE, f"couldn't start: {refusal.status}", refused))
    lines.append(f"{check_name(d.name)}: couldn't start, {refusal.status}: {refusal.fix}")
    return False


def _started(lines: list[str]) -> DownstreamStarted:
    return DownstreamStarted(command=NAME, said="\n".join(lines))


def _hold_fork(config: DownstreamConfig, library: Library, pull: Pull) -> list[str]:
    """A fork's head is code no maintainer has read: no dispatch until a person starts one"""
    where = pull.head_repo if pull.head_repo is not None else "a deleted fork"
    command = f"gh workflow run {WORKFLOW} -f pr={pull.number} -f sha={pull.head_sha}"
    summary = (
        f"The head of this pull request, {pull.head_sha}, is in {where}, not {pull.repo}. A downstream's "
        "workflow would run it with the downstream's secrets on its runners, so it runs only once a "
        f"maintainer has read the change at this commit and starts it for that commit; the run refuses "
        f"any other head:\n\n```\n{command}\n```"
    )
    page = f"{SERVER}/{pull.repo}/actions/workflows/{WORKFLOW}"  # GitHub asks action_required for a details URL
    lines = []
    for d in config.downstreams:
        put(library, pull.head_sha, ended(d, Conclusion.ACTION_REQUIRED, FORK_TITLE, summary, page, mark=False))
        lines.append(f"{check_name(d.name)}: waits for a person: {command}")
    return lines
