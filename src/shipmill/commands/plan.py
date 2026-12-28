"""`shipmill plan`: whether a lane releases now, for `prepare.yml` and `state watch`. It writes nothing to GitHub"""

import datetime as dt
import os
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from shipmill import ops
from shipmill.commands import arguments
from shipmill.domain.errors import ShipmillError
from shipmill.domain.release.lane import Lane
from shipmill.domain.release.plan import Actor, Event, Hotfix, moment
from shipmill.forge.release_reads import ReleaseReads
from shipmill.forge.repo_gh import RepoGh
from shipmill.host import checkout, github_output
from shipmill.host.git import Git
from shipmill.host.release_files import ReleaseFiles
from shipmill.reconcile.release_plan import PlanHub, Planner

NAME = "plan"
HELP = "decide whether a lane releases now, the release plan; not a goal's (`goal-plan`, `product plans`)"
ERRORS_AS_LINES = True  # a workflow's log, and state watch reads the last line of stderr


@dataclass(frozen=True, slots=True)
class Planned(ops.Result):
    """`outputs`: the decision as `prepare.yml` reads it, each value a string"""

    outputs: dict[str, str]


def pull_numbers(text: str) -> tuple[int, ...]:
    """--hotfix-prs' numbers"""
    try:
        return tuple(int(p.lstrip("#")) for p in text.replace(",", " ").split())
    except ValueError:
        raise ShipmillError(f"pull request numbers are integers, such as 12,15; got {text!r}") from None


def run(
    argv: Sequence[str],
    environ: Mapping[str, str] = os.environ,
    hub: PlanHub | None = None,
    clock: Callable[[], dt.datetime] = lambda: dt.datetime.now(dt.UTC),
) -> Planned:
    parser = arguments(NAME, "Decide whether a lane releases now. It writes nothing to GitHub.")
    add = parser.add_argument
    add("--event", choices=[e.value for e in Event], help="default: $GITHUB_EVENT_NAME, else manual")
    add("--lane", choices=[ln.value for ln in Lane], help="release this lane by hand")
    add("--dry-run", action="store_true", help="plan as dry-run whatever the policy's mode")
    add("--hotfix-prs", default="", help="hotfix: merged pull requests, such as 12,15")
    add("--hotfix-from", default="", help="hotfix: the stable tag to fix (default: the latest)")
    add("--now", type=moment, help="ISO time with offset (default: now)")
    add(
        "--actor",
        default=environ.get("GITHUB_TRIGGERING_ACTOR", ""),
        help="who started the run; a breaking stable release started by hand needs a person"
        " (default: $GITHUB_TRIGGERING_ACTOR)",
    )
    add("--github-output", type=Path, help="also append the outputs to this file, as key=value lines")
    args = parser.parse_args(argv)
    named = args.event or environ.get("GITHUB_EVENT_NAME") or Event.MANUAL.value
    if named not in {e.value for e in Event}:
        raise ShipmillError(f"no plan for the event {named!r}; one of {', '.join(Event)}")
    lane = Lane(args.lane) if args.lane else None
    hotfix = Hotfix(pull_numbers(args.hotfix_prs), args.hotfix_from or None) if lane is Lane.HOTFIX else None
    if hotfix is None and (args.hotfix_prs or args.hotfix_from):
        raise ShipmillError("--hotfix-prs and --hotfix-from go with --lane hotfix")
    actor = Actor(args.actor) if args.actor else None
    top = checkout.top(args.repo)
    policy = checkout.required(top)
    git = Git(top)
    reads = hub or ReleaseReads(RepoGh(top, environ=environ).read)
    planner = Planner(git, ReleaseFiles(git, policy), policy, reads, args.now or clock())
    outputs = planner.plan(Event(named), lane, args.dry_run, hotfix, actor).outputs()
    github_output.append(args.github_output, outputs)
    return Planned(NAME, outputs)
