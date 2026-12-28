"""Downstream tests (spec 032): the check a library's pull request has per downstream, the id that ties it
to the downstream's workflow run, the pull request and the run as they are read, and a dispatch or a read
GitHub refused"""

import datetime as dt
from dataclasses import dataclass
from enum import StrEnum

from shipmill.domain.errors import ShipmillError
from shipmill.domain.grammar import DISPATCH_BLOCK, LINE_UNSAFE, SHA, SHA_INPUT, YAML_COMMENT

WORKFLOW = "downstream.yml"  # the library's caller of the reusable workflow; collect is dispatched on it
SERVER = "https://github.com"
INPUTS = ("library-repo", "library-ref", "shipmill-id")  # what a downstream's workflow_dispatch declares
RUN_NAME_RULE = "its run-name must contain inputs.shipmill-id"
REPORT_RUNNING = "report-only: running"  # a report-only check is completed from the start: its title says it waits
SECRET = "SHIPMILL_DOWNSTREAM_KEY"  # the library's repository secret holding the App's private key
_SHOWN = 100  # characters of a text from GitHub that one line shows


@dataclass(frozen=True, slots=True)
class CommitSha:
    """A full commit SHA as GitHub writes it: 40 lowercase hexadecimal characters, nothing else"""

    value: str

    def __post_init__(self) -> None:
        if not SHA.fullmatch(self.value):
            raise ShipmillError(f"a commit SHA is 40 lowercase hexadecimal characters, got {self.value!r}")

    def __str__(self) -> str:
        return self.value


def declares_sha(text: str) -> bool:
    """Whether a caller's workflow_dispatch declares the sha input: a caller written before it
    refuses a dispatch carrying sha, and one written after needs it. A text check, not a YAML
    parse; comments are cut first"""
    block = DISPATCH_BLOCK.search(YAML_COMMENT.sub("", text))
    return block is not None and SHA_INPUT.search(block["body"]) is not None


def check_name(name: str) -> str:
    return f"downstream: {name}"


def shipmill_id(library: str, pr: int, sha: str, name: str) -> str:
    """The id a downstream run's run-name carries, so collect finds the run the dispatch started"""
    return f"{library}#{pr}@{sha}/{name}"


def external_id(sid: str, dispatched: dt.datetime) -> str:
    """A check's external_id: the shipmill-id and the dispatch time, so the state lives on the
    forge (N-2). The time is taken just before the dispatch, so no run it started is older"""
    return f"{sid} {dispatched.astimezone(dt.UTC).isoformat(timespec='seconds')}"


def parse_external_id(value: str, name: str) -> tuple[str, dt.datetime]:
    """external_id's inverse: the shipmill-id and the dispatch time start recorded on a check"""
    sid, _, when = value.rpartition(" ")
    try:
        dispatched = dt.datetime.fromisoformat(when)
    except ValueError:
        dispatched = None
    if not sid or dispatched is None or dispatched.tzinfo is None:
        raise ShipmillError(
            f"the check {check_name(name)} has external_id {value!r}, not the shipmill-id and dispatch time "
            "`downstream start` writes; rerun start"
        )
    return sid, dispatched


class Status(StrEnum):
    QUEUED = "queued"
    IN_PROGRESS = "in_progress"
    COMPLETED = "completed"


class Conclusion(StrEnum):
    """A check run's conclusion, as GitHub accepts and reports it"""

    SUCCESS = "success"
    FAILURE = "failure"
    NEUTRAL = "neutral"
    TIMED_OUT = "timed_out"
    ACTION_REQUIRED = "action_required"
    CANCELLED = "cancelled"
    SKIPPED = "skipped"
    STALE = "stale"


@dataclass(frozen=True, slots=True)
class CheckRun:
    """A check run as written: its conclusion is None while it is in progress"""

    name: str
    status: Status
    conclusion: Conclusion | None
    title: str
    summary: str
    external_id: str = ""
    details_url: str = ""

    @property
    def waiting(self) -> bool:
        """Without a result yet: a required one still in progress, or a report-only one, completed
        from the start, still titled running"""
        return self.status is not Status.COMPLETED or self.title == REPORT_RUNNING


@dataclass(frozen=True, slots=True)
class Written:
    """A check as GitHub holds it on a commit: its id and what it says"""

    id: int
    check: CheckRun


@dataclass(frozen=True, slots=True)
class Pull:
    """The library's pull request as start reads it: never its code"""

    number: int
    head_sha: str  # the full 40-character SHA
    head_repo: str | None  # owner/name; None when the fork was deleted
    repo: str  # the library's owner/name, the pull request's base
    default_branch: str  # the library's

    @property
    def fork(self) -> bool:
        return self.head_repo is None or self.head_repo.lower() != self.repo.lower()


@dataclass(frozen=True, slots=True)
class DispatchRefused:
    """A dispatch, or a read of the runs it started, that GitHub refused: its HTTP status and what fixes it"""

    status: int
    fix: str


class RunConclusion(StrEnum):
    """A workflow run's or a job's conclusion, as GitHub reports it"""

    SUCCESS = "success"
    FAILURE = "failure"
    NEUTRAL = "neutral"
    CANCELLED = "cancelled"
    SKIPPED = "skipped"
    TIMED_OUT = "timed_out"
    ACTION_REQUIRED = "action_required"
    STALE = "stale"
    STARTUP_FAILURE = "startup_failure"

    @property
    def failed(self) -> bool:
        """A job that failed; a run passes only on success"""
        return self not in {RunConclusion.SUCCESS, RunConclusion.NEUTRAL, RunConclusion.SKIPPED}


@dataclass(frozen=True, slots=True)
class Run:
    """A downstream workflow run as collect reads it: its id, its page, and its conclusion,
    never its run-name beyond the shipmill-id nor its logs"""

    id: int
    url: str
    conclusion: RunConclusion | None  # None until it completes


def one_line(text: str) -> str:
    """A text from GitHub, such as a job's name, as a summary or a log shows it: one line, no backtick, cut
    when long"""
    shown = " ".join(LINE_UNSAFE.sub(" ", text).split())
    return shown if len(shown) <= _SHOWN else shown[: _SHOWN - 1] + "…"


class UnreadableDownstream(ShipmillError):
    """The maintainer's login can't read a downstream repository"""


@dataclass(frozen=True, slots=True)
class Found:
    """A downstream's workflow file as doctor read it: the ref read, and its text, None when
    the file isn't on that ref"""

    ref: str
    text: str | None


def not_installed(app_id: int, repo: str) -> str:
    return f"the App {app_id} is not installed on {repo}, or lacks Actions: read and write"
