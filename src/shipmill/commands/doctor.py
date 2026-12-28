"""`shipmill doctor`: whether a repository is ready for shipmill, a row for each part of its setup, with what to
do about each that isn't.

It reads the checkout's working tree, so it tells what a config not yet committed leaves open, GitHub through the
person's gh and the App's key on this host, and this host: the plugin, the gate's job and its records. It writes
nothing on GitHub, in the checkout or in the gate's state folder (S-175-25).

The config is read as the merge gate reads it (D-234): a key shipmill doesn't read is dropped, and is a FAIL row
of its own, so the other rows still say how the rest of the setup stands"""

import datetime as dt
import os
import shutil
import stat
import sys
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass, replace
from functools import partial
from pathlib import Path
from typing import Any

from shipmill import cli_command, ops
from shipmill.commands import arguments
from shipmill.commands._doctor import (
    agent_rows,
    checkout_rows,
    ci_rows,
    decision_rows,
    downstream_rows,
    environment_rows,
    hook_rows,
    label_rows,
    leak_rows,
    plugin_rows,
    product_rows,
    release_rows,
    session_rows,
)
from shipmill.commands._doctor.reads import Hub
from shipmill.commands._doctor.row import Row, Status, judged
from shipmill.commands._doctor.texts import uncommented
from shipmill.commands.state_watch import Asked
from shipmill.commands.state_watch import read as read_watch
from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.bucket import Bucket
from shipmill.domain.gate.credential import ClaudeAuth, Credential, Token
from shipmill.domain.gate.launchd_job import SANDBOX_FLAG
from shipmill.domain.gate.plugin_install import GateCli
from shipmill.domain.items.label_registry import REGISTRY, Registry
from shipmill.domain.release import deploy_runner, required_check
from shipmill.domain.release.caller import CALLER, land_environment, opts_in_to_bot_land
from shipmill.domain.release.land_job import calls_local_land
from shipmill.domain.release.lane import Lane
from shipmill.domain.release.version import Part, Version
from shipmill.domain.release.work_branch import WORK_PREFIX, blocked
from shipmill.forge import agent_as_person, gh_call
from shipmill.forge.app_api import Api, UrllibApi, utc_now
from shipmill.forge.branch_rules import GhRules
from shipmill.forge.budget import host_budget
from shipmill.forge.doctor_hub import DoctorHub
from shipmill.forge.doctor_probes import AppProbes
from shipmill.forge.downstream_app import app_on_host
from shipmill.forge.downstream_setup import GhReader
from shipmill.forge.plugin_release import Fetch, status_of
from shipmill.forge.plugin_release import pypi as ask_pypi
from shipmill.forge.repo_gh import RepoGh
from shipmill.forge.visibility import HostVisibility, through
from shipmill.host import checkout, disk, fragments, workflow_files
from shipmill.host.app_key import Openssl, Signer
from shipmill.host.claude import credential_id, inspect, preflight_auth
from shipmill.host.claude_session import run_command
from shipmill.host.client_secret import client_secret_file, secret_refused
from shipmill.host.git import Git, state_dir
from shipmill.host.gitleaks import version_on_path
from shipmill.host.hook_test import HookTest, run_hook, self_test
from shipmill.host.land_job import copy_check
from shipmill.host.sandbox import (
    DEFAULT_DOMAINS,
    EXPERIMENTAL,
    WIDENING_FIX,
    Unconfined,
    confinement,
    editable,
    widening,
)
from shipmill.host.session_sandbox import sandbox_where
from shipmill.ops import merge_checks as gating
from shipmill.ops.landing import ROW as LANDING
from shipmill.ops.landing import Branch, Landing, landing_checks
from shipmill.ops.required_contexts import RulesReader
from shipmill.ops.stamp import project_of
from shipmill.policy import direction, requires
from shipmill.policy.agents import AgentsConfig, Mode, ProductConfig, RolesConfig, RolesError
from shipmill.policy.private_file import account_home
from shipmill.policy.refused_key import RefusedKey
from shipmill.policy.release import Mode as Releases
from shipmill.policy.sandbox import SandboxConfig
from shipmill.policy.settings import KEYS, Settings
from shipmill.policy.settings import judged as judged_settings
from shipmill.policy.table import CONFIG_PATH
from shipmill.policy.table import raw as raw_table
from shipmill.policy.upgrade_catalogue import CATALOGUE
from shipmill.store.credential_pauses import load_pause, pauses_dir
from shipmill.store.files import synced
from shipmill.store.gate_job import gate_cli_of
from shipmill.store.gates import for_mode, job_credential
from shipmill.store.launchd_jobs import job_arguments, job_every, read_job
from shipmill.store.launches import RECORD, load_launch
from shipmill.store.person_files import stored_logins
from shipmill.store.preflight_pauses import preflight_pauses
from shipmill.store.verified import VERIFY, load_verified

