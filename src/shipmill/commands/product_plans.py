"""`shipmill product plans` (spec 112): where the plans and the goals of a repo's direction stand, which is
`state intake --plans --goals` on one `read`, its GitHub reads the App's when the checkout's config has
one, as a person's other read commands' are. A plan's answer relayed for the maintainer counts for
nothing here, as no role is given; `state intake --role` takes one"""

import datetime as dt
import os
import sys
from collections.abc import Callable, Sequence
from dataclasses import dataclass, fields
from pathlib import Path

from shipmill import ops, policy
from shipmill.commands import arguments
from shipmill.commands.state_intake import Asked, Intake, Sources
from shipmill.commands.state_intake import read as intake
from shipmill.domain.errors import ShipmillError
from shipmill.domain.grammar import RepoName
from shipmill.forge import gh_call, person_reads
from shipmill.forge.person_reads import PersonReads
from shipmill.host import checkout
from shipmill.host.origin_head import state_folder
from shipmill.store.token_files import TokenFiles

NAME = "product plans"
HELP = (
    "the rows of the goals' plans and states, with the repo's opportunities; not a release's plan (`plan`) nor a plan's"
    " answer (`goal-plan`)"
)


@dataclass(frozen=True, slots=True)
class Plans(Intake):
    """The intake read with its `plans`, `goals` and `reports`"""

    @classmethod
    def of(cls, found: Intake) -> Plans:
        return cls(NAME, **{f.name: getattr(found, f.name) for f in fields(found) if f.init and f.name != "command"})


type Settle = Callable[[Path, str], PersonReads]
"""Whose the GitHub reads of a checkout's command are"""


def settle(root: Path, repo: str) -> PersonReads:
    return person_reads.settled(root, repo, state_folder(root), os.environ, Path.home(), TokenFiles())


def read(
    asked: Asked,
    root: Path,
    now: dt.datetime,
    settings: policy.Settings | None,
    settled: Settle = settle,
    sources: Sources | None = None,
) -> Plans:
    """The plans, every GitHub read of them run as `settled` says (S-112-17); one line on
    stderr says when they fell back to the host (S-112-20)"""
    reads = settled(root.resolve(), asked.repo)
    if reads.line is not None:
        print(reads.line, file=sys.stderr)
    with gh_call.environment(reads.env):
        return Plans.of(intake(asked, root, now, settings, sources))


def run(
    argv: Sequence[str],
    now: dt.datetime | None = None,
    settled: Settle = settle,
    sources: Sources | None = None,
) -> Plans:
    parser = arguments(NAME, f"Print {HELP}. Exit 1 when a row needs action.")
    parser.add_argument("planned", metavar="owner/name", help="the GitHub repo")
    parser.add_argument("--checkout", type=Path, help="the repo's checkout (default: --repo's)")
    parser.add_argument("--bot-login", help="the login shipmill's sessions write as (<slug>[bot])")
    parser.add_argument("--wip", type=int, help="no-work plans wait while N issues are in progress")
    args = parser.parse_args(argv)
    try:
        repo = RepoName(args.planned)
    except ShipmillError as exc:
        raise ops.refuse(ops.Code.BAD_ARGUMENTS, str(exc)) from exc
    given: Path = args.checkout or args.repo
    if not given.is_dir():
        parser.error(f"--checkout {given} is not a folder")
    root = checkout.top(given)
    if args.wip is not None and args.wip < 1:
        parser.error("--wip must be at least 1")
    if args.bot_login is not None and not args.bot_login.strip():
        parser.error("--bot-login must not be empty")
    asked = Asked(repo.value, bot_login=args.bot_login, plans=True, goals=True, wip=args.wip)
    return read(asked, root, now or dt.datetime.now(dt.UTC), checkout.landed_settings(root), settled, sources)
