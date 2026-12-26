"""The deploy-step zone (spec 063): a changed job of a deploy workflow that no run a `Proof:` line of the
pull request's body names ran, with success, at the head's content of the file"""

from collections.abc import Sequence
from dataclasses import dataclass

from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.change_text import patch_lines, unfenced
from shipmill.domain.gate.pull_change import FileChange, PullChange, RunAttempt, RunJob
from shipmill.domain.grammar import PROOF_LINE, RUN_URL
from shipmill.domain.release.workflow_file import Job, is_workflow, jobs
from shipmill.ops.change_zones import Found, Pulls
from shipmill.policy.decide import Zone

NO_BASE = ("added", "copied")  # statuses with no file at the base
EVERY_JOB = ("added", "renamed", "copied")  # statuses whose every job at the head counts as changed


@dataclass(frozen=True, slots=True)
class ProofRun:
    """A GitHub Actions run a Proof: line names by its URL: its repo, its id, and the attempt
    the URL names (None: the run's latest attempt)"""

    repo: str
    run: int
    attempt: int | None


def proof_runs(body: str) -> tuple[ProofRun, ...]:
    """Each run URL on a Proof: line of the body, outside a code fence, in order, once each"""
    found: dict[ProofRun, None] = {}
    for line in unfenced(body):
        proof = PROOF_LINE.match(line)
        if proof is None:
            continue
        for url in RUN_URL.finditer(proof.group(1)):
            attempt = url.group("attempt")
            found[ProofRun(url.group("repo"), int(url.group("run")), None if attempt is None else int(attempt))] = None
    return tuple(found)


class NamedRuns:
    """The runs the pull request's Proof: lines name, each read once, by GETs only"""

    def __init__(self, pulls: Pulls, change: PullChange) -> None:
        self.pulls = pulls
        self.change = change
        self.named = proof_runs(change.body)
        self._attempts: dict[ProofRun, RunAttempt] = {}
        self._jobs: dict[tuple[int, int], tuple[RunJob, ...]] = {}
        self._blobs: dict[tuple[str, str], str] = {}

    @property
    def repo(self) -> str:
        if self.change.repo is None:
            raise ShipmillError(
                f"#{self.change.number}'s repo is unknown, so the runs its Proof: lines name can't be read"
            )
        return self.change.repo

    def attempt(self, proof: ProofRun) -> RunAttempt:
        if proof not in self._attempts:
            self._attempts[proof] = self.pulls.run_attempt(proof.run, proof.attempt)
        return self._attempts[proof]

    def jobs(self, attempt: RunAttempt) -> tuple[RunJob, ...]:
        key = (attempt.run, attempt.attempt)
        if key not in self._jobs:
            self._jobs[key] = self.pulls.attempt_jobs(attempt.run, attempt.attempt)
        return self._jobs[key]

    def blob(self, sha: str, path: str) -> str:
        if (sha, path) not in self._blobs:
            self._blobs[(sha, path)] = self.pulls.blob_at(sha, path)
        return self._blobs[(sha, path)]


def deploy_step(found: Found, pulls: Pulls, change: PullChange, file: FileChange, runs: NamedRuns) -> None:
    """deploy-step for each changed job of a deploy workflow that no named run covers"""
    before = None if file.status in NO_BASE else (file.previous or file.path)
    head = jobs(pulls.text_at(change.head, file.path))
    base = () if before is None or not is_workflow(before) else jobs(pulls.text_at(change.base, before))
    named = found.base.environment_workflow(file.path) or (
        before is not None and found.base.environment_workflow(before)
    )
    if not (named or any(j.environment for j in head) or any(j.environment for j in base)):
        return
    changed = _changed_jobs(file, base, head)
    if changed:
        _cover(found, runs, file.path, changed)


def _changed_jobs(file: FileChange, base: Sequence[Job], head: Sequence[Job]) -> list[Job]:
    """The jobs at the head the file's patch changes (S-063-4): those holding an added line, or
    whose block at the base holds a removed one; every job for a change outside every job, an
    added or renamed file, or no patch; none for a job the head no longer has"""
    if file.status in EVERY_JOB or file.patch is None:
        return list(head)
    lines = patch_lines(file.patch)
    ids: set[str] = set()
    for changed, side in ((lines.added, head), (lines.removed, base)):
        for line, _ in changed:
            job = next((j for j in side if j.holds(line)), None)
            if job is None:
                return list(head)
            ids.add(job.id)
    return [j for j in head if j.id in ids]


def _ran(job: Job, listed: Sequence[RunJob]) -> bool:
    """Whether the attempt ran the job and every leg of it succeeded: a job by its display name,
    a matrix leg `<name> (...)`, or a reusable workflow's job `<name> / ...`"""
    legs = [j for j in listed if j.name == job.name or j.name.startswith((f"{job.name} (", f"{job.name} / "))]
    return bool(legs) and all(leg.succeeded for leg in legs)


def _cover(found: Found, runs: NamedRuns, path: str, changed: Sequence[Job]) -> None:
    """deploy-step for each changed job no named run covers, then why each named run that
    doesn't count doesn't: another repo, another workflow, another content, or no successful job"""
    uncovered = list(changed)
    missing: dict[str, list[ProofRun]] = {}  # by job id: the runs of this content that didn't run it
    why: list[str] = []
    for proof in runs.named:
        if proof.repo.lower() != runs.repo.lower():
            why.append(f"run {proof.run} is not in {runs.repo}")
            continue
        attempt = runs.attempt(proof)
        if attempt.path != path:
            why.append(f"run {proof.run} ran {attempt.path}")
            continue
        if runs.blob(attempt.head_sha, path) != runs.blob(runs.change.head, path):
            why.append(f"run {proof.run} ran another content of {path}")
            continue
        listed = runs.jobs(attempt)
        for job in list(uncovered):
            if _ran(job, listed):
                uncovered.remove(job)
            else:
                missing.setdefault(job.id, []).append(proof)
    if not uncovered:
        return
    for job in uncovered:
        found.add(Zone.DEPLOY_STEP, f"{path}: job {job.id} changed and no Proof: run ran it at this content", path)
    for reason in why:
        found.add(Zone.DEPLOY_STEP, reason, path)
    for job in uncovered:
        for proof in missing.get(job.id, []):
            found.add(Zone.DEPLOY_STEP, f"run {proof.run} has no successful job {job.name}", path)
