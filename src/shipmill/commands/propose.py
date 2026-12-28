"""`shipmill propose`: open or update the issue of each release a plan proposed. `prepare.yml` runs it"""

import json
import os
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from shipmill import ops
from shipmill.commands import arguments
from shipmill.domain.errors import ShipmillError
from shipmill.domain.release.plan import Proposal
from shipmill.forge.release_writes import ProposalGh
from shipmill.forge.workflow_writer import WorkflowWriter
from shipmill.forge.writer import Gh
from shipmill.host import checkout
from shipmill.host.git import Git
from shipmill.host.release_files import ReleaseFiles
from shipmill.ops import release_proposal
from shipmill.ops.release_proposal import ProposalHub

NAME = "propose"
HELP = "open or update the issue for each release a plan proposed"
ERRORS_AS_LINES = True  # the workflow's log


@dataclass(frozen=True, slots=True)
class ReleasesProposed(ops.Result):
    """`said`: a line for each proposal's issue, opened, updated or left as it is"""

    said: str


def proposals(text: str) -> tuple[Proposal, ...]:
    """The plan's proposals output"""
    try:
        raw = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ShipmillError(f"--proposals is the plan's proposals output, a JSON list: {exc}") from None
    if not isinstance(raw, list) or not raw:
        raise ShipmillError(f"--proposals is a non-empty JSON list; got {text!r}")
    return tuple(Proposal.from_dict(item) for item in raw)


def run(
    argv: Sequence[str],
    environ: Mapping[str, str] = os.environ,
    gh: Gh | None = None,
    hub: ProposalHub | None = None,
) -> ReleasesProposed:
    parser = arguments(NAME, f"{HELP[0].upper()}{HELP[1:]}, with the workflow's own token.")
    parser.add_argument("--proposals", required=True, type=proposals, help="the plan's proposals output, a JSON list")
    args = parser.parse_args(argv)
    top = checkout.top(args.repo)
    policy = checkout.required(top)
    files = ReleaseFiles(Git(top), policy)
    issues = hub or ProposalGh(WorkflowWriter(top, NAME, environ=environ, gh=gh), policy.changelog)
    done = release_proposal.propose(files, policy, issues, args.proposals)
    said = (f"{d.outcome} #{d.issue}: {d.proposal.lane} {d.proposal.version}, {d.proposal.cause}" for d in done)
    return ReleasesProposed(NAME, "\n".join(said))