NAME = "doctor"
HELP = "check that the repository is ready for the bot"
SHADOWED = "SKILL_SHADOWED"  # the watch's row of a skill's shadowing copy
REFUSED = "refused"  # the row of a key shipmill doesn't read (spec 052)
SWITCH_TIMEOUT = 120.0  # seconds the self-test's `claude plugin list --json` gets, so a hung one is an unread test


@dataclass(frozen=True, slots=True)
class Doctor(ops.Result):
    """Whether a row is FAIL, and the rows"""

    failed: bool
    rows: tuple[Row, ...]


@dataclass(frozen=True)
class Reads:
    """What the rows read beside the checkout, each a parameter a test passes (D-208). A read left None checks
    nothing, or gives a row that says it couldn't be read"""

    github: Hub | None = None  # the person's gh; None: gh isn't installed
    plugins: plugin_rows.PluginRows | None = None
    people: agent_rows.PeopleReader | None = None
    repo: str | None = None  # owner/name, from the checkout's origin
    today: dt.date | None = None
    hooks: Callable[[], HookTest] | None = None  # the delivery hooks' self-test (spec 026)
    auth: Callable[[Token | None], ClaudeAuth] | None = None  # whether Claude Code can authenticate (#500)
    downstream: downstream_rows.Reader | None = None
    app: downstream_rows.AppProbe | None = None
    gate_cli: Callable[[], GateCli | None] | None = None  # the version the repo's gate last ran as (S-031-17)
    pypi: Fetch | None = None
    product: product_rows.ProductProbe | None = None
    home_reader: product_rows.HomeReader | None = None  # a component's home, through the person's gh (D-53)
    credential: Callable[[], Credential] | None = None  # the token file the gate would use (spec 035)
    launchd_job: bool = False
    now: dt.datetime | None = None
    home: Path | None = None
    session_app: agent_rows.SessionApp | None = None
    rules: Callable[[], RulesReader | None] | None = None  # answers None without gh
    leaks: leak_rows.LeakProbe | None = None
    identity: agent_rows.IdentityProbe | None = None
    pauses: Path | None = None  # the host's Claude pause records (spec 089); None: $XDG_STATE_HOME's
    sandboxed: bool = False  # the gate runs with --sandbox (spec 087)
    platform: str = sys.platform
    confines: Callable[[], Unconfined | None] | None = None  # whether the host can confine a session (S-087-17)
    launchd_every: int | None = None  # the minutes between the job's ticks, which a claim outlasts (S-102-15)
    registry: Registry | None = None
    mounts: str | None = None  # None: the host's own
    trust: agent_rows.TrustProbe | None = None

    @property
    def user_home(self) -> Path:
        return Path.home() if self.home is None else self.home


# -- the config ---------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Config:
    """The working tree's config: its settings, its tables as written, and why [product] was left out"""

    settings: Settings
    raw: Mapping[str, Any]
    product_refused: ShipmillError | None = None

    def product(self) -> ProductConfig | None:
        if self.product_refused is not None:
            raise self.product_refused
        return self.settings.product


