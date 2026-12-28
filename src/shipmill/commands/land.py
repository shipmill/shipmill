"""`shipmill land`: a release commit that passed CI pushed, tagged, synced into main and published. `land.yml`
runs it"""

import datetime as dt
import os
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from shipmill import ops
from shipmill.commands import arguments
from shipmill.domain.errors import ShipmillError
from shipmill.domain.release.app_push import AppPush
from shipmill.domain.release.lane import Lane
from shipmill.domain.release.version import Version
from shipmill.forge import pypi
from shipmill.forge.land_app import mint_land
from shipmill.forge.land_gh import LandGh
from shipmill.forge.workflow_writer import WorkflowWriter
from shipmill.forge.writer import AppReach, Gh
from shipmill.host import checkout
from shipmill.host.git import Git
from shipmill.host.release_files import ReleaseFiles
from shipmill.ops import release_land
from shipmill.ops.publish_wait import Waiting
from shipmill.ops.release_land import LandHub
from shipmill.policy.settings import Settings
from shipmill.policy.table import CONFIG_PATH
from shipmill.store.token_files import TokenFiles

NAME = "land"
HELP = "push, tag, sync, and publish a release commit that passed CI"
ERRORS_AS_LINES = True  # the workflow's log


@dataclass(frozen=True, slots=True)
class ReleaseLanded(ops.Result):
    """`outputs`: the tag, empty when nothing landed; where the release commit was placed; whether main was
    synced; and what was published, as `land.yml` reads them"""

    outputs: dict[str, Any]


def app_push(policy: Settings, repo: str, key: Path, reach: AppReach | None) -> AppPush:
    """`--app-key`: the App's token for the protected branches' pushes (spec 054), [release] app_id's, else
    [agents] app_id's (spec 172)"""
    app_id = policy.land_app_id
    if app_id is None:  # S-054-4
        raise ShipmillError(
            f"--app-key names an App's key, but {CONFIG_PATH} sets no [release] app_id and no [agents] app_id;"
            " set one there, or drop --app-key; nothing was pushed"
        )
    app = reach or AppReach.real(TokenFiles())
    return mint_land(app_id, repo, key.expanduser(), dt.datetime.now(dt.UTC), app.signer, app.api)


def run(
    argv: Sequence[str],
    environ: Mapping[str, str] = os.environ,
    gh: Gh | None = None,
    hub: LandHub | None = None,
    reach: AppReach | None = None,
    waiting: Waiting | None = None,
) -> ReleaseLanded:
    parser = arguments(NAME, f"{HELP[0].upper()}{HELP[1:]}, with the workflow's own token.")
    add = parser.add_argument
    add("--lane", required=True, choices=[ln.value for ln in Lane])
    add("--version", required=True, type=Version.parse)
    add("--sha", required=True, help="the release commit prepare pushed")
    add("--base", required=True, help="the commit it was made on")
    add("--date", type=dt.date.fromisoformat, help="YYYY-MM-DD (default: today, UTC)")
    add(
        "--app-key",
        type=Path,
        help="the private key of the App in [release] app_id, else [agents] app_id: push the release and"
        " sync commits to their branches as the App, for a protected default branch (spec 054)",
    )
    args = parser.parse_args(argv)
    top = checkout.top(args.repo)
    policy = checkout.required(top)
    # all three before land reads or pushes anything: a job that can't publish, or can't push as the App,
    # pushes nothing (S-054-5)
    writer = WorkflowWriter(top, NAME, environ=environ, gh=gh)
    writer.ready()
    app = None if args.app_key is None else app_push(policy, writer.repo, args.app_key, reach)
    git = Git(top, policy.bot_name, policy.bot_email)
    landed = release_land.land(
        git,
        ReleaseFiles(git, policy),
        policy,
        hub or LandGh(writer, policy.changelog),
        Lane(args.lane),
        args.version,
        args.sha,
        args.base,
        args.date or dt.datetime.now(dt.UTC).date(),
        waiting or Waiting(pypi=pypi.status),
        app,
    )
    outputs = {
        "tag": landed.tag,
        "placed": landed.placed,
        "synced": landed.synced,
        "published": list(landed.published),
    }
    return ReleaseLanded(NAME, outputs)
