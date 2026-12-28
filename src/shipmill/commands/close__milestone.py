"""`shipmill close-milestone`: roll the milestone titled a stable release once it landed (spec 068). `land.yml`'s
milestone job runs it, after the land job"""

import os
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from shipmill import ops
from shipmill.commands import arguments
from shipmill.domain.release.lane import Lane
from shipmill.domain.release.version import Version
from shipmill.forge.release_writes import MilestoneGh
from shipmill.forge.workflow_writer import WorkflowWriter
from shipmill.forge.writer import Gh
from shipmill.host import checkout
from shipmill.ops.milestone_close import MilestoneHub, close_milestone

NAME = "close-milestone"
HELP = (
    "close the milestone titled a stable release once land released it, moving its open issues"
    " to the next milestone, on a lane with close_milestone (spec 068)"
)
ERRORS_AS_LINES = True  # the workflow's log


@dataclass(frozen=True, slots=True)
class MilestoneClosed(ops.Result):
    """`said`: what became of the milestone, empty when there was nothing to do. `failed`: a read or a write
    failed, and the last line of `said` names the command that does what is left"""

    said: str
    failed: bool = False


def run(
    argv: Sequence[str],
    environ: Mapping[str, str] = os.environ,
    gh: Gh | None = None,
    hub: MilestoneHub | None = None,
) -> MilestoneClosed:
    parser = arguments(NAME, f"{HELP[0].upper()}{HELP[1:]}, with the workflow's own token.")
    parser.add_argument("--lane", required=True, choices=[ln.value for ln in Lane])
    parser.add_argument("--version", required=True, type=Version.parse)
    args = parser.parse_args(argv)
    top = checkout.top(args.repo)
    policy = checkout.required(top)

    def writer() -> MilestoneHub:
        return hub or MilestoneGh(WorkflowWriter(top, NAME, environ=environ, gh=gh))

    rolled = close_milestone(policy, writer, Lane(args.lane), args.version)
    # S-068-6: the land job pushed the tag and published the release; this job fails after them
    problem = f"{args.version.tag} is released; {rolled.failed}" if rolled.failed else ""
    return MilestoneClosed(NAME, "\n".join(line for line in (rolled.said, problem) if line), bool(rolled.failed))