def config_of(root: Path, platform: str) -> Config:
    """The config, read as the merge gate reads it (D-234), every table of it. A [product] table that alone
    can't be read is left out, for a row of its own (S-038-27). A malformed [agents.roles] stops the command, as
    it stops every reader of the config (S-036-2)"""
    path = root / CONFIG_PATH
    if not path.is_file():
        raise ShipmillError(f"no release policy at {path}")
    text, where = path.read_text(encoding="utf-8"), path.name
    raw = raw_table(text, str(path))
    try:
        return Config(judged_settings(text, where, platform, KEYS), raw)
    except ShipmillError as exc:
        agents = raw.get("agents")
        if isinstance(agents, Mapping) and "roles" in agents:
            RolesConfig.parse(agents["roles"])
        if product_rows.PRODUCT not in raw:
            raise
        try:
            tables = [key for key in KEYS if key != product_rows.PRODUCT]
            return Config(judged_settings(text, where, platform, tables), raw, exc)
        except ShipmillError:
            raise exc from None


def refused_row(key: RefusedKey, config: Config, cli: str) -> Row:
    """S-175-24: a key shipmill doesn't read, with the upgrade that takes it out where there is one. A credit
    that merges still go by names the upgrade alone: deleting it by hand would change them (S-051-4)"""
    upgrade = next((u for u in CATALOGUE if _takes_out(u.table, u.removes, u.drops, key)), None)
    agents, credit = config.settings.agents, (key.table, key.key) == ("[agents]", "credit")
    if upgrade is not None and credit and agents is not None and agent_rows.credit_still_names(agents, config.raw):
        fix = (
            f'run `{cli} upgrade --apply {upgrade.id}`, which puts author = "app" in its place;'
            " with the key only deleted, a merge no longer names who decided it"
        )
        return Row(Status.FAIL, REFUSED, replace(key, fix=fix).message)
    named = upgrade is None or str(upgrade.id) in key.message  # min_soak_days' own message names its upgrade
    fix = "" if upgrade is None or named else f"; `{cli} upgrade --apply {upgrade.id}` takes it out"
    return Row(Status.FAIL, REFUSED, f"{key.message}{fix}")


def _takes_out(table: str, removes: str | None, drops: bool, key: RefusedKey) -> bool:
    if drops:
        return (key.table, key.key) == ("top level", table)
    return removes == key.key and ".".join(key.path) == table


# -- the rows that read this host ---------------------------------------------------------------------


def client_secret(app_id: int, home: Path) -> tuple[bool, str]:
    """Whether the App's client secret is ready to refresh a decider's token, and the author
    row's note saying so; its file is stat'ed, never read"""
    path = client_secret_file(app_id, home)
    if not path.exists():
        return False, (
            f"no App client secret at {path}: an expired token is refreshed without it, which GitHub may refuse; "
            "put the App's client secret there with mode 0600"
        )
    refused = secret_refused(path)
    if refused is not None:
        return False, f"{refused}; until then an expired token's write goes as the App"
    return True, f"the App's client secret is at {path} (mode {stat.S_IMODE(path.stat().st_mode):04o})"


def tracked_dotenvs(root: Path) -> list[str]:
    """The `.env` and `.env.*` files in root that git tracks, whose values are no secrets"""
    names = [entry.name for entry in root.iterdir() if entry.name == ".env" or entry.name.startswith(".env.")]
    if not names:
        return []
    out = Git(root).run("ls-files", "-z", "--", *(f":(literal){name}" for name in names))
    return [name for name in out.split("\0") if name]


