"""`shipmill downstream start`: start the downstream repositories' tests on a pull request (spec 032). The
reusable `downstream.yml` runs it on the default branch's checkout, never the pull request's"""

import datetime as dt
import os
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path

from shipmill import ops
from shipmill.commands import arguments
from shipmill.commands.frame import item_number
from shipmill.domain.errors import ShipmillError
from shipmill.forge.downstream_app import AppDispatcher, key_problem
from shipmill.forge.downstream_library import GhLibrary
from shipmill.forge.workflow_writer import WorkflowWriter
from shipmill.forge.writer import AppReach, Gh
from shipmill.host import checkout
from shipmill.ops.downstream_start import NAME, DownstreamStarted, dispatched_sha, start
from shipmill.policy.table import CONFIG_PATH
from shipmill.store.token_files import TokenFiles

HELP = "write a check per downstream on the pull request's head and dispatch each one's workflow"
ERRORS_AS_LINES = True  # the workflow's log


def run(
    argv: Sequence[str],
    environ: Mapping[str, str] = os.environ,
    reach: AppReach | None = None,
    gh: Gh | None = None,
    clock: Callable[[], dt.datetime] = lambda: dt.datetime.now(dt.UTC),
) -> DownstreamStarted:
    parser = arguments(NAME, f"{HELP[0].upper()}{HELP[1:]}.")
    add = parser.add_argument
    add("--pr", required=True, type=item_number, help="the library's pull request")
    add("--app-key", required=True, type=Path, help="the private key of the App in [downstream] app_id")
    add(
        "--actor",
        help="who started a workflow_dispatch run ($GITHUB_TRIGGERING_ACTOR); omitted on pull_request_target",
    )
    add("--sha", help="with --actor: the full head SHA the person read; start refuses any other head with exit 1")
    args = parser.parse_args(argv)
    actor: str | None = args.actor
    if actor is not None and not actor.strip():
        raise ops.refuse(
            ops.Code.BAD_ARGUMENTS, "--actor names who started the run; omit it on pull_request_target", rule="S-032-19"
        )
    # a person's start is pinned to the head they read (S-032-19); pull_request_target needs none
    pinned = dispatched_sha(args.sha) if actor is not None or args.sha is not None else None
    top = checkout.top(args.repo)
    config = checkout.required(top).downstream
    if config is None:
        raise ShipmillError(f"{CONFIG_PATH} has no [downstream] section, so no downstream repository to test")
    writer = WorkflowWriter(top, NAME, environ=environ, gh=gh)
    app = reach or AppReach.real(TokenFiles())
    dispatcher = AppDispatcher(config.app_id, args.app_key, app.signer, app.api, clock)
    key = key_problem(config.app_id, args.app_key, app.signer, app.api, clock)
    return start(config, GhLibrary(writer), dispatcher, key, args.pr, actor, writer.repo, clock, pinned)
