"""`shipmill goals report` (spec 112): the report per goal of a repo's direction (spec 027), which is
`script retro gather --goals` on one `read`, its GitHub reads the App's when the checkout's config has
one, as a person's other read commands' are"""

import os
import sys
from collections.abc import Callable, Sequence
from dataclasses import dataclass, fields
from pathlib import Path

from shipmill import ops
from shipmill.commands import arguments
from shipmill.commands.script_metrics import Counted
from shipmill.commands.script_retro_gather import Asked, Gathered, Sources
from shipmill.commands.script_retro_gather import read as gather
from shipmill.domain.errors import ShipmillError
from shipmill.domain.grammar import RepoName
from shipmill.forge import gh_call, person_reads
from shipmill.forge.person_reads import PersonReads
from shipmill.host.origin_head import state_folder
from shipmill.policy import goal_report
from shipmill.store.token_files import TokenFiles

NAME = "goals report"
HELP = (
    "the goals' report: each goal's work, its measure's status, and whether it is stalled; the list of goals,"
    " the product's included for a component, is `product show --section goals`"
)


@dataclass(frozen=True, slots=True)
class Goals(Gathered):
    """The retro's report with its `goals`"""

    @classmethod
    def of(cls, found: Gathered) -> Goals:
        return cls(NAME, **{f.name: getattr(found, f.name) for f in fields(found) if f.init and f.name != "command"})


type Settle = Callable[[Path, str], PersonReads]
"""Whose the GitHub reads of a checkout's command are"""


def settle(checkout: Path, repo: str) -> PersonReads:
    return person_reads.settled(checkout, repo, state_folder(checkout), os.environ, Path.home(), TokenFiles())


def read(
    repo: RepoName,
    checkout: Path,
    bots: frozenset[str] = frozenset(),
    settled: Settle = settle,
    sources: Sources | None = None,
) -> Goals:
    """The report, every GitHub read of it run as `settled` says (S-112-17); one line on
    stderr says when they fell back to the host (S-112-20)"""
    reads = settled(checkout.resolve(), repo.value)
    if reads.line is not None:
        print(reads.line, file=sys.stderr)
    asked = Asked(counted=Counted(bots=bots), goals=goal_report.Bounds(), configured=True)
    with gh_call.environment(reads.env):
        return Goals.of(gather(repo, asked, checkout, sources))


def run(argv: Sequence[str]) -> Goals:
    parser = arguments(NAME, f"Print {HELP}.")
    parser.add_argument("reported", metavar="owner/name", help="the GitHub repo")
    parser.add_argument("--checkout", type=Path, help="the repo's checkout (default: --repo's)")
    parser.add_argument("--bot", action="append", default=[], help="a login trusted as shipmill's own writer")
    args = parser.parse_args(argv)
    try:
        repo = RepoName(args.reported)
    except ShipmillError as exc:
        raise ops.refuse(ops.Code.BAD_ARGUMENTS, str(exc)) from exc
    checkout: Path = args.checkout or args.repo
    if not checkout.is_dir():
        parser.error(f"--checkout {checkout} is not a folder")
    return read(repo, checkout, frozenset(args.bot))
