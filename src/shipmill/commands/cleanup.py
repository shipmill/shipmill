"""`shipmill cleanup`: delete the branch a release commit waited on. `land.yml` runs it whatever happened, so it
reads neither the config nor GitHub's API"""

from collections.abc import Sequence
from dataclasses import dataclass

from shipmill import ops
from shipmill.commands import arguments
from shipmill.domain.release.version import Version
from shipmill.host import checkout
from shipmill.host.git import Git
from shipmill.ops import release_prepare

NAME = "cleanup"
HELP = "delete a release commit's work branch"
ERRORS_AS_LINES = True  # the workflow's log


@dataclass(frozen=True, slots=True)
class CleanedUp(ops.Result):
    """`said`: whether there was a branch to delete"""

    said: str


def run(argv: Sequence[str]) -> CleanedUp:
    parser = arguments(NAME, f"{HELP[0].upper()}{HELP[1:]}.")
    parser.add_argument("--version", required=True, type=Version.parse)
    args = parser.parse_args(argv)
    deleted = release_prepare.cleanup(Git(checkout.top(args.repo)), args.version)
    return CleanedUp(NAME, "deleted the work branch" if deleted else "no work branch to delete")