def merge_check_rows(root: Path, settings: Settings, repo: str | None, reader: RulesReader | None) -> list[Row]:
    """S-080-15: the lines `shipmill merge-checks` prints, judged at the configured [autonomy]
    land, never the hold's, as its rows; reader None: gh isn't installed. The row is never a
    FAIL: a checkout whose workflows or package.json can't be read is a WARN naming the file"""
    try:
        found = gating.report(
            workflow_files.in_checkout(root),
            partial(workflow_files.package_scripts, root),
            repo,
            settings.branch,
            settings.autonomy.land,
            reader,
        )
    except ShipmillError as exc:
        return [Row(Status.WARN, gating.ROW, f"can't read the checks gating a merge: {exc}")]
    return [Row(Status(status), gating.ROW, detail) for status, detail in found.lines()]


def landing_rows(
    root: Path, settings: Settings, caller: str, stable: Sequence[Version], repo: str | None, reader: RulesReader | None
) -> list[Row]:
    """Spec 054's landing row: the default branch, and release/<series> of the newest stable
    tag with a hotfix lane, read for rules that refuse land's push, and the tag rulesets that
    match the next release tag; a failed read is a WARN, never a crash. Before them, the local
    land job's copy when the release workflow calls it (spec 121)"""
    branches = [Branch(settings.branch, release=False)]
    if Lane.HOTFIX in settings.lanes and stable:
        branches.append(Branch(f"release/{max(stable).series}", release=True))
    next_tag = max(stable).bump(Part.PATCH).tag if stable else Version(0, 1, 0).tag
    app_id, agents_app = settings.land_app_id, None if settings.agents is None else settings.agents.app_id
    text = uncommented(caller)
    found = Landing(
        repo,
        settings.branch,
        tuple(branches),
        next_tag,
        land_environment(text),
        app_id,
        opts_in_to_bot_land(text),
        copy_check(root) if calls_local_land(text) else None,
        release_app=settings.release_app_id is not None,
        agents_app=agents_app if agents_app != app_id else None,
    )
    return [Row(Status(status), LANDING, detail) for status, detail in landing_checks(found, reader)]


def sandbox_row(root: Path, declared: SandboxConfig, reads: Reads) -> Row:
    """S-087-18: with headless mode, one sandbox row. WARN while the gate runs without
    --sandbox; FAIL with the tick's text and fix for a host that can't confine (S-087-17) or a
    settings file that would widen the session's sandbox (S-087-13); else PASS with what
    [agents.sandbox] opens, and what its grant table may, and that the flag is experimental (#2082)"""
    name = session_rows.SANDBOX_ROW
    if not reads.sandboxed:
        return Row(Status.WARN, name, session_rows.SANDBOX_OFF)
    unconfined = confinement(reads.platform) if reads.confines is None else reads.confines()
    if unconfined is not None:
        return Row(Status.FAIL, name, f"{unconfined.message}; fix: {unconfined.fix}")
    if reads.repo is None:
        return Row(Status.WARN, name, "can't check the settings files: the checkout's origin names no GitHub repo")
    where = sandbox_where(Git(root), reads.repo, reads.user_home)
    try:
        widened = widening(where.checkout, reads.user_home, editable(where, declared))
    except ShipmillError as exc:
        return Row(Status.FAIL, name, f"{exc}; fix: {exc.fix}")
    if widened is not None:
        return Row(Status.FAIL, name, f"{widened.message}; fix: {WIDENING_FIX}")
    return Row(Status.PASS, name, f"{session_rows.sandbox_summary(declared, len(DEFAULT_DOMAINS))}; {EXPERIMENTAL}")


def host_pause_row(agents: AgentsConfig, token: Token | None, reads: Reads) -> Row:
    """#2492 (D-167): the preflight pauses of the host that hold this gate"""
    try:
        folder = (reads.pauses or pauses_dir(os.environ, reads.user_home)).parent / "host"
        bucket = None if reads.repo is None else Bucket.of_gate(agents.app_id, reads.repo)
    except ShipmillError as exc:
        return Row(Status.FAIL, "host pause", f"{exc}; fix: {exc.fix}")
    return session_rows.host_pause_row(folder, lambda: preflight_pauses(folder, credential_id(token), bucket))


