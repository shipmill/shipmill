"""`shipmill close-proposal`: close the lane's proposal issue once its release landed. `land.yml` runs it"""

import os
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from shipmill import ops
from shipmill.commands import arguments
from shipmill.domain.release.lane import Lane
from shipmill.domain.release.version import Version
from shipmill.forge.release_writes import ProposalGh
from shipmill.forge.workflow_writer import WorkflowWriter
from shipmill.forge.writer import Gh
from shipmill.host import checkout
from shipmill.ops.release_proposal import ProposalHub, close_released, run_url

NAME = "close-proposal"
HELP = "close the lane's proposal issue once land released it"
ERRORS_AS_LINES = True  # the workflow's log


@dataclass(frozen=True, slots=True)
class ProposalClosed(ops.Result):
    """`said`: what became of the proposal"""

    said: str


def run(
    argv: Sequence[str],
    environ: Mapping[str, str] = os.environ,
    gh: Gh | None = None,
    hub: ProposalHub | None = None,
) -> ProposalClosed:
    parser = arguments(NAME, f"{HELP[0].upper()}{HELP[1:]}, with the workflow's own token.")
    parser.add_argument("--lane", required=True, choices=[ln.value for ln in Lane])
    parser.add_argument("--version", required=True, type=Version.parse)
    args = parser.parse_args(argv)
    top = checkout.top(args.repo)
    policy = checkout.required(top)
    issues = hub or ProposalGh(WorkflowWriter(top, NAME, environ=environ, gh=gh), policy.changelog)
    return ProposalClosed(NAME, close_released(policy, issues, Lane(args.lane), args.version, run_url(environ)))
