"""`shipmill script chains path` (spec 086, S-171-21): a milestone's path to release, its open issues and every
open item they wait on, what waits on the maintainer first. It writes nothing"""

import datetime as dt
from collections.abc import Sequence
from dataclasses import dataclass

from shipmill import ops
from shipmill.commands import arguments
from shipmill.commands._script_chains.options import add_trust, repo_name
from shipmill.domain.items.chain import ChainScope, PathRow, path_rows
from shipmill.forge.chain_reads import GH, ChainGh, milestone_issues, walked

NAME = "script chains path"
HELP = "a milestone's open issues and what they wait on, the maintainer's first"


@dataclass(frozen=True, slots=True)
class MilestonePath(ops.Result):
    """The path's items, none for a milestone with nothing open; `notes` say what GitHub refused to give"""

    milestone: str
    rows: tuple[PathRow, ...]
    notes: tuple[str, ...]


def read(scope: ChainScope, milestone: str, gh: ChainGh = GH, now: dt.datetime | None = None) -> MilestonePath:
    """The path of the milestone in the scope's one repo, its idle days counted to now"""
    (repo,) = scope.repos
    starts = milestone_issues(gh.graphql, repo, milestone)
    found = walked(scope, starts, gh, now or dt.datetime.now(dt.UTC))
    return MilestonePath(NAME, milestone, path_rows(starts, found.rows, found.items), found.notes)


def run(argv: Sequence[str], gh: ChainGh = GH, now: dt.datetime | None = None) -> MilestonePath:
    parser = arguments(NAME, f"Print {HELP}.", checkout=False)
    parser.add_argument(
        "--repo", action="append", required=True, type=repo_name, metavar="OWNER/NAME", help="the milestone's repo"
    )
    parser.add_argument("--milestone", required=True, metavar="TITLE", help="the open milestone's exact title")
    add_trust(parser)
    args = parser.parse_args(argv)
    if len(args.repo) != 1:
        parser.error("takes exactly one --repo OWNER/NAME")
    return read(ChainScope((), tuple(args.repo), args.trusted_only, args.bot_login), args.milestone, gh, now)
