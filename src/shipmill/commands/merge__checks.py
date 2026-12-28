"""`shipmill merge-checks` (spec 080): the status checks a merge to the default branch requires, what each
one's jobs run, and whether any of it proves something. It reads GitHub's rules and writes nothing"""

import shutil
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from functools import partial
from pathlib import Path
from typing import Any

from shipmill import ops
from shipmill.commands import arguments
from shipmill.forge.branch_rules import GhRules
from shipmill.host import checkout, workflow_files
from shipmill.ops import merge_checks
from shipmill.ops.required_contexts import RulesReader
from shipmill.policy.autonomy import Autonomy, Stage, StageKind

NAME = "merge-checks"
HELP = "the checks a merge to the default branch requires and what each proves (spec 080)"


@dataclass(frozen=True, slots=True)
class MergeChecks(ops.Result):
    """The reading judged at `land`: `summary` and its `status`, PASS or WARN, and the checks behind it"""

    branch: str
    land: Autonomy
    status: str
    summary: str
    required: tuple[Mapping[str, Any], ...]
    unrequired: tuple[Mapping[str, Any], ...]  # jobs that run on pull requests and prove something
    unread: tuple[str, ...]


def rules(top: Path) -> RulesReader | None:
    """The branch's rules read with the person's gh; None where it isn't installed"""
    return GhRules(top) if shutil.which("gh") is not None else None


def read(top: Path, land: Autonomy | None, reader: RulesReader | None) -> MergeChecks:
    """Judged at land, else at the configured [autonomy] land, never the hold's"""
    settings = checkout.required(top)
    found = merge_checks.report(
        workflow_files.in_checkout(top),
        partial(workflow_files.package_scripts, top),
        checkout.origin(top),
        settings.branch,
        land or settings.autonomy.configured(Stage(StageKind.LAND)),
        reader,
    )
    status, summary = found.last()
    return MergeChecks(
        NAME,
        branch=found.branch,
        land=found.land,
        status=status,
        summary=summary,
        required=tuple({**merge_checks.check_record(check), "line": check.line()} for check in found.checks),
        unrequired=tuple(merge_checks.unrequired_record(job) for job in found.unrequired),
        unread=found.unread,
    )


def run(argv: Sequence[str], reads: Callable[[Path], RulesReader | None] = rules) -> MergeChecks:
    parser = arguments(NAME, "Print what gates a merge to the default branch, and whether it proves anything.")
    parser.add_argument(
        "--land", metavar="LEVEL", help="judge at this land level: observe, propose or act (default: the config's)"
    )
    args = parser.parse_args(argv)
    land = None if args.land is None else merge_checks.land_level(args.land)
    top = checkout.top(args.repo)
    return read(top, land, reads(top))