def credential_rows(root: Path, agents: AgentsConfig, reads: Reads) -> Iterator[Row]:
    """The credential a session runs on, whether it authenticates, and the pauses that hold it. A file the gate
    refuses can't be asked about"""
    uses = None if reads.credential is None else for_mode(reads.credential(), agents.mode)  # S-100-18
    if uses is not None:
        try:
            records = None if uses.token is None else _records(root, reads)
        except ShipmillError as exc:  # a relative XDG_STATE_HOME, which the gate refuses too
            yield Row(Status.FAIL, "claude auth", f"{exc}; fix: {exc.fix}")
        else:
            now = reads.now or dt.datetime.now(dt.UTC)
            yield session_rows.token_row(uses, reads.launchd_job, now, credential_id, records)
    if uses is None or uses.refused is None:
        token = None if uses is None else uses.token
        if reads.auth is not None:
            yield session_rows.auth_row(reads.auth(token))
        yield host_pause_row(agents, token, reads)


def _records(root: Path, reads: Reads) -> session_rows.Records:
    """#1725: the pause records, which only a token file's row names"""
    folder, git = reads.pauses or pauses_dir(os.environ, reads.user_home), Git(root)
    record = state_dir(git) / RECORD if git.ok("rev-parse", "--git-dir") else None
    return session_rows.Records(partial(load_pause, folder), lambda: None if record is None else load_launch(record))


# -- the rows, in their order -------------------------------------------------------------------------


def agents_part(root: Path, config: Config, reads: Reads, cli: str) -> Iterator[Row]:
    """The rows of a config with [agents], the first of them the direction its agents work toward"""
    settings, git, home = config.settings, Git(root), reads.user_home
    agents = settings.agents
    assert agents is not None
    repo, app_id = reads.repo, agents.app_id

    def reading() -> direction.DirectionReading:
        return direction.read_own(checkout.working_tree(root), config.product)

    yield agent_rows.direction_row(root, reading, cli)
    yield from agent_rows.goals_rows(reading)
    yield from hook_rows.hook_rows(settings, git, reads.hooks, home)
    scripts = partial(workflow_files.package_scripts, root)
    yield from ci_rows.runner_rows(
        settings, lambda: required_check.reporters(workflow_files.in_checkout(root), scripts)
    )
    yield ci_rows.pr_ci_row(root)
    yield from agent_rows.merge_rows(agents, reads.github)
    if reads.rules is not None:  # spec 080, D-9: what gates a merge, only where agents merge
        yield from merge_check_rows(root, settings, repo, reads.rules())
    if reads.leaks is not None:
        yield from leak_rows.leak_rows(root, reads.leaks, lambda: tracked_dotenvs(root))
    yield agent_rows.credit_row(agents, config.raw)
    yield from _given(agent_rows.headless_wait_row(agents, config.raw))
    yield agent_rows.author_row(agents, lambda app: stored_logins(app, home), lambda app: client_secret(app, home), cli)
    yield agent_rows.identity_row(agents, repo, reads.identity, cli)
    if reads.launchd_every is not None:
        yield from _given(agent_rows.claim_row(agents, reads.launchd_every))
    yield from _given(agent_rows.sessions_row(agents))
    if app_id is not None and repo is not None:
        if reads.session_app is not None:
            yield from agent_rows.optional_permission_rows(reads.session_app, app_id, repo)
        if reads.trust is not None:
            yield from _given(agent_rows.trust_row(app_id, repo, reads.trust))
    yield from credential_rows(root, agents, reads)
    if agents.verify:  # D-9: no list, no row and no read of the gate's state
        yield from session_rows.verify_rows(agents.verify, lambda: load_verified(state_dir(git) / VERIFY))
    if agents.mode is Mode.HEADLESS:  # D-9: no sandbox row without headless mode
        yield sandbox_row(root, agents.sandbox, reads)


