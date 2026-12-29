"""`prepare`: a planned release stamped into the checkout, committed, and pushed to its work branch, where
CI runs on it; and `cleanup`, which deletes that branch once the run ends"""

import datetime as dt
from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol

from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.check_entries import RELEASE_CALLER as CALLER
from shipmill.domain.release.deployment import StartedRun
from shipmill.domain.release.lane import Lane
from shipmill.domain.release.version import Version
from shipmill.domain.release.work_branch import BLOCKING_BRANCH, blocked, work_branch
from shipmill.domain.release.workflow_run import ActionsRun, Forbidden
from shipmill.ops.release_git import ReleaseGit
from shipmill.ops.stamp import Files, stamp
from shipmill.policy.settings import Settings


class ActiveRuns(Protocol):
    def active_runs(self, workflow: str) -> Sequence[StartedRun]:
        """The workflow's runs on any branch that haven't finished; Forbidden when the token can't read Actions"""
        ...


class Stop(StrEnum):
    """Why prepare left a work branch it found on origin alone"""

    OWNED = "owned"  # another queued or in-progress run of the release workflow may own it
    FORBIDDEN = "forbidden"  # the token can't list the workflow's runs: no actions: read
    OUTSIDE = "outside"  # not in an Actions run, so no run to compare with


@dataclass(frozen=True, slots=True)
class Prepared:
    changed: tuple[str, ...]
    sha: str  # empty unless committed
    pushed: bool  # the work branch was pushed; False when it was on origin and prepare stopped
    found: str = ""  # the work branch's commit prepare found on origin, else empty
    stop: Stop | None = None  # why prepare stopped at the branch it found; None when it pushed

    @property
    def recovered(self) -> bool:
        """Whether prepare deleted an orphaned work branch before pushing its own"""
        return self.pushed and bool(self.found)


@dataclass(frozen=True, slots=True)
class BranchNote:
    """What prepare says of a work branch it found on origin: the run stays green either way (D-18)"""

    level: str  # a workflow command's: notice or warning
    title: str
    text: str


@dataclass(frozen=True, slots=True)
class Cleaned:
    """What cleanup did with the work branch; neither field set when origin had none"""

    deleted: bool = False
    left: str = ""  # the commit of a branch another run replaced, which stays


def prepare(
    git: ReleaseGit,
    files: Files,
    policy: Settings,
    lane: Lane,
    version: Version,
    base: str,
    today: dt.date,
    merges: Sequence[str] = (),
    prs: Sequence[int] = (),
    commit: bool = False,
    push: bool = False,
    runs: ActiveRuns | None = None,
    run: ActionsRun | None = None,
) -> Prepared:
    """Check out base, stamp it as version, and optionally commit and push the work branch.
    A work branch already on origin is deleted first when no other queued or in-progress run
    of the release workflow could own it (D-18); otherwise prepare stops without pushing"""
    if git.dirty():
        raise ShipmillError("the checkout has uncommitted changes; prepare stamps a clean checkout")
    git.run("checkout", "-q", "--detach", base)
    changed = tuple(stamp(files, policy, lane, version, today, merges))
    if not commit:
        return Prepared(changed, "", False)
    git.run("add", "-A")
    subject = f"Release {version}"
    if prs:
        subject += f" (hotfix: {', '.join(f'#{p}' for p in prs)})"
    git.run("commit", "-q", "-m", subject)
    sha = git.sha()
    if not push:
        return Prepared(changed, sha, False)
    work = work_branch(version)
    found = git.remote_branch(work)
    if found is not None:
        if (stop := _held(runs, run)) is not None:
            return Prepared(changed, sha, False, found, stop)
        # the lease deletes the branch only while it is still the commit no run owns
        error = git.push(f"--force-with-lease=refs/heads/{work}:{found}", f":refs/heads/{work}")
        if error and git.remote_branch(work) is not None:  # gone: it landed although git reported an error
            raise ShipmillError(f"deleting the orphaned {work} at {found[:12]} was rejected: {error}")
    elif git.remote_branch(BLOCKING_BRANCH) is not None:
        raise ShipmillError(blocked(work))
    error = git.push(f"{sha}:refs/heads/{work}")
    if error and git.remote_branch(work) != sha:  # at sha: it landed although git reported an error
        raise ShipmillError(f"pushing {work} was rejected: {error}")
    return Prepared(changed, sha, True, found or "")


def _held(runs: ActiveRuns | None, run: ActionsRun | None) -> Stop | None:
    """Why the work branch on origin may still be in use, or None when it is orphaned: no
    other run of the release workflow is queued or in progress. Any such run counts, since
    one whose CI still runs on the branch must never lose it"""
    if runs is None or run is None:
        return Stop.OUTSIDE
    try:
        active = runs.active_runs(run.workflow)
    except Forbidden:
        return Stop.FORBIDDEN
    return Stop.OWNED if any(r.id != run.id for r in active) else None


def branch_note(prepared: Prepared, version: Version, run: ActionsRun | None) -> BranchNote | None:
    """The stop at a work branch on origin, or its recovery; None when there was no such branch"""
    if not prepared.found:
        return None
    workflow = "the release workflow" if run is None else run.workflow
    at = f"{work_branch(version)} is on origin at {prepared.found[:12]}"
    if prepared.stop is None:
        text = f"{at}, and no other run of {workflow} is queued or in progress: deleted it and pushed this run's own"
        return BranchNote("notice", "Orphaned work branch replaced", text)
    why = {
        Stop.OWNED: f"another queued or in-progress run of {workflow} may own it",
        Stop.FORBIDDEN: (
            f"this run can't list the runs of {workflow} to tell whether one owns it: grant `actions: read`"
            f" to the prepare job in {CALLER}, so a run deletes a work branch no run owns"
        ),
        Stop.OUTSIDE: "outside a GitHub Actions run nothing tells whether a run owns it",
    }[prepared.stop]
    text = f"{at}; {why}. This run releases nothing; delete the branch if no run uses it"
    return BranchNote("warning", "Work branch held", text)


def cleanup(git: ReleaseGit, version: Version, sha: str | None = None) -> Cleaned:
    """Delete the release commit's work branch while it is at sha, the commit this run made. One at another
    commit is another run's (D-18) and stays. Without sha, as a land.yml older than #3800 runs it, the
    branch's own run can't be told, so the commit found on origin is the one deleted"""
    work = work_branch(version)
    found = git.remote_branch(work)
    if found is None:
        return Cleaned()
    if sha is not None and found != sha:
        return Cleaned(left=found)
    # the lease deletes the branch only while it is still at the commit read
    error = git.push(f"--force-with-lease=refs/heads/{work}:{found}", f":refs/heads/{work}")
    if not error:
        return Cleaned(deleted=True)
    now = git.remote_branch(work)
    if now == found:
        raise ShipmillError(f"deleting {work} was rejected: {error}")
    # gone: the delete landed although git reported an error; moved: another run replaced it meanwhile
    return Cleaned(deleted=True) if now is None else Cleaned(left=now)
