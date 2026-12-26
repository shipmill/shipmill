"""`shipmill worktrees` (spec 002): each worktree of the repository, REMOVABLE once its work provably
landed, or KEPT and why. `--prune` removes the REMOVABLE ones of that same judgement, never by force,
each with the local branch it held unless some commit isn't proven landed (D-127)"""

import datetime as dt
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path

from shipmill import ops
from shipmill.commands import arguments
from shipmill.domain.gate.worktrees import Judged, OpenSessions, TreePulls, TreeVerdict, judge
from shipmill.forge.worktree_pulls import WorktreePulls
from shipmill.host.git import Git
from shipmill.host.worktrees import ClaudeSessions, GitTreeReads, GitWorktrees
from shipmill.ops.worktrees import prune

NAME = "worktrees"
HELP = "every worktree of the repo, REMOVABLE once its work landed, or KEPT and why; --prune removes the former"


@dataclass(frozen=True, slots=True)
class Row:
    """A worktree: its path from the main checkout, and its verdict with the reason, on a REMOVABLE
    one a note when the prune keeps its branch"""

    path: str
    branch: str | None
    head: str | None
    verdict: TreeVerdict
    reason: str | None
    created: dt.datetime | None
    age_hours: int | None

    @classmethod
    def of(cls, judged: Judged) -> Row:
        tree, created = judged.worktree, judged.created
        when = None if created is None else created.replace(microsecond=0)
        return cls(judged.path, tree.branch, tree.head, judged.verdict, judged.reason, when, judged.age_hours)


@dataclass(frozen=True, slots=True)
class Worktrees(ops.Result):
    """Every worktree in git's order, the main checkout first"""

    worktrees: tuple[Row, ...]


@dataclass(frozen=True)
class Machine:
    """What the command asks beside git: the repo's pull requests, Claude Code's sessions and the time,
    each a parameter a test passes (D-208)"""

    pulls: Callable[[Path], TreePulls] = WorktreePulls
    sessions: Callable[[Path], OpenSessions] = ClaudeSessions
    now: Callable[[], dt.datetime] = lambda: dt.datetime.now(dt.UTC)


def read(root: Path, *, pruned: bool = False, dry_run: bool = False, machine: Machine | None = None) -> Worktrees:
    """The worktrees of the repository root is a checkout of, the REMOVABLE ones removed when pruned,
    or named as they would be on a dry run"""
    machine = machine or Machine()
    git = Git(root)
    judged = judge(GitTreeReads(git), machine.pulls(root), machine.sessions(root), machine.now())
    if pruned:
        judged = prune(GitWorktrees(git), judged, dry_run)
    return Worktrees(NAME, tuple(Row.of(one) for one in judged))


def run(argv: Sequence[str], machine: Machine | None = None) -> Worktrees:
    parser = arguments(NAME, "List every worktree of the repo with its verdict, and remove the landed ones.")
    parser.add_argument(
        "--prune",
        action="store_true",
        help="remove each REMOVABLE worktree (never forced) and the local branch it held, keeping the branch"
        " when its commits aren't proven landed (its note says so); they print as REMOVED",
    )
    parser.add_argument(
        "--dry-run", action="store_true", help="with --prune: print the REMOVABLE ones as WOULD_REMOVE, remove nothing"
    )
    args = parser.parse_args(argv)
    if args.dry_run and not args.prune:
        parser.error("--dry-run goes with --prune")
    return read(args.repo, pruned=args.prune, dry_run=args.dry_run, machine=machine)
