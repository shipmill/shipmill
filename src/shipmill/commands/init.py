"""`shipmill init` (specs 013, 015, 032, 040, 054, 121, 175): the starting config with the release workflow, or
one of the workflows that call shipmill's, written into the checkout with nothing committed"""

import argparse
import datetime as dt
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path

from shipmill import cli_command, ops
from shipmill.commands import arguments
from shipmill.domain.release.caller import CALLER, DOWNSTREAM_CALLER, ENVIRONMENT, OPERATE_CALLER
from shipmill.domain.release.land_job import LOCAL_LAND, REFRESH
from shipmill.domain.release.version import Version
from shipmill.host import checkout, land_job, repo_facts
from shipmill.host.tree import WorkingTree
from shipmill.ops import repo_init
from shipmill.policy import requires
from shipmill.policy.callers import RunsOn
from shipmill.policy.table import CONFIG_PATH

NAME = "init"
HELP = f"write {CONFIG_PATH} and {CALLER}, or one workflow that calls shipmill's"


@dataclass(frozen=True, slots=True)
class Initialized(ops.Result):
    """`written`: the files, each by its path from the checkout's top. `left`: the local land job, where the
    release workflow it wrote no longer calls it. `next` and `later`: what is left to a person"""

    written: tuple[str, ...]
    left: str | None
    environment: str | None  # the one the land job names, under --land-as-app
    next: str
    later: str | None


def today() -> dt.date:
    return dt.datetime.now(dt.UTC).date()


def _refuse_beside(message: str, others: Sequence[tuple[str, bool]]) -> None:
    for flag, given in others:
        if given:
            raise ops.refuse(ops.Code.BAD_ARGUMENTS, f"{message}; drop {flag}")


def _answer(wrote: repo_init.Written, then: str, later: str | None = None) -> Initialized:
    return Initialized(
        NAME,
        written=tuple(path.as_posix() for path in wrote.paths),
        left=LOCAL_LAND.as_posix() if wrote.unused_local_land else None,
        environment=wrote.environment,
        next=then,
        later=later,
    )


def started(top: Path, args: argparse.Namespace, runs_on: RunsOn | None, day: dt.date, running: Version) -> Initialized:
    wrote = repo_init.start(
        WorkingTree(top),
        repo_facts.detect(top),
        args.ci,
        day,
        running=running,
        force=args.force,
        fragments=not args.no_fragments,
        runs_on=runs_on,
        land_as_app=args.land_as_app,
    )
    return _answer(wrote, f"review the policy, then run `{cli_command()} doctor`")


def caller(top: Path, args: argparse.Namespace, runs_on: RunsOn | None, day: dt.date, running: Version) -> Initialized:
    others = (("--operate", args.operate), ("--no-fragments", args.no_fragments))
    _refuse_beside(f"--caller writes only {CALLER}, from the existing policy", others)
    wrote = repo_init.write_caller(
        WorkingTree(top),
        checkout.required(top),
        args.ci,
        day,
        running=running,
        local_land=land_job.text,
        force=args.force,
        runs_on=runs_on,
        land_as_app=args.land_as_app,
        repo=checkout.origin(top) if args.land_as_app else None,  # the owner the opt-in needs (#1967)
    )
    if wrote.environment is None:
        return _answer(wrote, f"run `{cli_command()} doctor`")
    then = (
        f"create the {wrote.environment} environment, limited to the default branch, with the App's"
        f" private key as its SHIPMILL_LAND_KEY secret, then run `{cli_command()} doctor`"
    )
    refresh = f"a later shipmill release may ask to refresh {LOCAL_LAND.name} with `{cli_command()} {REFRESH}`"
    return _answer(wrote, then, refresh if LOCAL_LAND in wrote.paths else None)


def operate(top: Path, args: argparse.Namespace, runs_on: RunsOn | None, running: Version) -> Initialized:
    _refuse_beside(
        f"--land-as-app sets {CALLER}'s land job; --operate leaves {CALLER} alone",
        (("--land-as-app", args.land_as_app),),
    )
    settings = checkout.required(top)
    wrote = repo_init.write_operate(WorkingTree(top), settings, running=running, force=args.force, runs_on=runs_on)
    return _answer(wrote, f"run `{cli_command()} doctor`")


def downstream(top: Path, args: argparse.Namespace, running: Version) -> Initialized:
    others = (
        ("--caller", args.caller),
        ("--operate", args.operate),
        ("--no-fragments", args.no_fragments),
        ("--runs-on", args.runs_on is not None),
        ("--land-as-app", args.land_as_app),
    )
    _refuse_beside(f"--downstream writes only {DOWNSTREAM_CALLER}", others)
    wrote = repo_init.write_downstream(WorkingTree(top), checkout.required(top), running=running, force=args.force)
    return _answer(wrote, f"add the App's key as the SHIPMILL_DOWNSTREAM_KEY secret, then run `{cli_command()} doctor`")


def run(
    argv: Sequence[str], day: Callable[[], dt.date] = today, running: Callable[[], Version] = requires.running
) -> Initialized:
    parser = arguments(
        NAME,
        f"Write {CONFIG_PATH} and {CALLER} from what the repository has, or one workflow that calls shipmill's."
        " Nothing is committed.",
    )
    parser.add_argument("--ci", default="ci.yml", help="the CI workflow a release commit must pass (default: ci.yml)")
    parser.add_argument("--force", action="store_true", help="overwrite existing files")
    parser.add_argument(
        "--no-fragments",
        action="store_true",
        help="leave [changelog] fragments unset and write no changelog.d/README.md: each PR edits the CHANGELOG",
    )
    parser.add_argument(
        "--operate",
        action="store_true",
        help=f"write {OPERATE_CALLER}, which runs shipmill operate every 10 minutes, and add to the policy's"
        " [autonomy] rollback and each deploy.<env> it doesn't set, at their defaults",
    )
    parser.add_argument(
        "--downstream",
        action="store_true",
        help=f"write only {DOWNSTREAM_CALLER}, which runs the [downstream] repositories' tests on each pull request",
    )
    parser.add_argument(
        "--caller",
        action="store_true",
        help=f"write only {CALLER}, from the existing {CONFIG_PATH}: its schedule follows the policy's triggers",
    )
    parser.add_argument(
        "--land-as-app",
        action="store_true",
        help=f"set land-environment on {CALLER}'s land job, the name it has already or {ENVIRONMENT}, so land"
        " pushes the protected branches as the App in [release] app_id, else [agents] app_id, with the"
        " environment's SHIPMILL_LAND_KEY; needs one of the two. A"
        f" repository whose owner isn't shipmill gets the local land job, {LOCAL_LAND}, which its land job calls",
    )
    parser.add_argument(
        "--runs-on",
        metavar="RUNNER",
        help=f"the runner shipmill's release jobs run on, written into {CALLER} (with --operate, the operate"
        f" job's, written into {OPERATE_CALLER}): a label, such as self-hosted, or a JSON list of labels,"
        ' such as \'["self-hosted", "linux"]\' (default: ubuntu-latest)',
    )
    args = parser.parse_args(argv)
    # checked before any write, on every path (spec 015)
    runs_on = None if args.runs_on is None else RunsOn.parse(args.runs_on)
    top = checkout.top(args.repo)
    if args.downstream:
        return downstream(top, args, running())
    if args.caller:
        return caller(top, args, runs_on, day(), running())
    if args.operate:
        return operate(top, args, runs_on, running())
    return started(top, args, runs_on, day(), running())
