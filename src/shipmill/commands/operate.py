"""`shipmill operate`: one pass over the environments, or a person's approval of what a pass proposed.
`operate.yml` runs it"""

import datetime as dt
import os
import subprocess
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from shipmill import ops
from shipmill.commands import arguments
from shipmill.domain.release.health import Http
from shipmill.domain.release.plan import moment
from shipmill.forge.health_http import UrllibHttp
from shipmill.forge.operate_gh import DryCalls, OperateGh
from shipmill.forge.repo_gh import RepoGh
from shipmill.forge.workflow_writer import WorkflowWriter
from shipmill.forge.writer import Gh, as_app
from shipmill.host import checkout, github_output
from shipmill.host.git import Git
from shipmill.ops.operate_approve import approve, approve_rollback
from shipmill.ops.operate_hub import OperateHub
from shipmill.reconcile.operate_pass import operate, summary

NAME = "operate"
HELP = "check environment health, promote after the bake, roll back; approve a proposal"
ERRORS_AS_LINES = True  # the workflow's log

PROPOSAL_TOKEN = "SHIPMILL_PROPOSAL_TOKEN"
"""The App's token that opens the deploy proposals, so the maintainer queue trusts them (#1371)"""

DISPATCH_TOKEN = "SHIPMILL_DISPATCH_TOKEN"
"""The App's token that starts every deploy and rollback (#2276). It has its own name, so an operate.yml that
mints a token without `actions: write` never hands operate one it can't dispatch with"""


@dataclass(frozen=True, slots=True)
class Operated(ops.Result):
    """`said`: the pass's report, or what an approval did. `not_started`: GitHub refused a rollback, and
    the last lines of `said` name each refusal (S-125-9, #3797). `failed`: that, or an environment the pass
    couldn't read or stopped on, which the last lines name too (#3798)"""

    said: str
    not_started: bool = False
    failed: bool = False


def run(
    argv: Sequence[str],
    environ: Mapping[str, str] = os.environ,
    gh: Gh | None = None,
    hub: OperateHub | None = None,
    http: Http | None = None,
) -> Operated:
    parser = arguments(
        NAME,
        f"{HELP[0].upper()}{HELP[1:]}. It writes with the workflow's own token, and with the App's where"
        f" {PROPOSAL_TOKEN} or {DISPATCH_TOKEN} is set. --dry-run runs anywhere.",
    )
    parser.add_argument("--dry-run", action="store_true", help="report what it would do; write and start nothing")
    approving = parser.add_mutually_exclusive_group()
    approving.add_argument(
        "--approve", metavar="ENVIRONMENT", help="deploy the tag proposed for this environment, once"
    )
    approving.add_argument(
        "--approve-rollback", metavar="ENVIRONMENT", help="start the rollback an incident proposes for it, once"
    )
    parser.add_argument("--now", type=moment, help="ISO time with offset (default: now)")
    parser.add_argument(
        "--step-summary",
        type=Path,
        default=environ.get("GITHUB_STEP_SUMMARY") or None,
        help="also append the report here (default: $GITHUB_STEP_SUMMARY)",
    )
    args = parser.parse_args(argv)
    top = checkout.top(args.repo)
    policy = checkout.required(top)

    def writes(env: Mapping[str, str]) -> OperateGh:
        return OperateGh(WorkflowWriter(top, NAME, environ=env, gh=gh), policy.changelog)

    def app(name: str) -> OperateGh | None:
        """The hub on the App's token in this variable; None without one, so the workflow's token writes"""
        token = environ.get(name, "")
        return writes(as_app(environ, token)) if token and not args.dry_run else None

    def dry_run_gh(cmd: list[str]) -> subprocess.CompletedProcess[str]:
        assert gh is not None  # RepoGh gets this only when a caller passed gh
        return gh(cmd[1:], environ, None)

    if hub is not None:
        github = hub
    elif args.dry_run:
        github = OperateGh(DryCalls(RepoGh(top, dry_run_gh if gh else None, environ)), policy.changelog)
    else:
        github = writes(environ)
    refused: tuple[str, ...] = ()
    failed: tuple[str, ...] = ()
    if args.approve:
        report = approve(policy, github, args.approve, args.dry_run, app(DISPATCH_TOKEN))
    elif args.approve_rollback:
        report = approve_rollback(policy, github, args.approve_rollback, args.dry_run, app(DISPATCH_TOKEN))
    else:
        now = args.now or dt.datetime.now(dt.UTC)
        done = operate(
            policy, Git(top), github, http or UrllibHttp(), now, args.dry_run, app(PROPOSAL_TOKEN), app(DISPATCH_TOKEN)
        )
        report, refused, failed = summary(done.reports, args.dry_run).rstrip("\n"), done.not_started, done.failed
    github_output.append_summary(args.step_summary, report)
    told = [f"shipmill: {' '.join(why.split())}" for why in (*refused, *failed)]
    return Operated(NAME, "\n".join([report, *told]), bool(refused), bool(refused or failed))