def policy_part(root: Path, config: Config, reads: Reads, cli: str) -> Iterator[Row]:
    """The rows of what may be decided, of the labels and issues that carry it, and of pending upgrades"""
    settings, hub, caller = config.settings, reads.github, root / CALLER
    agents = settings.agents
    yield from decision_rows.decision_rows(settings, config.raw, hub, cli)
    if agents is not None:  # D-9: the labels the agents' readers read (spec 126)
        yield from label_rows.blocked_rows(hub, cli)
    yield from label_rows.label_rows(settings, hub, REGISTRY if reads.registry is None else reads.registry, cli)
    yield from label_rows.incident_rows(settings, hub)
    yield from label_rows.legacy_rows(hub)
    yield from _given(decision_rows.veto_lanes_row(settings))
    autonomy, hold = decision_rows.autonomy_rows(settings, hub, caller, cli)
    yield from autonomy
    workflows = partial(workflow_files.in_checkout, root)
    upgrades, proposed = release_rows.upgrade_rows(settings, config.raw, hub, reads.repo, workflows, cli)
    yield from upgrades
    yield from _given(release_rows.land_grant_row(settings, proposed, caller))
    operated = environment_rows.operate_caller(root)
    yield from _given(environment_rows.operate_row(settings, hold, root, operated, cli))


def release_part(root: Path, config: Config, reads: Reads, cli: str) -> Iterator[Row]:
    """The rows of the checkout, and of what a release from it reads and starts"""
    settings, git = config.settings, Git(root)
    yield judged(git.ok("remote", "get-url", "origin"), "remote", "an 'origin' remote to push releases to")
    yield checkout_rows.work_branch_row(git, WORK_PREFIX, blocked)
    if git.ok("rev-parse", "--git-common-dir"):
        mounts = disk.mounts() if reads.mounts is None else reads.mounts
        yield from _given(checkout_rows.cache_row(synced(git.common_dir(), mounts)))
    yield from _given(checkout_rows.default_branch_row(git, settings.set_branch, reads.repo))
    tagged = [tag.version for tag in git.tags()]
    stable = [version for version in tagged if version.is_stable]
    yield from release_rows.tag_rows(settings, stable)
    yield from release_rows.changelog_rows(root, settings, lambda: fragments.in_checkout(root, settings))
    yield from release_rows.version_rows(root, settings, tagged, stable, lambda text: project_of(text)[1])
    caller = root / CALLER
    if not caller.is_file() and settings.mode is Releases.OFF:  # D-9: an agents-only repo cuts no release (#852)
        yield Row(Status.PASS, "workflow", f"{release_rows.RELEASES_OFF}: no {CALLER} needed")
    elif not caller.is_file():
        yield Row(Status.FAIL, "workflow", f"no {CALLER}; `{cli} init` writes one")
    else:
        text = caller.read_text(encoding="utf-8")
        today = reads.today or dt.datetime.now(dt.UTC).date()
        yield from release_rows.workflow_rows(root, settings, text, today, cli)
        if reads.rules is not None and settings.mode is not Releases.OFF:  # spec 054, D-9: only where land pushes
            yield from landing_rows(root, settings, text, stable, reads.repo, reads.rules())
    yield from release_rows.started_rows(root, settings)
    yield from environment_rows.environment_rows(root, settings)
    named = {env.workflow for env in settings.environments.values()}
    for status, detail in deploy_runner.check(workflow_files.in_checkout(root), named):
        yield Row(Status(status), deploy_runner.ROW, detail)


