"""A failed check of a branch's head, and its runs on the commits before it, as `script base-red` walks them
(S-079-3): an Actions job by the job of its name in a run of the head's workflow, another check run by its
name and app, a commit status by its context"""

import base64
import binascii
import urllib.parse
from collections.abc import Callable, Sequence
from dataclasses import dataclass

from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.check_entries import CheckEntry, released
from shipmill.domain.gate.red_base import Ran, Suspect, passed, suspects
from shipmill.forge.branch_gh import BranchGh, int_of, list_of, str_of
from shipmill.forge.check_reads import run_entry, status_entry, suite_of
from shipmill.forge.merge_reads import History

CONFIG_FOLDER, CONFIG_NAME = ".github", "shipmill.toml"
CONFIG = f"{CONFIG_FOLDER}/{CONFIG_NAME}"


@dataclass(frozen=True, slots=True)
class Job:
    """The workflow run of an Actions job: its workflow, its attempt, and what started it"""

    workflow: int
    attempt: int
    url: str
    event: object
    path: object


@dataclass(frozen=True, slots=True)
class FailedCheck:
    """A failed check of the head, with its workflow run for an Actions job"""

    entry: CheckEntry
    job: Job | None = None

    @property
    def url(self) -> str:
        if self.job is not None:
            return self.job.url
        return self.entry.urls[0] if self.entry.urls else ""


def job_args(run: int) -> list[str]:
    return [f"repos/{{owner}}/{{repo}}/actions/runs/{run}"]


def failed_checks(gh: BranchGh, red: Sequence[CheckEntry]) -> list[FailedCheck]:
    """The head's failed checks; the workflow run of each Actions job is read beside the others' (#2287).
    Nothing re-runs a commit status or another app's check run"""
    runs = [None if entry.commit_status else entry.workflow_run for entry in red]
    for run in runs:
        if run is not None:
            gh.start(job_args(run))
    return [FailedCheck(entry, None if run is None else _job(gh, run)) for entry, run in zip(red, runs, strict=True)]


def _job(gh: BranchGh, run: int) -> Job:
    data = gh.json(job_args(run))
    what = f"workflow run {run}"
    attempt, workflow = int_of(data, "run_attempt", what), int_of(data, "workflow_id", what)
    given = data if isinstance(data, dict) else {}
    return Job(workflow, attempt, str_of(data, "html_url", what), given.get("event"), given.get("path"))


def not_released(
    gh: BranchGh, sha: str, failed: list[FailedCheck], workflows: Callable[[str, str], frozenset[str]]
) -> list[FailedCheck]:
    """The failed checks but each job of a lane's release workflow or an environment's deploy workflow
    dispatched (#1485, #2198), which tests or deploys a tag, not the head, and each of shipmill's own
    prepare and land jobs in a run of the release workflow, whatever started it (#3600). The head's config,
    whose release workflows `workflows` names from its text and its place, is read only when a failed job's
    run was dispatched; no config leaves out only shipmill's own jobs"""
    named: frozenset[str] = frozenset()
    if any(f.job is not None and f.job.event == "workflow_dispatch" for f in failed):
        text = config_at(gh, sha)
        named = frozenset() if text is None else workflows(text, f"{CONFIG} at {sha[:7]}")
    return [f for f in failed if f.job is None or not released(f.entry.name, f.job.event, f.job.path, named)]


def config_at(gh: BranchGh, sha: str) -> str | None:
    """The commit's .github/shipmill.toml, None without one: the .github folder is listed first, which a
    commit a workflow was dispatched on has"""
    listed = gh.json([f"repos/{{owner}}/{{repo}}/contents/{CONFIG_FOLDER}?ref={sha}"])
    if not isinstance(listed, list):
        raise ShipmillError(f"the .github folder of {sha[:7]} is not a list: {str(listed)[:200]}")
    if not any(isinstance(i, dict) and i.get("name") == CONFIG_NAME and i.get("type") == "file" for i in listed):
        return None
    what = f"{CONFIG} at {sha[:7]}"
    data = gh.json([f"repos/{{owner}}/{{repo}}/contents/{CONFIG}?ref={sha}"])
    if str_of(data, "encoding", what) != "base64":
        raise ShipmillError(f"{what} is not base64: {str(data)[:200]}")
    try:
        return base64.b64decode(str_of(data, "content", what)).decode("utf-8")
    except (binascii.Error, UnicodeDecodeError) as exc:
        raise ShipmillError(f"{what} can't be decoded: {exc}") from None


def walk(gh: BranchGh, history: History, failed: FailedCheck, branch: str) -> list[Suspect] | None:
    """The commits that may have turned the check red, oldest first; None when it completed green on none of
    the history's commits"""
    ran = [Ran(False)]  # it failed on the head
    while (sha := history.at(len(ran))) is not None:
        one = ran_on(gh, failed, sha, branch)
        if one.passed:
            return suspects(history.path, ran)
        ran.append(one)
    return None


def ran_on(gh: BranchGh, failed: FailedCheck, sha: str, branch: str) -> Ran:
    """The check's newest run on a commit; an Actions job's two reads run beside each other (#2287)"""
    if failed.entry.commit_status:
        return Ran(passed(statuses(gh, failed.entry.name, sha, branch)))
    name = urllib.parse.quote(failed.entry.name, safe="")
    checks = f"repos/{{owner}}/{{repo}}/commits/{sha}/check-runs?check_name={name}&filter=all&per_page=100"
    workflow_runs = f"repos/{{owner}}/{{repo}}/actions/runs?head_sha={sha}&per_page=100"
    if failed.job is not None:
        gh.start_lines(checks, ".check_runs[]")
        gh.start_lines(workflow_runs, ".workflow_runs[]")
    entries = [run_entry(run, branch) for run in gh.lines(checks, ".check_runs[]")]
    entries = [e for e in entries if failed.entry.app is None or e.app == failed.entry.app]
    if failed.job is None:
        return Ran(passed(entries))
    listed = gh.lines(workflow_runs, ".workflow_runs[]")
    own = [run for run in listed if run.get("workflow_id") == failed.job.workflow]
    suites = {suite_of(run.get("check_suite_id")) for run in own}
    done = passed(e for e in entries if e.group in suites)
    if done is None and own:
        newest = max(own, key=lambda run: int_of(run, "id", "a workflow run"))
        if newest.get("status") == "completed" and newest.get("conclusion") == "cancelled":
            return Ran(None, str_of(newest, "html_url", "a workflow run"))
    return Ran(done)


def statuses(gh: BranchGh, context: str, sha: str, branch: str) -> list[CheckEntry]:
    """A commit's statuses of one context"""
    combined = gh.json([f"repos/{{owner}}/{{repo}}/commits/{sha}/status?per_page=100"])
    listed = list_of(combined, "statuses", f"the status of {sha[:7]}")
    if len(listed) < int_of(combined, "total_count", f"the status of {sha[:7]}"):
        raise ShipmillError(f"{sha[:7]} has more than 100 commit statuses; no partial list is judged")
    return [entry for status in listed if (entry := status_entry(status, branch)).name == context]
