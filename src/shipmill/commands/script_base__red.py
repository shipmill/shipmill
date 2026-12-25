"""`shipmill script base-red`: a red default branch, and the merges that may have turned it red (spec 079).

It reads GitHub alone (D-6): the branch's head, its checks as the merge gate reads a base (D-75), and, for a
red head, the runs and merges behind it, at most `--limit` commits back. `domain.gate.red_base.BaseState`
says each state. A job of a workflow the head's config names for a tag, dispatched, isn't counted: it tests
the tag (#1485, #2198); nor is shipmill's own prepare or land job in a run of the release workflow, whatever
started it, a release's failure (#3600). `repair` names the open pull requests whose `item repairs=` pair names a failed
check, `asked` the open issues of `--bot-login` that open with the branch's base-red pair. It exits 0 with a
reading, whatever its state, and 2 when a read fails"""

import json
from collections.abc import Callable, Sequence
from dataclasses import dataclass

from shipmill import ops
from shipmill.commands import arguments
from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.merge_verdict import GateError
from shipmill.domain.gate.red_base import BaseState, BlamedMerge, asked, joined, repairing
from shipmill.forge.branch_gh import BranchGh, str_of
from shipmill.forge.check_reads import HeadChecks, head_checks
from shipmill.forge.merge_reads import OPEN_ITEMS, History, Tags, candidate, open_items, pulls_args
from shipmill.forge.red_checks import FailedCheck, failed_checks, not_released, walk
from shipmill.store.merge_base import release_workflows

NAME = "script base-red"
HELP = "whether a branch's head is red, and the merges that may have turned it red"
LIMIT = 30


@dataclass(frozen=True, slots=True)
class RunOf:
    """A check of the head and its run's URL"""

    check: str
    url: str


@dataclass(frozen=True, slots=True)
class BaseRed(ops.Result):
    """The branch's head and its state: the failed checks, those rerunning after a failure, the runs to re-run
    before a merge is blamed, the merges that may be the cause, oldest first, and the pull requests and issues
    open about it"""

    state: BaseState
    branch: str
    sha: str
    failed: tuple[RunOf, ...]
    pending: tuple[RunOf, ...]
    rerun: tuple[str, ...]
    candidates: tuple[BlamedMerge, ...]
    repair: tuple[int, ...]
    asked: tuple[int, ...]


type Read = Callable[[str, str | None, str | None, int], BaseRed]
"""`read`, for a caller that takes a stand-in"""


def read(repo: str, branch: str | None = None, bot: str | None = None, limit: int = LIMIT) -> BaseRed:
    """The reading of repo's branch, its default one without branch"""
    try:
        return _read(BranchGh(repo), branch, bot, limit)
    except GateError as exc:
        raise ShipmillError(str(exc)) from None


def _read(gh: BranchGh, branch: str | None, bot: str | None, limit: int) -> BaseRed:
    if bot is not None:  # #2287: read whatever the head reads, so it starts beside the head's reads
        gh.start_lines(OPEN_ITEMS, ".[]")
    if branch is None:
        branch = str_of(gh.json(["repos/{owner}/{repo}"]), "default_branch", gh.repo)
    try:
        head = head_checks(branch, gh.text)
    except json.JSONDecodeError as exc:
        raise ShipmillError(f"the checks of {branch}'s head are not JSON: {exc}") from None
    failed = not_released(gh, head.sha, failed_checks(gh, [e for e in head.entries if e.red]), release_workflows)
    pending = () if failed else tuple(RunOf(e.name, e.run_url) for e in head.entries if e.rerunning)
    rerun = tuple(sorted({f.url for f in failed if f.job is not None and f.job.attempt == 1}))
    candidates: tuple[BlamedMerge, ...] = ()
    if not failed:
        state = BaseState.PENDING if pending else BaseState.GREEN
    elif rerun:
        state = BaseState.RERUN_DUE
    else:
        state, candidates = blame(gh, head, failed, branch, bot, limit)
    items = open_items(gh) if failed or bot is not None else []
    return BaseRed(
        NAME,
        state,
        branch,
        head.sha,
        tuple(RunOf(f.entry.name, f.url) for f in failed),
        pending,
        rerun,
        candidates,
        repairing(items, [f.entry for f in failed]),
        asked(items, bot, branch),
    )


def blame(
    gh: BranchGh, head: HeadChecks, failed: Sequence[FailedCheck], branch: str, bot: str | None, limit: int
) -> tuple[BaseState, tuple[BlamedMerge, ...]]:
    """The commits after each failed check's last green up to its first red, and whether each is revertable"""
    history = History(gh, head.sha, limit)
    walked = [walk(gh, history, check, branch) for check in failed]
    commits = joined(one for found in walked for one in found or ())
    tags = Tags(gh)
    for commit in commits:  # #2287: each commit's first read, beside the others
        gh.start(pulls_args(commit.sha))
    candidates = tuple(candidate(gh, commit, bot, tags, history) for commit in commits)
    if None in walked:
        return BaseState.NO_GREEN, candidates
    return (BaseState.CULPRIT if len(candidates) == 1 else BaseState.CANDIDATES), candidates


def run(argv: Sequence[str]) -> BaseRed:
    parser = arguments(NAME, f"Print {HELP}.", checkout=False)
    parser.add_argument("repo", help="owner/name")
    parser.add_argument("--branch", help="the branch to read (default: the repo's default branch)")
    parser.add_argument("--bot-login", help="the login the gate merges as, such as <slug>[bot]")
    parser.add_argument(
        "--limit", type=int, default=LIMIT, help=f"commits walked back per failed check (default {LIMIT})"
    )
    args = parser.parse_args(argv)
    if args.limit < 2:
        parser.error(f"--limit is at least 2, got {args.limit}")
    if args.bot_login is not None and not args.bot_login.strip():
        parser.error("--bot-login names a login, such as <slug>[bot]")
    if args.branch is not None and not args.branch.strip():
        parser.error("--branch names a branch")
    return read(args.repo, args.branch, args.bot_login, args.limit)
