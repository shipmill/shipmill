"""The files `init` writes into a checkout, nothing committed (specs 013, 015, 032, 040, 054, 121): the starting
config with the release workflow, or one calling workflow from the config that is there. A file already
there is refused without force, before any file is written"""

import datetime as dt
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path

from shipmill import cli_command, policy
from shipmill.domain.errors import ShipmillError
from shipmill.domain.release.caller import CALLER, DOWNSTREAM_CALLER, ENVIRONMENT, OPERATE_CALLER, other_owner
from shipmill.domain.release.caller import land_environment as named_environment
from shipmill.domain.release.land_job import LOCAL_LAND
from shipmill.domain.release.version import Version
from shipmill.ops.upgrade_apply import Tree
from shipmill.policy.callers import Detected, RunsOn, caller_text, downstream_caller_text, operate_caller_text
from shipmill.policy.starting_config import policy_text, with_operate_autonomy
from shipmill.policy.table import CONFIG_PATH
from shipmill.policy.ticks import needed
from shipmill.policy.upgrade_catalogue import FRAGMENTS, fragments_readme_text


@dataclass(frozen=True, slots=True, kw_only=True)
class Written:
    """What `init` wrote; unused_local_land: the checkout holds the local land job, which the release
    workflow it wrote doesn't call (S-121-6); environment: the one its land job names, None without
    --land-as-app"""

    paths: tuple[Path, ...]
    unused_local_land: bool = False
    environment: str | None = None


def _refuse_present(tree: Tree, paths: tuple[Path, ...], force: bool) -> None:
    present = [] if force else [path for path in paths if tree.read(path) is not None]
    if present:
        names = ", ".join(str(path) for path in present)
        raise ShipmillError(f"{names} {'exists' if len(present) == 1 else 'exist'}; pass --force to overwrite")


def _write(tree: Tree, files: Mapping[Path, str]) -> tuple[Path, ...]:
    for path, text in files.items():
        tree.write(path, text.encode("utf-8"))
    return tuple(files)


def start(
    tree: Tree,
    found: Detected,
    ci: str,
    today: dt.date,
    *,
    running: Version,
    force: bool = False,
    fragments: bool = True,
    runs_on: RunsOn | None = None,
    land_as_app: bool = False,
) -> Written:
    """The starting config and the release workflow, and with fragments the fragments folder's README.md
    (spec 013), where a README.md already there is kept. The workflow's schedule is the one the written
    config needs from today (spec 015). land_as_app is refused: the config written names no App to land as
    (spec 054)"""
    config = policy_text(found, fragments)
    settings = policy.load(config)
    environment = land_as(settings, land_as_app, "the policy init writes")
    caller = caller_text(found, ci, runs_on, needed(settings, today), environment, running=running)
    files = {CONFIG_PATH: config, CALLER: caller}
    _refuse_present(tree, tuple(files), force)
    readme = Path(FRAGMENTS) / "README.md"
    if fragments and tree.read(readme) is None:
        files[readme] = fragments_readme_text(found.style)
    return Written(paths=_write(tree, files), environment=environment)


def land_as(settings: policy.Settings, land_as_app: bool, which: str, caller: str = "") -> str | None:
    """The environment the caller's land job names under `--land-as-app`, None without it: the
    one the release workflow there, caller, names already (S-172-8), else shipmill-land. The
    opt-in needs an App to land as, in [release] app_id or [agents] app_id, one of which
    `which` policy must set (spec 054, S-172-7)"""
    if not land_as_app:
        return None
    if settings.land_app_id is None:
        raise ShipmillError(
            f"--land-as-app lands as the App in [release] app_id, else [agents] app_id, but {which} sets no"
            f" [agents] app_id and no [release] app_id; set one in {CONFIG_PATH}, then run"
            f" `{cli_command()} init --caller --land-as-app --force`. Nothing was written"
        )
    return named_environment(caller) or ENVIRONMENT


def write_caller(
    tree: Tree,
    settings: policy.Settings,
    ci: str,
    today: dt.date,
    *,
    running: Version,
    local_land: Callable[[], str],
    force: bool = False,
    runs_on: RunsOn | None = None,
    land_as_app: bool = False,
    repo: str | None = None,
) -> Written:
    """The release workflow alone, from the config that is there, so its schedule follows an edited one
    (spec 015). repo: origin's owner/name; under land_as_app, one whose owner isn't shipmill gets the local
    land job too, whose text local_land gives and which its land job calls (spec 121)"""
    there = tree.read(CALLER)
    environment = land_as(
        settings, land_as_app, str(CONFIG_PATH), "" if there is None else there.decode("utf-8", "replace")
    )
    local = environment is not None and other_owner(repo) is not None
    found = Detected(settings.name, settings.branch, settings.style, settings.version_files)
    ticks = needed(settings, today)
    files = {CALLER: caller_text(found, ci, runs_on, ticks, environment, local_land=local, running=running)}
    if local:
        files[LOCAL_LAND] = local_land()
    _refuse_present(tree, tuple(files), force)
    unused = not local and tree.read(LOCAL_LAND) is not None
    return Written(paths=_write(tree, files), unused_local_land=unused, environment=environment)


def write_operate(
    tree: Tree,
    settings: policy.Settings,
    *,
    running: Version,
    force: bool = False,
    runs_on: RunsOn | None = None,
) -> Written:
    """The operate caller, for a repository whose environments use from or health, and in the config's
    [autonomy] each operate stage it doesn't set, at its default: rollback, and deploy.<env> for each
    environment (S-040-16); the rest of the config stays byte for byte. The job gets contents: write only
    where a push environment sets health, the grant doctor's operate row asks for (#2323); runs_on: the
    caller passes it as operate.yml's runner (#2275)"""
    _refuse_present(tree, (OPERATE_CALLER,), force)
    data = tree.read(CONFIG_PATH)
    if data is None:
        raise ShipmillError(f"no {CONFIG_PATH} in this checkout")
    text = data.decode("utf-8")
    edited = with_operate_autonomy(text, sorted(settings.environments))
    files = {OPERATE_CALLER: operate_caller_text(settings.push_health, runs_on, running)}
    if edited != text:
        files[CONFIG_PATH] = edited
    return Written(paths=_write(tree, files))


def write_downstream(tree: Tree, settings: policy.Settings, *, running: Version, force: bool = False) -> Written:
    """The downstream caller alone (spec 032), for a config that has [downstream]"""
    if settings.downstream is None:
        raise ShipmillError(
            f"{CONFIG_PATH} has no [downstream] section naming the repositories to test; add it before"
            f" writing {DOWNSTREAM_CALLER}"
        )
    _refuse_present(tree, (DOWNSTREAM_CALLER,), force)
    return Written(paths=_write(tree, {DOWNSTREAM_CALLER: downstream_caller_text(running)}))
