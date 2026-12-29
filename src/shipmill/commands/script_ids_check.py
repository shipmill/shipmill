"""`shipmill script ids check` (spec 177): each number a change adds is reserved on GitHub. It reads the refs
with git, so CI needs no token beyond the checkout's"""

import functools
from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum

from shipmill import ops
from shipmill.commands import arguments
from shipmill.forge import id_refs
from shipmill.host import checkout
from shipmill.host.git import Git
from shipmill.host.line_files import CommitTree, WorkTree
from shipmill.ops import ids

NAME = "script ids check"
HELP = "exit 1 naming each id the change adds that nobody reserved (spec 177)"
BASE = "origin/main"


class Outcome(StrEnum):
    """Whether each new id is reserved"""

    PASSED = "passed"
    UNRESERVED = "unreserved"


@dataclass(frozen=True, slots=True)
class IdsChecked(ops.Result):
    """The ids the working tree has and its merge-base with the base lacks, those that have no ref, and the
    command that reserves them, null when there is none"""

    outcome: Outcome
    base: str
    new: tuple[str, ...]
    unreserved: tuple[str, ...]
    fix: str | None


def run(argv: Sequence[str]) -> IdsChecked:
    parser = arguments(NAME, f"{HELP[0].upper()}{HELP[1:]}.")
    parser.add_argument("--base", default=BASE, help=f"the ref the change is made against (default: {BASE})")
    args = parser.parse_args(argv)
    top = checkout.top(args.repo)
    git = Git(top)
    base = git.run("merge-base", "--end-of-options", args.base, "HEAD").strip()
    new = ids.added(WorkTree(top), CommitTree(top, base))
    missing = tuple(ids.unreserved(new, functools.partial(id_refs.listed, git)))
    fix = ids.reserve_command(missing) if missing else None
    outcome = Outcome.UNRESERVED if missing else Outcome.PASSED
    return IdsChecked(NAME, outcome, args.base, tuple(map(str, new)), missing, fix)
