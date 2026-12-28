"""`shipmill milestones`: the milestones that wait, were overtaken or released, or are missing (specs 022, 068)"""

import datetime as dt
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from shipmill import cli_command, ops
from shipmill.commands import arguments
from shipmill.domain.errors import ShipmillError
from shipmill.domain.release.milestone_rows import MilestoneRow, milestone_rows
from shipmill.domain.release.plan import moment
from shipmill.forge.release_reads import ReleaseReads
from shipmill.forge.repo_gh import RepoGh
from shipmill.host import checkout
from shipmill.host.git import Git
from shipmill.host.release_files import ReleaseFiles
from shipmill.policy.settings import Settings
from shipmill.reconcile.release_plan import PlanHub, Planner

NAME = "milestones"
HELP = "report the milestones that wait, were overtaken or released, or are missing"


@dataclass(frozen=True, slots=True)
class Milestones(ops.Result):
    """`error`: why the milestones couldn't be read, None once they are; `refused`: each key of the settings
    dropped with a refusal (S-052-11)"""

    milestones: tuple[MilestoneRow, ...]
    error: str | None = None
    refused: tuple[Mapping[str, str], ...] = ()


def landing(git: Git) -> str:
    """The head of the branch releases land on: the one the config at origin's default branch names, else
    that default branch (#694, #697), fetched first"""
    branch = git.landing_branch()
    # --force, as the watch fetches: a moving major tag (v0) would refuse the fetch otherwise
    git.run("fetch", "-q", "--force", "--tags", "origin", f"+refs/heads/{branch}:refs/remotes/origin/{branch}")
    return git.sha(f"refs/remotes/origin/{branch}")


def read(root: Path, now: dt.datetime, hub: PlanHub | None = None) -> Milestones:
    """The rows of the lanes with milestone = true, from the planner the release runs (#475); without such a
    lane nothing is fetched or read. What the planner can't read is `error`, and the exit code stays 0, as a
    report's does"""
    top = checkout.top(root)
    repo = checkout.origin(top)
    if repo is None:
        raise ShipmillError(f"{top}'s origin isn't a GitHub repo")
    policy = checkout.settings(top)
    if policy is None or not any(rule.milestone for rule in policy.lanes.values()):
        return Milestones(NAME, (), refused=() if policy is None else refusals(policy))
    git = Git(top)
    head = landing(git)
    reads = hub or ReleaseReads(RepoGh(top).read)
    try:
        findings = Planner(git, ReleaseFiles(git, policy), policy, reads, now).milestone_findings(head)
    except ShipmillError as error:
        return Milestones(NAME, (), str(error), refusals(policy))
    app = policy.agents is not None and policy.agents.app_id is not None
    return Milestones(NAME, tuple(milestone_rows(repo, findings, cli_command(), app)), None, refusals(policy))


def refusals(policy: Settings) -> tuple[Mapping[str, str], ...]:
    return tuple(key.record() for key in policy.refused)


def run(
    argv: Sequence[str],
    hub: PlanHub | None = None,
    clock: Callable[[], dt.datetime] = lambda: dt.datetime.now(dt.UTC),
) -> Milestones:
    parser = arguments(NAME, f"{HELP[0].upper()}{HELP[1:]}, each with its fix. It writes nothing to GitHub.")
    parser.add_argument("--now", type=moment, help="ISO time with offset (default: now)")
    args = parser.parse_args(argv)
    return read(args.repo, args.now or clock(), hub)