def connected_part(root: Path, config: Config, reads: Reads, cli: str) -> Iterator[Row]:
    """The rows of what the repository is connected to: its downstreams, its product and shipmill itself"""
    settings = config.settings
    app_id = None if settings.agents is None else settings.agents.app_id
    if settings.trends is not None:  # D-9: no trends line without [trends] (spec 078)
        yield Row(Status.PASS, "trends", str(settings.trends))
    if settings.downstream is not None:  # D-9: no downstream line without [downstream]
        yield from downstream_rows.downstream_rows(root, settings.downstream, reads.downstream, reads.app, cli)
    if config.product_refused is not None:
        until = f"fix [product] in {CONFIG_PATH}, which shipmill gate, gh, and app-token refuse until then"
        yield Row(Status.FAIL, product_rows.PRODUCT, f"{config.product_refused}; {until}")
    elif settings.product is not None:  # D-9: no product line without [product]
        yield from product_rows.product_rows(
            settings.product, app_id, reads.repo, reads.product, reads.home_reader, cli
        )
    if reads.plugins is not None:
        gate_cli = None if reads.gate_cli is None else reads.gate_cli()
        fetch = reads.pypi
        served = None if fetch is None else (lambda version: ask_pypi(version, fetch))
        yield from plugin_rows.plugin_rows(reads.plugins, gate_cli, requires.check(config.raw), served)
    if reads.people is not None and app_id is not None:
        yield agent_rows.agent_as_person_row(reads.people, app_id, cli)


def _given(row: Row | None) -> tuple[Row, ...]:
    return () if row is None else (row,)


def rows(root: Path, reads: Reads) -> list[Row]:
    """Every row of the checkout at root, in the order a person reads them. A config that can't be read is the
    one FAIL, beside how current the checkout is"""
    cli = cli_command()
    stale = _given(checkout_rows.checkout_row(Git(root)))  # #1632: before every row read from the working tree
    try:
        config = config_of(root, reads.platform)
    except RolesError:
        raise
    except ShipmillError as exc:
        return [Row(Status.FAIL, "policy", str(exc)), *stale]
    settings = config.settings
    lanes = ", ".join(settings.lanes) or "none"
    found = [Row(Status.PASS, "policy", f"{CONFIG_PATH}, mode {settings.mode}, lanes {lanes}")]
    found += [refused_row(key, config, cli) for key in settings.refused]
    found += stale
    if settings.agents is None:  # S-082-10, D-9: a release-only repo gets the row, as a PASS
        found.append(agent_rows.identity_row(None, reads.repo, reads.identity, cli))
    else:
        found += agents_part(root, config, reads, cli)
    for part in (policy_part, release_part, connected_part):
        found += part(root, config, reads, cli)
    return found


# -- this host ----------------------------------------------------------------------------------------


def installs(repo: str, root: Path, home: Path) -> list[plugin_rows.PluginRow]:
    """This host's shipmill plugin against the latest release, the rows `state watch --host shipmill` reads
    (D-23), without those of a skill's shadowing copy, which `state setup` reports"""
    try:
        found = read_watch(Asked(repo, host="shipmill"), root, dt.datetime.now(dt.UTC), home)
    except (ShipmillError, OSError) as exc:  # OSError: gh or git missing
        raise ShipmillError(f"the watch stopped: {exc}") from None
    return [
        plugin_rows.PluginRow(str(row["state"]), str(row["subject"]), str(row["detail"]))
        for row in found.rows
        if row["state"] != SHADOWED
    ]


def hook_test(root: Path, environ: Mapping[str, str], home: Path) -> HookTest:
    """Spec 026's self-test for a session in root, looking programs up on environ's PATH"""

    def which(name: str) -> str | None:
        return shutil.which(name, path=environ.get("PATH", ""))

    def switched(cmd: list[str], cwd: Path) -> str:
        return run_command(cmd, cwd, timeout=SWITCH_TIMEOUT)

    return self_test(root, switched, run_hook, which, home, environ)


