"""`shipmill downstream collect`: read the runs `downstream start` dispatched back into their checks (spec 032).
The reusable `downstream.yml` runs it on the default branch's checkout"""

import datetime as dt
import os
import time
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path

from shipmill.commands import arguments
from shipmill.commands.frame import item_number
from shipmill.domain.errors import ShipmillError
from shipmill.forge.downstream_app import AppRuns
from shipmill.forge.downstream_library import GhLibrary
from shipmill.forge.workflow_writer import WorkflowWriter
from shipmill.forge.writer import AppReach, Gh
from shipmill.host import checkout
from shipmill.ops.downstream_collect import NAME, DownstreamCollected, collect
from shipmill.policy.table import CONFIG_PATH
from shipmill.store.token_files import TokenFiles

HELP = "read each downstream run start dispatched back into its check, once it ends or times out"
ERRORS_AS_LINES = True  # the workflow's log


def run(
    argv: Sequence[str],
    environ: Mapping[str, str] = os.environ,
    reach: AppReach | None = None,
    gh: Gh | None = None,
    clock: Callable[[], dt.datetime] = lambda: dt.datetime.now(dt.UTC),
    sleep: Callable[[float], None] = time.sleep,
) -> DownstreamCollected:
    parser = arguments(NAME, f"{HELP[0].upper()}{HELP[1:]}.")
    add = parser.add_argument
    add("--pr", required=True, type=item_number, help="the library's pull request")
    add("--head", required=True, help="the full head SHA start wrote the checks on")
    add("--app-key", required=True, type=Path, help="the private key of the App in [downstream] app_id")
    args = parser.parse_args(argv)
    top = checkout.top(args.repo)
    config = checkout.required(top).downstream
    if config is None:
        raise ShipmillError(f"{CONFIG_PATH} has no [downstream] section, so no downstream run to collect")
    library = GhLibrary(WorkflowWriter(top, NAME, environ=environ, gh=gh))
    app = reach or AppReach.real(TokenFiles())
    runs = AppRuns(config.app_id, args.app_key, app.signer, app.api, clock)
    return collect(config, library, runs, args.pr, args.head, clock, sleep)
