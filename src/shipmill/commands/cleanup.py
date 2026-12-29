"""`shipmill cleanup`: delete the branch a release commit waited on. `land.yml` runs it whatever happened, so it
reads neither the config nor GitHub's API"""

import argparse
from collections.abc import Sequence
from dataclasses import dataclass

from shipmill import ops
from shipmill.commands import arguments
from shipmill.domain.grammar import FULL_OID
from shipmill.domain.release.version import Version
from shipmill.domain.release.work_branch import work_branch
from shipmill.host import checkout
from shipmill.host.git import Git
from shipmill.ops import release_prepare

NAME = "cleanup"
HELP = "delete a release commit's work branch"
ERRORS_AS_LINES = True  # the workflow's log


@dataclass(frozen=True, slots=True)
class CleanedUp(ops.Result):
    """`said`: whether there was a branch to delete, or that another run's was left alone"""

    said: str


def _commit(text: str) -> str:
    if not FULL_OID.fullmatch(text):
        raise argparse.ArgumentTypeError(f"{text!r} is not a full commit sha")
    return text


def run(argv: Sequence[str]) -> CleanedUp:
    parser = arguments(NAME, f"{HELP[0].upper()}{HELP[1:]}.")
    parser.add_argument("--version", required=True, type=Version.parse)
    parser.add_argument(
        "--sha", type=_commit, help="the release commit prepare pushed: a branch at another commit is left alone"
    )
    args = parser.parse_args(argv)
    done = release_prepare.cleanup(Git(checkout.top(args.repo)), args.version, args.sha)
    if done.left:
        at = f"at {done.left[:12]}" + (f", not {args.sha[:12]}" if args.sha else "")
        return CleanedUp(NAME, f"left {work_branch(args.version)} alone: another run replaced it, {at}")
    return CleanedUp(NAME, "deleted the work branch" if done.deleted else "no work branch to delete")