def of_host(
    root: Path,
    key: Path | None,
    sandboxed: bool,
    environ: Mapping[str, str],
    home: Path,
    api: Api | None = None,
    signer: Signer | None = None,
) -> Reads:
    """The reads of this host for the checkout at root: gh's only when it is installed, and the plugin's only
    for a checkout whose origin is on GitHub. key is `--app-key`'s; api and signer stand in for GitHub's REST
    API and openssl"""
    api, signer = api or UrllibApi(), signer or Openssl()
    repo = checkout.origin(root)
    has_gh = shutil.which("gh", path=environ.get("PATH", "")) is not None
    gh = RepoGh(root, environ=environ)
    probes = AppProbes(key, home, signer, api, utc_now)
    job = None if repo is None or sys.platform != "darwin" else read_job(repo, home)
    job_args = None if job is None else job_arguments(job)
    visible = HostVisibility(environ, through(host_budget))

    def login() -> str | None:
        try:
            return gh.login()
        except ShipmillError:  # D-223's row then checks nothing
            return None

    reads = Reads(
        github=DoctorHub(gh) if has_gh else None,
        repo=repo,
        hooks=lambda: hook_test(root, environ, home),
        auth=preflight_auth(environ, shutil.which("claude", path=environ.get("PATH", ""))),
        downstream=GhReader(root) if has_gh else None,
        app=app_on_host(key, home, signer, api, utc_now),
        pypi=status_of,
        product=probes.product,
        home_reader=GhReader(root) if has_gh else None,
        # S-100-18, S-100-23: the job's credential, its key refused unopened without --sandbox;
        # without a repo there is no job, so the repo is never named
        credential=lambda: job_credential(job_args, home, repo or "<owner/repo>", inspect),
        launchd_job=job is not None,
        launchd_every=None if job is None else job_every(job),
        home=home,
        session_app=probes.session_app,
        rules=lambda: GhRules(root) if has_gh else None,
        # S-081-16: the private file's home is the account's, never $HOME, which a session can set
        leaks=leak_rows.LeakProbe(
            account_home(), lambda: version_on_path(environ), lambda: None if repo is None else visible(repo)
        ),
        identity=probes.identity,
        sandboxed=sandboxed or (job_args is not None and SANDBOX_FLAG in job_args),
        trust=probes.trust(login),
    )
    if repo is None:
        return reads
    return replace(
        reads,
        plugins=lambda: installs(repo, root, home),
        people=lambda app_id: agent_as_person.read(repo, gh_call.run, dt.datetime.now(dt.UTC), app_id),
        gate_cli=lambda: gate_cli_of(repo, state_dir(Git(root)), home),
    )


type MakeReads = Callable[[Path, Path | None, bool], Reads]
"""The reads for the checkout's top folder, `--app-key`'s path and `--sandbox`"""


def here(root: Path, key: Path | None, sandboxed: bool) -> Reads:
    return of_host(root, key, sandboxed, os.environ, Path.home())


def read(root: Path, key: Path | None = None, *, sandboxed: bool = False, reads: MakeReads = here) -> Doctor:
    top = checkout.top(root)
    found = rows(top, reads(top, key, sandboxed))
    return Doctor(NAME, any(row.status is Status.FAIL for row in found), tuple(found))


def run(argv: Sequence[str], reads: MakeReads = here) -> Doctor:
    parser = arguments(NAME, "Check that the repository is ready for shipmill. Exit 1 when a row is FAIL.")
    parser.add_argument(
        "--app-key",
        type=Path,
        help="with [downstream]: the App's private key, to check its installation on each downstream"
        " (default: ~/.config/shipmill/app-<app_id>.pem when it exists)",
    )
    parser.add_argument(
        "--sandbox",
        action="store_true",
        help=f"check the sandbox as `{cli_command()} gate --sandbox` runs it, for a gate that isn't this host's"
        " launchd job (a launchd job's --sandbox is read from the job; spec 087)",
    )
    args = parser.parse_args(argv)
    key = None if args.app_key is None else args.app_key.expanduser()
    return read(args.repo, key, sandboxed=args.sandbox, reads=reads)
