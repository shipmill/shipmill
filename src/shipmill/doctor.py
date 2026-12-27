"""Check that a repository is ready for the bot: its policy, CHANGELOG, version files, and the
workflows the bot calls"""

import datetime as dt
import os
import re
import shlex
import shutil
import stat
import subprocess
import sys
import tomllib
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from functools import partial
from pathlib import Path
from typing import Any, Protocol

from shipmill import (
    cli_command,
    config_marks,
    deprecations,
    gh_call,
    label_registry,
    release_marks,
    ticks,
)
from shipmill.agent_as_person import NAME as AGENT_AS_PERSON
from shipmill.agent_as_person import Flagged
from shipmill.agents import MAINTAINER as MAINTAINER_ROLE
from shipmill.agents import (
    AgentsConfig,
    Author,
    Credit,
    MergeMethod,
    ProductConfig,
    RolesError,
    WriteAs,
    identity_choices,
)
from shipmill.agents import Mode as AgentsMode
from shipmill.app import (
    OPTIONAL_PERMISSIONS,
    PRODUCT_PERMISSIONS,
    Api,
    Clock,
    Installation,
    Lacks,
    NotInstalled,
    Signer,
    check_key,
    contents,
    default_key,
    installation,
    jwt,
    mint_tick,
    product_token,
    with_home,
)
from shipmill.app_install import Checked
from shipmill.app_install import check as app_reads
from shipmill.app_login import client_secret_file, secret_refused, stored_logins
from shipmill.autonomy import AGENT_STAGES, HOLD_LABEL, Autonomy, Hold, Stage
from shipmill.config import config_path, policy_branch
from shipmill.config import read as read_config
from shipmill.domain import ShipmillError
from shipmill.domain.gate.credential import (
    KEY_FLAG,
    LIFETIME,
    MAX_AGE,
    SETUP,
    TOKEN_FLAG,
    ClaudeAuth,
    Credential,
    KeySource,
    Token,
)
from shipmill.domain.gate.credential import CredentialKind as Kind
from shipmill.domain.gate.credential_pause import LOGIN as LOGIN_CREDENTIAL
from shipmill.domain.gate.launch import Launch
from shipmill.domain.gate.plugin_install import GateCli, PyPI, publish_fix
from shipmill.domain.gate.session_launch import HEADLESS_TOOLS
from shipmill.domain.gate.verified import Result
from shipmill.domain.gate.verified import fix as verify_fix
from shipmill.domain.gate.watch_plugin import USER_UPDATE
from shipmill.domain.gate.watch_release import PLUGIN
from shipmill.domain.grammar import CREDENTIAL_NAME as NAMED
from shipmill.domain.release import command_kind, deploy_runner, required_check
from shipmill.domain.release.caller import CALLER as CALLER
from shipmill.domain.release.caller import DOWNSTREAM_CALLER as DOWNSTREAM_CALLER
from shipmill.domain.release.caller import OPERATE_CALLER as OPERATE_CALLER
from shipmill.domain.release.caller import land_environment, opts_in_to_bot_land
from shipmill.domain.release.changelog import Changelog
from shipmill.domain.release.downstream import INPUTS, RUN_NAME_RULE, declares_sha
from shipmill.domain.release.fragments import entries
from shipmill.domain.release.workflow_file import SUFFIXES, WORKFLOWS_DIR, events
from shipmill.errors import ReleaseError
from shipmill.forge.downstream_app import Installed, not_installed
from shipmill.forge.downstream_setup import SECRET, Reader, Unreadable
from shipmill.forge.plugin_release import Fetch
from shipmill.forge.plugin_release import pypi as ask_pypi
from shipmill.github import UPGRADE_LABEL, GitHub
from shipmill.github_budget import Bucket
from shipmill.host import fragments, workflow_files
from shipmill.host.checkout import working_tree
from shipmill.host.claude import credential_id
from shipmill.host.git import REMOTE, Git, state_dir
from shipmill.host.hook_test import HookTest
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
from shipmill.label_registry import DECIDED, REGISTRY, ROLE, ConfigKey, Label, Prefix, Registry, Wanted
from shipmill.label_waits import ANY_APP, BLOCKED, TEXT_WAIT
from shipmill.land import BLOCKING_BRANCH, WORK_PREFIX, blocked
from shipmill.land_job import LOCAL_LAND, calls_local_land, copy_check
from shipmill.leaks import PRIVATE_FILE, Private, Visibility, checkout_dotenvs, secrets
from shipmill.model import ItemRef, LabelName, Labels
from shipmill.ops import merge_checks as gating
from shipmill.ops.landing import ROW as LANDING
from shipmill.ops.landing import Branch, Landing, landing_checks
from shipmill.ops.required_contexts import RulesReader
from shipmill.ops.stamp import project_of
from shipmill.policy import BumpFrom, Lane, Mode, Policy, VersionFiles
from shipmill.policy import direction as grammar
from shipmill.policy.decide import PART_ZONES, VETO_HOURS_KEY, DecisionPolicy, Zone, zones
from shipmill.policy.direction import DIRECTION, DirectionReading
from shipmill.policy.downstream import Downstream, DownstreamConfig
from shipmill.policy.sandbox import GrantKind, SandboxConfig, Tunnel
from shipmill.policy.upgrade_catalogue import pending
from shipmill.policy.upgrade_issue import offers
from shipmill.policy.workflows_major import WorkflowsMajor
from shipmill.requires import FILE as CONFIG_FILE
from shipmill.requires import Requires, running
from shipmill.requires import check as check_requires
from shipmill.store.credential_pauses import load_pause, pauses_dir
from shipmill.store.files import synced
from shipmill.store.gates import for_mode
from shipmill.store.launches import RECORD, load_launch
from shipmill.store.preflight_pauses import preflight_pauses
from shipmill.store.verified import VERIFY, load_verified
from shipmill.version import Part, Version

DIRECTION_GUIDE = "https://github.com/shipmill/shipmill/blob/main/docs/direction.md"  # the direction, for people
_BOT_WORKFLOWS = ("prepare.yml", "land.yml")
REFUSED = "refused"  # doctor's row for a key shipmill refuses (spec 052)
RELEASES_OFF = 'releases off (mode = "off")'  # a check's note on what an agents-only repo needs no more (#852, #856)
DECISIONS_SECTION = "decisions"  # the config's [decisions] section, and doctor's block for it (spec 030)
DECIDED_LABEL = DECIDED  # a notify decision's label, as triage_state.py reads it (spec 030)
_BREAKING = "the stable lane can hold a breaking change ([bump] major), which waits for the maintainer"
_LOCAL_USES = re.compile(r"uses:\s*\./\.github/workflows/(?P<file>[\w.-]+\.ya?ml)")


@dataclass(frozen=True, slots=True)
class Check:
    status: str  # PASS, WARN, or FAIL
    name: str
    detail: str


@dataclass(frozen=True, slots=True)
class PluginRow:
    """One of github-ship-watch's SHIPMILL_VERSION or SHIPMILL_OUTDATED rows"""

    state: str
    subject: str
    detail: str


# SHIPMILL_VERSION's latest release and the install a session in the gate's folder loads
LATEST = re.compile(r"^latest (v\d+\.\d+\.\d+);")
SESSION_LOADS = re.compile(r"; a session loads (\w+) (\d+\.\d+\.\d+\S*) \(")
PluginRows = Callable[[], list[PluginRow]]  # the rows, or ReleaseError when they can't be read
PeopleReader = Callable[[int], Flagged]  # spec 012's flagged items for [agents] app_id, or ReleaseError when unread
HookTester = Callable[[], HookTest]  # the delivery hooks' self-test (spec 026)
AppProbe = Callable[[int], Installed | None]  # [downstream] app_id's installation check; None: no key on the host
# [agents] app_id's installation on the repo, read with the App's key; None: no key on the host
SessionApp = Callable[[int, str], Installation | None]
# S-082-10: whether [agents] app_id's token, minted for the repo, reads it; None: no key on the host
IdentityProbe = Callable[[int, str], Checked | None]


@dataclass(frozen=True, slots=True)
class LeakProbe:
    """What the leaks block reads besides the checkout (spec 081): the account's home, where
    the private file is (D-94); gitleaks' version, None when it isn't on PATH; and the repo's
    visibility, None when it can't be read, which the check reads as public"""

    home: Path
    gitleaks: Callable[[], str | None]
    visibility: Callable[[], Visibility | None]


def read_plugin_rows(repo: str, root: Path) -> list[PluginRow]:
    """watch_state.py's shipmill_rows for the checkout (D-23): the same installs, latest
    release (the marketplace entry's ref, spec 031), and fix text as `shipmill status`, read in this process.
    `commands.state_watch` (S-148-7), imported only here, so a command that reads no
    install doesn't import the watch or look for the skills folder"""
    from shipmill.commands import state_watch as watch

    try:
        rows = watch.shipmill_rows(repo, root, host_wide=False)  # the repo's keyed installs (#764)
    except ShipmillError as exc:  # the watch's way to refuse input or report a failed command
        raise ReleaseError(f"watch_state.py stopped: error: {exc}") from None
    except OSError as exc:  # gh or git missing
        raise ReleaseError(str(exc)) from None
    return [PluginRow(r.state, r.subject, r.detail) for r in rows]


def plugin_checks(
    read: PluginRows, gate_cli: GateCli | None = None, bound: Requires | None = None, pypi: Fetch | None = None
) -> list[Check]:
    """The shipmill@shipmill installs on this host that apply to the repo, as `status` reads
    them (spec 031): the user install behind the latest release, and the project- and
    local-scope installs on the host as one PLUGIN_SHADOWING row, are each a WARN with its fix
    (spec 039); the versions row, which names the install a session loads, passes. The gate's own CLI behind the latest
    release is a WARN with its fix (S-031-17), and so is a config whose requires the version
    sessions load doesn't meet (S-031-19). None of them holds the gate, nor does PyPI (D-164):
    pypi asks PyPI for the version sessions load, and a 404 is a WARN with the publish fix
    (#569), as the gate can't re-execute on that version then; None asks nothing. A failed read
    is a WARN, never a crash"""
    try:
        rows = read()
    except ReleaseError as exc:
        return [Check("WARN", "plugin", f"can't read the shipmill plugin's installs: {exc}")]
    checks = []
    latest, loads = None, None
    for row in rows:
        if row.state == "SHIPMILL_VERSION":
            checks.append(Check("PASS", "plugin", row.detail))
            found = LATEST.match(row.detail)
            latest = None if found is None else Version.of_tag(found.group(1))
            loads = SESSION_LOADS.search(row.detail)
        elif row.state in ("SHIPMILL_OUTDATED", "PLUGIN_SHADOWING"):  # S-039-6: a person's fix, a WARN
            checks.append(Check("WARN", "plugin", f"{row.subject} {row.detail}"))
        else:
            raise ReleaseError(f"watch_state.py's shipmill_rows returned a {row.state} row")
    if gate_cli is not None and latest is not None and gate_cli.owes(latest):
        checks.append(Check("WARN", "gate cli", gate_cli.line(latest)))
    if bound is not None and loads is not None and not bound.met(Version.parse(loads.group(2))):
        scope, version = loads.group(1), loads.group(2)
        lower = f"or lower requires in {CONFIG_FILE}"
        if latest is not None and bound.met(latest):
            fix = f"{USER_UPDATE}; {lower}"  # S-039-2: the user install, whatever scope sessions load
        else:
            fix = f"release shipmill {bound.floor[0]}.{bound.floor[1]}.{bound.floor[2]} or later, {lower}"
        detail = (
            f"{CONFIG_FILE} requires shipmill {bound}, but sessions in the gate's folder load {PLUGIN} {version}"
            f" ({scope} scope), whose shipmill commands refuse the config; fix: {fix}"
        )
        checks.append(Check("WARN", "requires", detail))
    if pypi is not None and loads is not None:
        checks.append(pypi_check(ask_pypi(Version.parse(loads.group(2)), pypi)))
    return checks


def pypi_check(answer: PyPI) -> Check:
    """#569, spec 031's "Report, don't pause": a 404 is a WARN with the publish fix, as the gate
    can't re-execute on the version sessions load until PyPI serves it and runs on its own
    (D-164); no answer, or another, is a WARN, as the tick starts the session then"""
    if answer.waits:
        detail = (
            f"plugin {answer.version} isn't on PyPI: {answer.url} answers 404, so the gate can't re-execute on it"
            f" and runs on its own version until PyPI serves it; fix: {publish_fix(answer.version)}"
        )
        return Check("WARN", "pypi", detail)
    if answer.status == 200:
        return Check("PASS", "pypi", f"PyPI serves shipmill {answer.version}, the version sessions load")
    return Check("WARN", "pypi", answer.lines()[0])


def agent_as_person_check(read: PeopleReader, app_id: int) -> Check:
    """S-012-7: a WARN naming the agent-marked items a person wrote, with the fix; a failed
    read is a WARN that says so, never a crash or a silent PASS"""
    try:
        found = read(app_id)
    except ReleaseError as exc:
        return Check("WARN", AGENT_AS_PERSON, f"can't read the last 7 days' issues, pull requests, and comments: {exc}")
    if found.urls:
        return Check("WARN", AGENT_AS_PERSON, found.detail())
    return Check("PASS", AGENT_AS_PERSON, "no agent-marked item of the last 7 days was written by a person")


def doctor(
    root: Path,
    github: GitHub | None = None,
    plugins: PluginRows | None = None,
    people: PeopleReader | None = None,
    repo: str | None = None,
    today: dt.date | None = None,
    hooks: HookTester | None = None,
    auth: Callable[[Token | None], ClaudeAuth] | None = None,
    downstream: Reader | None = None,
    app: AppProbe | None = None,
    gate_cli: Callable[[], GateCli | None] | None = None,
    pypi: Fetch | None = None,
    product: ProductProbe | None = None,
    home_reader: HomeReader | None = None,
    credential: Callable[[], Credential] | None = None,
    launchd_job: bool = False,
    now: dt.datetime | None = None,
    home: Path | None = None,
    session_app: SessionApp | None = None,
    rules: Callable[[], RulesReader | None] | None = None,
    leaks: LeakProbe | None = None,
    identity: IdentityProbe | None = None,
    pauses: Path | None = None,
    sandboxed: bool = False,
    platform: str = sys.platform,
    confines: Callable[[], Unconfined | None] | None = None,
    launchd_every: int | None = None,
    registry: Registry | None = None,
    mounts: str | None = None,
    trust: TrustProbe | None = None,
) -> list[Check]:
    """github reads the open hold and the shipmill-upgrade issues; None (no gh) reports that
    it can't. plugins reads the shipmill plugin's installs on this host; None checks none.
    people reads spec 012's AGENT_AS_PERSON items, only when [agents] app_id is set; None
    checks none. repo, owner/name, links an upgrade's issue; None names it by number. today
    starts the year of window starts the schedule check reads; None takes the UTC date.
    hooks runs the delivery hooks' self-test, only with [agents] (spec 026); None runs none.
    auth asks whether Claude Code can authenticate, only with [agents] (#500); None asks nothing.
    downstream reads the library's secrets and the downstream workflows, only with [downstream]
    (spec 032); None (no gh) reports that it can't. app checks the App's installation on each
    downstream; None, or a probe without the key, warns once that it is unchecked. gate_cli
    reads the version the repo's gate last ran as, with its fix, checked with the plugin
    (S-031-17); None checks none. pypi asks PyPI for the version sessions load, with the
    plugin (#569); None asks nothing. product checks the App on each repo [product] repos
    lists and reads their configs with the product token (spec 038); None, or a probe without
    the key, warns once that they are unchecked. home_reader reads a component's home config
    with the maintainer's gh, only with [product] home (D-53); None (no gh) reports that it
    can't. credential reads the Claude token file the gate would use, only with [agents]
    (spec 035); None reads none and the preflight asks about the login. launchd_job says the
    repo has a launchd job on this host, and now times the token's age. home is the user's
    home, where the hooks block looks for the App's key (spec 033); None takes Path.home().
    session_app reads [agents] app_id's installation on repo for its optional permissions
    (D-77); None, or a probe without the key, checks none. rules builds the reader of the branch
    rules the landing row reads (spec 054), only with a release workflow and releases on, and
    the merge-checks row (spec 080), only with [agents]; None checks neither, and a builder that
    returns None (no gh) reports that it can't read them. leaks
    reads the leak check's private file, secrets, and scanner, only with [agents] (spec 081);
    None checks none. identity reads whether [agents] app_id's token reads repo for the
    identity row, which every repo gets (S-082-10); None, or a probe without the key, leaves
    the App unchecked. pauses is the folder of the host's Claude pause records (spec 089) the
    token row reads, never writes (#1725); None takes $XDG_STATE_HOME's, as the gate does.
    sandboxed says the gate runs with --sandbox (spec 087), for the sandbox row headless mode
    gets; platform is the host's, as the gate reads the config on it, and confines asks whether
    it can confine (S-087-17), None asking it of this host. launchd_every is the minutes the
    repo's launchd job passes the gate as --every (None: no job), which a claim's lease must
    outlast (S-102-15). registry is the label registry the labels block reads (spec 128); None
    takes shipmill's. trust reads, with [agents] app_id, whether the gate's token reads a person's
    permission on repo (D-223); None, or a probe without the key, checks none"""
    checks: list[Check] = []

    def add(ok: bool, name: str, detail: str, warn: bool = False) -> None:
        checks.append(Check("PASS" if ok else ("WARN" if warn else "FAIL"), name, detail))

    # #1632: after the policy row and its refusals (S-052-8), before every other row read from the working tree
    stale = checkout_check(Git(root))
    try:
        found = config_path(root)
        policy, refused = _load(found, platform)
    except RolesError:  # S-036-2: a malformed [agents.roles] exits 2, as every reader of the config does
        raise
    except ReleaseError as exc:
        add(False, "policy", str(exc))
        checks.extend([] if stale is None else [stale])
        return checks
    read = found.relative_to(root)
    add(True, "policy", f"{read}, mode {policy.mode}, lanes {', '.join(policy.lanes) or 'none'}")
    for refusal in policy.refused:  # S-052-8: a FAIL each, after which every other check still runs
        add(False, REFUSED, refusal.message)
    checks.extend([] if stale is None else [stale])
    checks.extend(deprecation_checks(policy, "roadmap"))
    checks.extend(deprecation_checks(policy, "notices"))  # D-69
    raw = read_config(found)
    if policy.agents is not None:
        checks.append(direction_check(root))
        checks.extend(goals_checks(root))
        checks.extend(hooks_checks(policy, Git(root), hooks, Path.home() if home is None else home))
        checks.extend(runner_checks(root, policy))  # #2346: after the hooks block's uv-run line
        checks.append(pr_ci_check(root))  # #2269
        checks.extend(merge_checks(policy.agents, github))
        if rules is not None:  # spec 080, D-9: what gates a merge, only where agents merge
            checks.extend(merge_checks_rows(root, policy, repo, rules()))
        if leaks is not None:
            checks.extend(leaks_checks(root, leaks))
        checks.extend(deprecation_checks(policy, "credit") or [credit_check(policy.agents)])
        checks.extend(deprecation_checks(policy, deprecations.WAITING_ROW))  # D-161: notify, remind_hours
        if (idle := headless_wait_check(policy.agents, raw)) is not None:  # #2487
            checks.append(idle)
        checks.extend(deprecation_checks(policy, deprecations.STATE_LABELS_ROW))  # D-154, S-131-10
        checks.append(author_check(policy.agents, Path.home() if home is None else home))
        checks.append(identity_check(policy.agents, repo, identity))
        if launchd_every is not None and (lease := claim_check(policy.agents, launchd_every)) is not None:
            checks.append(lease)
        if (cap := sessions_check(policy.agents)) is not None:
            checks.append(cap)
        if session_app is not None and policy.agents.app_id is not None and repo is not None:
            checks.extend(optional_permission_checks(session_app, policy.agents.app_id, repo))
        trusts = None
        if trust is not None and policy.agents.app_id is not None and repo is not None:  # D-223
            trusts = trust_check(policy.agents.app_id, repo, trust)
        checks.extend([] if trusts is None else [trusts])
        uses = None if credential is None else for_mode(credential(), policy.agents.mode)  # S-100-18
        if uses is not None:
            folder, record = None, None
            try:
                if uses.token is not None:  # #1725: the pause records only a token file's row names
                    folder = pauses or pauses_dir(os.environ, Path.home() if home is None else home)
                    git = Git(root)
                    record = state_dir(git) / RECORD if git.ok("rev-parse", "--git-dir") else None
            except ReleaseError as exc:  # a relative XDG_STATE_HOME, which the gate refuses too: a row, not an exit
                checks.append(Check("FAIL", "claude auth", f"{exc}; fix: {exc.fix}"))
            else:
                checks.append(token_check(uses, launchd_job, now or dt.datetime.now(dt.UTC), folder, record))
        if auth is not None and (uses is None or uses.refused is None):  # a refused file can't be asked about
            checks.append(auth_check(auth(None if uses is None else uses.token)))
        if uses is None or uses.refused is None:  # #2492: a preflight's pause of the host, read, never written
            user_home = Path.home() if home is None else home
            checks.append(
                host_pause_check(policy.agents, repo, None if uses is None else uses.token, pauses, user_home)
            )
        if policy.agents.verify:  # D-9: no list, no row and no read of the gate's state
            checks.extend(verify_checks(policy.agents.verify, state_dir(Git(root)) / VERIFY))
        if policy.agents.mode is AgentsMode.HEADLESS:  # D-9: no sandbox row without headless mode
            probe = (lambda: confinement(platform)) if confines is None else confines
            user_home = Path.home() if home is None else home
            checks.append(sandbox_check(root, repo, user_home, policy.agents.sandbox, sandboxed, probe))
    else:  # S-082-10, D-9: a release-only repo gets the row, as a PASS
        checks.append(identity_check(None, repo, identity))
    checks.extend(decisions_checks(policy, raw, github))
    if policy.agents is not None:  # D-9: the labels the agents' readers read (spec 126)
        checks.extend(label_wait_checks(github, policy.agents.app_id is not None))
    checks.extend(label_checks(policy, github, REGISTRY if registry is None else registry))  # spec 128
    checks.extend(incident_checks(policy, github))  # spec 160 D3
    checks.extend(legacy_checks(github))  # spec 160 section 4, #3010
    if (veto := veto_lanes_check(policy)) is not None:
        checks.append(veto)
    autonomy, hold = _autonomy(policy, github, root / CALLER)
    checks.extend(autonomy)
    upgrades, proposed = _upgrades(root, policy, raw, github, repo)
    checks.extend(upgrades)
    if (land_grant := _land_grant(policy, proposed, root / CALLER)) is not None:
        checks.append(land_grant)
    if (operated := _operate(policy, hold, root, _operate_caller(root))) is not None:
        checks.append(operated)

    git = Git(root)
    add(git.ok("remote", "get-url", "origin"), "remote", "an 'origin' remote to push releases to")
    checks.append(_work_branch(git))
    if git.ok("rev-parse", "--git-common-dir") and (cache := cache_check(git.common_dir(), mounts)) is not None:
        checks.append(cache)
    if (default_branch := _default_branch(git, policy_branch(root), repo)) is not None:
        checks.append(default_branch)
    tags = git.tags()
    stable = [t.version for t in tags if t.version.is_stable]
    add(
        bool(stable),
        "tags",
        f"latest stable {max(stable).tag}" if stable else "no stable vX.Y.Z tag yet",
        warn=True,
    )
    if policy.bump_config is not None and policy.bump_from is BumpFrom.PATHS and not stable:
        add(False, "bump", "bump from = 'paths' diffs against the last stable tag; tag one first")

    # D-9: releases off may leave out the tables only a release reads (#856)
    if policy.changelog_config is None:
        add(True, "changelog", f"{RELEASES_OFF}: no [changelog]")
    elif policy.fragments is not None and not (root / policy.fragments).is_dir():
        # S-013-2: a policy naming a folder that isn't there is broken, not a check to report
        raise ReleaseError(f"[changelog] fragments names {policy.fragments}, which is not a folder in {root}")
    elif not (path := root / policy.changelog).is_file():
        add(False, "changelog", f"no {policy.changelog}")
    else:
        try:
            changelog = Changelog(path.read_text(encoding="utf-8"), policy.style)
            pieces = fragments.in_checkout(root, policy)
            pending = changelog.pending(entries(pieces))
            unknown = (
                sorted({str(e.heading) for e in pending if e.heading not in policy.bump_headings})
                if policy.bump_config is not None and policy.bump_from is BumpFrom.HEADINGS
                else []
            )
            held = (
                ""
                if policy.fragments is None
                else f" (Unreleased and {len(pieces)} fragment{'' if len(pieces) == 1 else 's'} in {policy.fragments})"
            )
            add(
                not unknown,
                "changelog",
                f"{len(pending)} pending entries{held}"
                + (f"; headings missing from [bump]: {unknown}" if unknown else ""),
            )
            released = changelog.released()
            for fragment in pieces:
                if all(e in released for e in fragment.entries):
                    add(
                        False,
                        "fragments",
                        f"{fragment.path}: a released section holds every entry; delete it: git rm {fragment.path}",
                        warn=True,
                    )
        except ReleaseError as exc:
            add(False, "changelog", str(exc))

    if policy.version_files_config is None:
        add(True, "version", f"{RELEASES_OFF}: no version_files")
    elif policy.version_files is VersionFiles.PYPROJECT:
        try:
            _, version = project_of((root / "pyproject.toml").read_text(encoding="utf-8"))
            tagged = {max(t.version for t in tags), max(stable)} if stable else set()
            add(
                not tagged or version in tagged,
                "version",
                f"pyproject.toml declares {version}; tags: {', '.join(sorted(v.tag for v in tagged)) or 'none'}",
                warn=True,
            )
        except (ReleaseError, OSError) as exc:
            add(False, "version", str(exc))

    pyproject = root / "pyproject.toml"
    if pyproject.is_file():
        try:
            local = _local_sources(pyproject)
            add(
                not local,
                "sources",
                f"[tool.uv.sources] points at a local checkout, which CI and users don't have: {', '.join(local)}"
                if local
                else "no path or editable [tool.uv.sources]",
            )
        except tomllib.TOMLDecodeError as exc:
            add(False, "sources", f"pyproject.toml: {exc}")

    for line in policy.version_lines:
        target = root / line.file
        hits = len(line.pattern.findall(target.read_text(encoding="utf-8"))) if target.is_file() else 0
        add(hits == 1, "version_lines", f"{line.file}: {line.pattern.pattern!r} matches {hits} time(s)")

    caller = root / CALLER
    if not caller.is_file() and policy.mode is Mode.OFF:  # D-9: an agents-only repo cuts no release (#852)
        add(True, "workflow", f"{RELEASES_OFF}: no {CALLER} needed")
    elif not caller.is_file():
        add(False, "workflow", f"no {CALLER}; `{cli_command()} init` writes one")
    else:
        text = caller.read_text(encoding="utf-8")
        # S-121-10: the local land job, .github/workflows/shipmill-land.yml, is a land job too
        calls_copy = calls_local_land(_uncommented(text))
        lands = calls_copy or re.search(r"uses:\s*\S*/\.github/workflows/land\.yml\b", text) is not None
        prepares = re.search(r"uses:\s*\S*/\.github/workflows/prepare\.yml\b", text) is not None
        land_name = f"{LOCAL_LAND.name}, the local land job" if calls_copy else "land.yml"
        add(prepares and lands, "workflow", f"{CALLER} calls prepare.yml and {land_name}")
        checks.append(_schedule(policy, text, today or dt.datetime.now(dt.UTC).date()))
        for m in _LOCAL_USES.finditer(text):
            if m["file"] in _BOT_WORKFLOWS or m["file"] == LOCAL_LAND.name:  # the bot's own, or its local copy
                continue
            ci = root / ".github" / "workflows" / m["file"]
            ok = ci.is_file() and _takes_input(ci.read_text(encoding="utf-8"), "workflow_call", "ref")
            add(ok, "ci", f"{m['file']} runs on workflow_call with a 'ref' input to check out")
        if rules is not None and policy.mode is not Mode.OFF:  # spec 054, D-9: only where land pushes
            checks.extend(_landing(root, policy, text, stable, repo, rules()))
    for rule in policy.lanes.values():
        for key, workflows in (("dispatch", rule.dispatch), ("after_publish", rule.after_publish)):
            for workflow in workflows:
                target = root / ".github" / "workflows" / workflow
                ok = target.is_file() and _takes_input(target.read_text(encoding="utf-8"), "workflow_dispatch", "tag")
                add(ok, key, f"{workflow} ({rule.lane}) runs on workflow_dispatch with a 'tag' input")
    operate_caller = _operate_caller(root)
    for env in policy.environments.values():
        watched = env.source is not None or bool(env.health) or bool(env.probes)  # D-9: only these need operate
        deploy_file = root / ".github" / "workflows" / env.workflow
        if env.push:  # spec 125: its workflow deploys each push, so it takes no tag
            checks.append(_push_deploy(deploy_file, env.name, operate_caller, watched))
        else:
            checks.append(_deploy(deploy_file, env.name, operate_caller, watched))
    named = {env.workflow for env in policy.environments.values()}
    checks.extend(
        Check(status, deploy_runner.ROW, detail)
        for status, detail in deploy_runner.check(workflow_files.in_checkout(root), named)
    )
    if policy.trends is not None:  # D-9: no trends line without [trends] (spec 078)
        add(True, "trends", str(policy.trends))
    if policy.downstream is not None:  # D-9: no downstream line without [downstream]
        checks.extend(downstream_checks(root, policy.downstream, downstream, app))
    if refused is not None:  # S-038-27: a FAIL row, after which every other check still runs
        detail = f"{refused}; fix [product] in {read}, which shipmill gate, gh, and app-token refuse until then"
        checks.append(Check("FAIL", PRODUCT, detail))
    elif policy.product is not None:  # D-9: no product line without [product]
        app_id = None if policy.agents is None else policy.agents.app_id
        checks.extend(product_checks(policy.product, app_id, repo, product, home_reader))
    if plugins is not None:
        checks.extend(plugin_checks(plugins, None if gate_cli is None else gate_cli(), check_requires(raw), pypi))
    if people is not None and policy.agents is not None and policy.agents.app_id is not None:
        checks.append(agent_as_person_check(people, policy.agents.app_id))
    return checks


ITEM_CACHE = "item cache"


def cache_check(common: Path, mounts: str | None = None) -> Check | None:
    """S-158-13: a warning when the clone's git common dir, where the item cache sits, is on a
    network or synced file system, whose locks WAL can't trust; None on a local disk. mounts
    stands in for the host's mount table"""
    why = synced(common, mounts)
    if why is None:
        return None
    return Check(
        "WARN",
        ITEM_CACHE,
        f"{why}: SQLite's WAL locks don't hold there, so the item cache opens with journal_mode=DELETE;"
        " move the clone to a local disk",
    )


def _direction(root: Path) -> DirectionReading:
    """The checkout's own direction, never its product home's (S-071-13)"""
    return grammar.read_own(working_tree(root), lambda: ProductConfig.load(root))


def direction_check(root: Path) -> Check:
    """S-024-5: a repo whose agents implement ([agents]) works toward docs/product.md (D-34), so
    a missing direction, or one `product check` refuses, is a FAIL naming the fix. Only the
    maintainer writes it, so the fix asks them for its content; doctor never writes it"""
    check_command = f"`{cli_command()} product check`"
    if not (root / DIRECTION).is_file():
        detail = (
            f"[agents] is set, so the agents work toward the product's direction, but there is no {DIRECTION}:"
            " ask the maintainer for the mission, users, goals, non-goals, and quality bar and write"
            f" {DIRECTION} as {DIRECTION_GUIDE} describes (the shipmill-setup skill does), then run {check_command}"
        )
        return Check("FAIL", "direction", detail)
    try:
        problems = _direction(root).problems
    except (ReleaseError, OSError) as exc:  # a file that isn't UTF-8 text, or one it can't read
        return Check("FAIL", "direction", f"{exc}: fix it, then run {check_command}")
    if problems:
        more = "" if len(problems) == 1 else f" (and {len(problems) - 1} more)"
        detail = (
            f"{DIRECTION} is not well formed: {problems[0]}{more}; its structure is in {DIRECTION_GUIDE};"
            f" run {check_command} for each line, fix them"
        )
        return Check("FAIL", "direction", detail)
    return Check("PASS", "direction", f"{DIRECTION} is well formed")


GOALS_ROW = "goals"
GOALS_MOVED = (
    "the gate no longer opens Direction proposals or proposes goals' plans (D-165):"
    " github-ship-watch's weekly retro opens each due proposal and has product intake propose each due goal's"
    " plan, so schedule it (`/schedule` a weekly routine running /shipmill:github-ship-watch's Weekly retro);"
    " the gate still takes up the plans' replies"
)


def goals_checks(root: Path) -> list[Check]:
    """D-165 (#2488): a well-formed direction with goals gets a line saying where their
    Direction proposals and plan proposals moved, the weekly retro; none without goals or with a
    direction the direction line already fails"""
    try:
        found = _direction(root).direction
    except ReleaseError, OSError:  # the direction line names the fix
        return []
    if found is None or not found.goals:
        return []
    goals = found.goals
    listed = "1 goal" if len(goals) == 1 else f"{len(goals)} goals"
    return [Check("PASS", GOALS_ROW, f"{listed}; {GOALS_MOVED}")]


def decisions_checks(policy: Policy, raw: Mapping[str, Any], github: GitHub | None) -> list[Check]:
    """S-030-19: the decision policy's block, for a config with [agents]: the veto window and
    one PASS per zone with its level and source; a WARN for each zone [decisions] sets below
    its default, for an unset [agents] app_id (the hooks block's app-writes off: shipmill gh
    refuses a never zone's merge only as the App), and for a repo without the decided label,
    read in one call. Without [agents], one WARN when [decisions] is set, as nothing reads it
    then (D-9: no line otherwise)"""
    section = raw.get(DECISIONS_SECTION)
    agents = policy.agents
    if agents is None:
        if section is None:
            return []
        detail = (
            f"[{DECISIONS_SECTION}] is set, but nothing reads it without [agents]: the levels apply to agent"
            f" sessions only; add [agents] or delete [{DECISIONS_SECTION}]"
        )
        return [Check("WARN", DECISIONS_SECTION, detail)]
    decisions = policy.decisions
    set_hours = isinstance(section, Mapping) and VETO_HOURS_KEY in section
    hours = int(decisions.veto_hours)
    checks = [
        Check(
            "PASS",
            DECISIONS_SECTION,
            f"{VETO_HOURS_KEY} {hours} ({'config' if set_hours else 'default'}):"
            f" the maintainer may veto a notify decision for {hours} hours",
        )
    ]
    lowered = []
    for zone, rule in zones().items():
        level = decisions.level(zone)
        fixed = zone is Zone.DECISION_POLICY  # [decisions] can't set it (D-48)
        source = "fixed" if fixed else "config" if decisions.is_configured(zone) else "default"
        checks.append(Check("PASS", DECISIONS_SECTION, f"{zone} {level} ({source})"))
        if level.below(rule.default):
            lowered.append((zone, level, rule.default))
    for zone, level, default in lowered:
        detail = (
            f'[{DECISIONS_SECTION}] {zone} = "{level}" is below its default {default}, so agents involve you'
            " less there than shipmill ships; delete the key to restore the default"
        )
        checks.append(Check("WARN", DECISIONS_SECTION, detail))
    checks.extend(_part_checks(decisions))
    if agents.app_id is None:
        detail = (
            "no [agents] app_id (hooks: app-writes off), so a never zone holds by the skills and pr_gate.py only:"
            f" `{cli_command()} gh` refuses its merge only as the App (D-40); connect one with shipmill-setup's"
            " step 3 (app-create)"
        )
        checks.append(Check("WARN", DECISIONS_SECTION, detail))
    checks.append(_decided_label(github, agents.app_id is not None))
    return checks


def _part_checks(decisions: DecisionPolicy) -> list[Check]:
    """S-057-11: one PASS per part of a zone, naming its zone, glob, and level, then a WARN for
    each part set below its zone's default, naming both levels; nothing without parts (D-9)"""
    parts = [part for zone in PART_ZONES for part in decisions.parts_of(zone)]
    checks = [
        Check("PASS", DECISIONS_SECTION, f'part [{DECISIONS_SECTION}.paths.{part.zone}] "{part.glob}" {part.level}')
        for part in parts
    ]
    for part in parts:
        default = zones()[part.zone].default
        if part.level.below(default):
            detail = (
                f'[{DECISIONS_SECTION}.paths.{part.zone}] "{part.glob}" = "{part.level}" is below {part.zone}\'s'
                f" default {default}, so agents involve you less on those paths than shipmill ships; delete the"
                " glob to give them the zone's level"
            )
            checks.append(Check("WARN", DECISIONS_SECTION, detail))
    return checks


def veto_lanes_check(policy: Policy) -> Check | None:
    """S-059-11: one gates line for a config that sets [gates] veto_lanes, PASS naming the
    lanes, or WARN without [agents] app_id, since only a member's own decided marker can then
    hold a lane; none for a config that doesn't set it (D-9)"""
    if not policy.veto_lanes:
        return None
    lanes = ", ".join(lane for lane in Lane if lane in policy.veto_lanes)
    if policy.agents is None or policy.agents.app_id is None:
        detail = (
            f"veto_lanes {lanes}, but no [agents] app_id: only an OWNER, MEMBER, or COLLABORATOR's own decided"
            " marker can hold a release, not an agent's; connect an App with shipmill-setup's step 3 (app-create)"
        )
        return Check("WARN", "gates", detail)
    return Check(
        "PASS", "gates", f"veto_lanes {lanes}: a release waits for the veto window of each notify decision it ships"
    )


SANDBOX_ROW = "sandbox"  # doctor's row for a headless gate's sandbox (spec 087)
SANDBOX_OFF = "off: headless sessions run unconfined; pass --sandbox"


def sandbox_check(
    root: Path,
    repo: str | None,
    home: Path,
    declared: SandboxConfig,
    on: bool,
    confines: Callable[[], Unconfined | None],
) -> Check:
    """S-087-18: with headless mode, one sandbox row. WARN while the gate runs without
    --sandbox; FAIL with the tick's text and fix for a host that can't confine (S-087-17) or a
    settings file that would widen the session's sandbox (S-087-13); else PASS with what
    [agents.sandbox] opens, and what its grant table may, and that the flag is experimental (#2082)"""
    if not on:
        return Check("WARN", SANDBOX_ROW, SANDBOX_OFF)
    unconfined = confines()
    if unconfined is not None:
        return Check("FAIL", SANDBOX_ROW, f"{unconfined.message}; fix: {unconfined.fix}")
    if repo is None:
        return Check("WARN", SANDBOX_ROW, "can't check the settings files: the checkout's origin names no GitHub repo")
    where = sandbox_where(Git(root), repo, home)
    try:
        widened = widening(where.checkout, home, editable(where, declared))
    except ReleaseError as exc:
        return Check("FAIL", SANDBOX_ROW, f"{exc}; fix: {exc.fix}")
    if widened is not None:
        return Check("FAIL", SANDBOX_ROW, f"{widened.message}; fix: {WIDENING_FIX}")
    return Check("PASS", SANDBOX_ROW, f"{sandbox_summary(declared)}; {EXPERIMENTAL}")


def sandbox_summary(declared: SandboxConfig) -> str:
    """What a sandboxed session may reach beyond the strict sandbox, and what a grant may add"""
    opened = [
        f"{len(DEFAULT_DOMAINS)} default domains",
        *(str(d) for d in declared.domains),
        f"{len(declared.read)} read and {len(declared.write)} write exceptions",
        f"{len(declared.tunnels)} tunnels",
        f"local ports {'on' if declared.local_ports else 'off'}",
    ]
    return f"on: {', '.join(opened)}; grants: {grant_summary(declared.grant)}"


def grant_summary(grant: SandboxConfig | None) -> str:
    """Each kind [agents.sandbox.grant] declares, with its entries; none without the table"""
    if grant is None:
        return "none"

    def tunnel(t: Tunnel) -> str:
        return f"{t.ssh} {int(t.local)}:{t.remote}"

    entries: dict[GrantKind, list[str]] = {
        GrantKind.DOMAINS: [str(d) for d in grant.domains],
        GrantKind.READ: [str(p) for p in grant.read],
        GrantKind.WRITE: [str(p) for p in grant.write],
        GrantKind.TUNNELS: [tunnel(t) for t in grant.tunnels],
    }
    kinds = []
    for kind in GrantKind:
        if kind is GrantKind.LOCAL_PORTS:
            kinds += [kind.value] if grant.local_ports else []
        elif entries[kind]:
            kinds.append(f"{kind.value} ({', '.join(entries[kind])})")
    return ", ".join(kinds) or "none"


VERIFY_ROW = "verify command"  # doctor's row for each [agents] verify command (spec 064)


def verify_checks(commands: tuple[str, ...], path: Path) -> list[Check]:
    """S-064-9: one row per [agents] verify command from the gate's verify.json: PASS for ok, FAIL
    with the result, its detail, and its fix, and WARN for each command when the file holds no
    result for the current list (none, or one checked for another list); no row without a list
    (D-9). A malformed verify.json is one FAIL naming the file and its fix, as the gate refuses it"""
    if not commands:
        return []
    try:
        found = load_verified(path)
    except ReleaseError as exc:
        return [Check("FAIL", VERIFY_ROW, str(exc))]
    if found is None or tuple(e.command for e in found.entries) != commands:
        later = "not checked yet: the gate checks it before its next headless session"
        return [Check("WARN", VERIFY_ROW, f"{command}: {later}") for command in commands]
    at = found.at.astimezone(dt.UTC).strftime("%Y-%m-%d %H:%M UTC")
    return [
        Check("PASS", VERIFY_ROW, f"{e.command}: ok at {at}")
        if e.result is Result.OK
        else Check("FAIL", VERIFY_ROW, f"{e.command}: {e.result}: {e.detail}; {verify_fix(e)}")
        for e in found.entries
    ]


def label_wait_checks(github: GitHub | None, app: bool = False) -> list[Check]:
    """Spec 126, in one read: the open issues labelled text-wait, each with the items its records of
    a wait name that no relation records (S-160-23: shipmill's own body's `item depends=` pair, the
    App's waits-on comments), in one PASS row, never a warning, as such a record is the wait's
    source where the forge refuses the relation (S-126-15); and a WARN per open item
    labelled blocked, the deprecated reading (D-63), naming the fix (S-126-16). None (no gh)
    checks none, as the hold row already says gh isn't installed; a failed read is a WARN. With
    app ([agents] app_id), whose login doctor doesn't read, a Bot's texts alone are records
    (ANY_APP, D-62); without one, the agent marker decides, as the triage read's"""
    if github is None:
        return []
    try:
        found = github.label_waits(ANY_APP if app else None)
    except ReleaseError as exc:
        return [Check("WARN", TEXT_WAIT, f"can't read the issues labelled {TEXT_WAIT} or {BLOCKED}: {exc}")]
    home = ItemRef(found.repo, 1)
    shown = []
    for wait in sorted(found.waits, key=lambda w: w.number):
        named = [ref.shown(home) for ref in wait.named if ref.key not in wait.recorded]
        shown.append(f"#{wait.number} on {', '.join(named)}" if named else f"#{wait.number} names no item")
    if len(found.waits) < found.waits_total:
        shown.append(f"{found.waits_total - len(found.waits)} more not read")
    checks = [Check("PASS", TEXT_WAIT, "; ".join(shown) if shown else "none")]
    link = f"{cli_command()} link"
    held = [("issue", n) for n in found.blocked_issues] + [("pull request", n) for n in found.blocked_pulls]
    for kind, number in sorted(held, key=lambda h: h[1]):
        detail = (
            f"{kind} #{number} carries the {BLOCKED} label, a deprecated way to mark a hold (D-63, spec 126):"
            f" link the wait with `{link} #{number} --blocked-by <owner/repo#M>`, then remove the label"
        )
        checks.append(Check("WARN", BLOCKED, detail))
    if len(held) < found.blocked_total:
        more = found.blocked_total - len(held)
        checks.append(Check("WARN", BLOCKED, f"{more} more open items carry the {BLOCKED} label, not read"))
    return checks


INCIDENTS_ROW = "incidents"  # doctor's row for an open incident shipmill operate doesn't read (spec 160 D3)


def incident_checks(policy: Policy, github: GitHub | None) -> list[Check]:
    """Spec 160 D3: a WARN per open issue with `[operate] incident_label` whose body opens with
    no `incident` pair, which shipmill operate doesn't read, so it stops neither a second
    incident nor a second rollback: one opened before spec 160 reads so (D-199), and the fix is
    to close it once resolved. Only with [environments], whose incidents operate opens; None (no
    gh) checks none, as the hold row already says gh isn't installed; a failed read is a WARN"""
    if github is None or not policy.environments:
        return []
    label = policy.operate.incident_label
    try:
        found = github.open_labelled_issues(label)
    except ReleaseError as exc:
        return [Check("WARN", INCIDENTS_ROW, f"can't read the open issues labelled {label}: {exc}")]
    return [
        Check(
            "WARN",
            INCIDENTS_ROW,
            f"#{issue.number} is open with the {label} label and no incident pair, so shipmill operate doesn't"
            " read it: it opens another incident, and may roll back again, while this one stands. Close it once"
            " resolved (an incident opened before spec 160 reads so)",
        )
        for issue in sorted(found, key=lambda i: i.number)
        if release_marks.incident(issue.body) is None
    ]


LEGACY_ROW = "legacy issues"  # doctor's row for an open upgrade or permission issue no reader reads (#3010)
# Each label shipmill files a config issue under, the kind of the pair that says what it asks, and
# the reader of that pair (spec 160 section 2)
LEGACY_KINDS = (
    (label_registry.UPGRADE, config_marks.UPGRADE, config_marks.upgrade),
    (label_registry.PERMISSION, config_marks.PERMISSION, config_marks.permission),
)


def legacy_checks(github: GitHub | None) -> list[Check]:
    """Spec 160 section 4, #3010: a WARN per open issue with the `shipmill-upgrade` or
    `shipmill-permission` label whose body opens with no pair of its kind, as the incidents row
    warns of an incident: one filed before spec 160 (or before spec 050's agent marker) reads so,
    since no legacy reader is kept (D-199), so a decline recorded on it may be asked again. The fix
    is to close it; the next run files one in the grammar. None (no gh) checks none; a failed read
    is a WARN"""
    if github is None:
        return []
    checks: list[Check] = []
    for label, kind, read in LEGACY_KINDS:
        try:
            found = github.open_labelled_issues(label)
        except ReleaseError as exc:
            checks.append(Check("WARN", LEGACY_ROW, f"can't read the open issues labelled {label}: {exc}"))
            continue
        checks.extend(
            Check(
                "WARN",
                LEGACY_ROW,
                f"#{issue.number} is open with the {label} label and no {kind} pair, so no reader reads it (a"
                f" {kind} issue filed before spec 160 reads so): a decline recorded on it isn't kept. Close it;"
                " the next run files one shipmill reads",
            )
            for issue in sorted(found, key=lambda i: i.number)
            if read(issue.body) is None
        )
    return checks


LABELS_ROW = "labels"  # doctor's block for the labels the registry wants (spec 128)


def wanted_labels(policy: Policy, registry: Registry = REGISTRY) -> list[tuple[str, Label]]:
    """The labels the registry wants under the config, each by the name the repository holds it
    under, with its record: a config key's by the name the config gives it, and the role: prefix
    as role:maintainer and one per role [agents.roles] defines (spec 036). A label wanted by its
    writer, or never, is none of them"""
    agents = policy.agents
    on = {
        Wanted.ALWAYS: True,
        Wanted.AGENTS: agents is not None,
        Wanted.APP_ID: agents is not None and agents.app_id is not None,
        Wanted.LAND_WINDOW: policy.land_window is not None,
        Wanted.REVERT: policy.autonomy.revert is not Autonomy.OBSERVE,
    }
    configured = {
        ("gates", "blocker_label"): policy.blocker_label,
        ("land.window", "queued_label"): None if policy.land_window is None else policy.land_window.queued_label,
    }
    wanted: list[tuple[str, Label]] = []
    for label in registry:
        if not on.get(label.wanted, False):
            continue
        identity = label.identity
        if isinstance(identity, LabelName):
            wanted.append((identity.value, label))
        elif isinstance(identity, ConfigKey):
            name = configured.get((identity.section, identity.key))
            if name is None and (identity.section, identity.key) not in configured:
                raise ReleaseError(f"no reading of {identity} for the label it names")
            if name is not None:
                wanted.append((name, label))
        elif identity == Prefix(ROLE) and agents is not None:
            roles = dict.fromkeys([MAINTAINER_ROLE, *(role.name.value for role in agents.roles.roles)])
            wanted.extend((f"{identity.value}{role}", label) for role in roles)
        else:
            raise ReleaseError(f"no reading of the {identity} labels a repository wants")
    return wanted


def _described(label: Label, name: str) -> str:
    """The description a record gives the name: a prefix's pattern filled with its role"""
    text = str(label.description)
    return text.replace("{name}", name.split(":", 1)[1]) if isinstance(label.identity, Prefix) else text


def label_checks(policy: Policy, github: GitHub | None, registry: Registry = REGISTRY) -> list[Check]:
    """Spec 128: one read of the repository's labels with their descriptions, and one search of
    the open items per deprecated label. A WARN per label the registry wants under the config
    and the repository lacks, naming the create command with the registry's color and
    description (shipmill gh with [agents] app_id, the person's gh without, D-54); one per label
    whose description is one of its record's former ones, naming the edit command; and one per
    deprecated label open items carry, naming its spec and up to ten of them. decided is the
    decisions block's (S-030-19), so it is never warned here too. Otherwise one PASS. None (no
    gh) checks none, as the hold row already says gh isn't installed; a failed read is a WARN"""
    if github is None:
        return []
    try:
        have = {LabelName(label.name): label for label in github.described_labels()}
    except ReleaseError as exc:
        return [Check("WARN", LABELS_ROW, f"can't read the labels: {exc}")]
    app = policy.agents is not None and policy.agents.app_id is not None
    gh = f"{cli_command()} gh" if app else "gh"
    checks: list[Check] = []
    wanted = [(name, label) for name, label in wanted_labels(policy, registry) if name != DECIDED_LABEL]
    for name, label in wanted:
        if LabelName(name) in have:
            continue
        create = shlex.join(
            [
                *gh.split(),
                "label",
                "create",
                name,
                "--color",
                str(label.color),
                "--description",
                _described(label, name),
            ]
        )
        detail = (
            f"no {name} label, which shipmill reads or writes: create it with `{create}`,"
            " or run shipmill-setup's setup_state.py --fix"
        )
        checks.append(Check("WARN", LABELS_ROW, detail))
    for held in sorted(have.values(), key=lambda h: LabelName(h.name).key):
        record = registry.covering(held.name)
        if record is None or isinstance(record.identity, Prefix):
            continue
        if held.description not in {str(former) for former in record.former}:
            continue
        edit = shlex.join([*gh.split(), "label", "edit", held.name, "--description", str(record.description)])
        detail = (
            f"the {held.name} label's description {held.description!r} is one shipmill wrote before; the registry's"
            f" is {str(record.description)!r}: update it with `{edit}`"
        )
        checks.append(Check("WARN", LABELS_ROW, detail))
    for label in registry:
        if label.deprecated is None:
            continue
        for name in label.names:
            try:
                found = github.open_labelled(name)
            except ReleaseError as exc:
                checks.append(Check("WARN", LABELS_ROW, f"can't read the open items labelled {name}: {exc}"))
                continue
            if not found.total:
                continue
            shown = ", ".join(f"#{n}" for n in found.numbers)
            more = found.total - len(found.numbers)
            detail = (
                f"{found.total} open {'item carries' if found.total == 1 else 'items carry'} the {name} label,"
                " deprecated by spec"
                f" {label.deprecated.spec} (#{label.deprecated.issue}, D-63): {shown}"
                + (f" and {more} more" if more > 0 else "")
            )
            checks.append(Check("WARN", LABELS_ROW, detail))
    if not checks:
        checks.append(Check("PASS", LABELS_ROW, f"all {len(wanted)} wanted labels exist"))
    return checks


def _decided_label(github: GitHub | None, app: bool) -> Check:
    """The decided label a notify decision adds (spec 030); one read of the repo's labels"""
    if github is None:
        return Check("WARN", DECISIONS_SECTION, f"can't read the labels for {DECIDED_LABEL}: gh isn't installed")
    try:
        have = github.label_names()
    except ReleaseError as exc:
        return Check("WARN", DECISIONS_SECTION, f"can't read the labels for {DECIDED_LABEL}: {exc}")
    if DECIDED_LABEL in Labels.of(have):  # spec 151: case-blind, as GitHub compares names
        return Check("PASS", DECISIONS_SECTION, f"the {DECIDED_LABEL} label exists")
    create = f"{cli_command()} gh label create {DECIDED_LABEL}" if app else f"gh label create {DECIDED_LABEL}"
    detail = (
        f"no {DECIDED_LABEL} label, which a notify decision adds with its decided comment: create it with"
        f" `{create}`, or run shipmill-setup's setup_state.py --fix"
    )
    return Check("WARN", DECISIONS_SECTION, detail)


def auth_check(found: ClaudeAuth) -> Check:
    """#500: the gate starts no session while Claude Code can't authenticate here, so that is a
    FAIL with its fix; a WARN when claude isn't on PATH, as nothing here runs a session then"""
    status = "PASS" if found.ok else ("WARN" if found.missing else "FAIL")
    return Check(status, "claude auth", found.line())


def token_check(
    found: Credential, launchd_job: bool, now: dt.datetime, pauses: Path | None = None, record: Path | None = None
) -> Check:
    """Spec 035: the kind the gate's sessions authenticate with, never the token. A file the
    gate refuses is a FAIL with its reason and fix; the login is a WARN on a host with a launchd
    job, where an unattended gate leans on it; a token whose file is older than MAX_AGE is a
    WARN, and one older than LIFETIME a FAIL, as a setup-token token lasts a year. A token
    file's row names its fingerprint, the name of its pause record (spec 089), the date the
    file was written and its expiry; with pauses, the folder of the pause records, whether one
    holds for that fingerprint, and with record, the gate's gate.json, a record that still
    holds for the fingerprint its last launch ran with, which the file no longer holds, as
    stale (#1725). It reads the records and writes none; one it can't read is a FAIL.

    S-100-18: a key file --anthropic-api-key names is a PASS naming it, its fingerprint, and
    with pauses whether a pause record holds for it, or a FAIL with the refusal the gate gives
    (an interactive gate's included, for_mode); never the login's or an age WARN, as a Console
    API key has no setup-token lifetime"""
    path = found.source.path
    if isinstance(found.source, KeySource):
        return key_check(found, pauses, record)
    if found.refused is not None:
        return Check("FAIL", "claude auth", f"token file: {found.refused.reason}; fix: {found.refused.fix}")
    if found.token is None:
        if launchd_job:
            detail = (
                f"login: the launchd gate's sessions lean on the interactive login, which can expire overnight;"
                f" fix: run {SETUP} and save the token to {path} with mode 600"
            )
            return Check("WARN", "claude auth", detail)
        return Check("PASS", "claude auth", f"{Kind.LOGIN}: no token file at {path}")
    named = f" ({TOKEN_FLAG})" if found.source.named else ""
    current = credential_id(found.token)
    written = found.token.written
    expires = written + LIFETIME
    facts = f"fingerprint {current}, written {written:%Y-%m-%d}, expires {expires:%Y-%m-%d}"
    fix = f"fix: run {SETUP} and save the token to {path}"
    try:
        if pauses is not None:
            facts += pause_note(pauses, current, None if record is None else load_launch(record))
    except ReleaseError as exc:
        return Check("FAIL", "claude auth", f"token file {path}{named}: {facts}; {exc}; fix: {exc.fix}")
    age = now - written
    if age > LIFETIME:
        detail = f"token file {path}{named} expired on {expires:%Y-%m-%d}, a year after it was written: {facts}; {fix}"
        return Check("FAIL", "claude auth", detail)
    if age > MAX_AGE:
        detail = (
            f"token file {path}{named} was written {age.days} days ago, and a {SETUP} token lasts a year:"
            f" {facts}; {fix}"
        )
        return Check("WARN", "claude auth", detail)
    return Check("PASS", "claude auth", f"token file {path}{named}: {facts}")


def key_check(found: Credential, pauses: Path | None, record: Path | None) -> Check:
    """S-100-18: token_check's row for a key file: the kind, the path, and the flag, never the key"""
    shown = f"API key file {found.source.path} ({KEY_FLAG})"
    if found.refused is not None:
        return Check("FAIL", "claude auth", f"{shown}: {found.refused.reason}; fix: {found.refused.fix}")
    if found.token is None:
        raise ReleaseError(f"{shown}: read neither a key nor a refusal")
    facts = f"sessions billed to the Console API; fingerprint {credential_id(found.token)}"
    try:
        if pauses is not None:
            facts += pause_note(pauses, credential_id(found.token), None if record is None else load_launch(record))
    except ReleaseError as exc:
        return Check("FAIL", "claude auth", f"{shown}: {facts}; {exc}; fix: {exc.fix}")
    return Check("PASS", "claude auth", f"{shown}: {facts}")


def host_pause_check(
    agents: AgentsConfig, repo: str | None, token: Token | None, pauses: Path | None, home: Path
) -> Check:
    """#2492 (D-167): the host's preflight pauses that hold this gate, each with what lifts it
    and its fix, a WARN, since the gate starts no session and reads no GitHub while one holds;
    a PASS naming none. A record shipmill doesn't write is a FAIL naming it and its fix. Reads
    the records, never writes or lifts one"""
    try:
        folder = (pauses or pauses_dir(os.environ, home)).parent / "host"
        bucket = None if repo is None else Bucket.of_gate(agents.app_id, repo)
        held = preflight_pauses(folder, credential_id(token), bucket, agents.mode is AgentsMode.HEADLESS)
    except ReleaseError as exc:
        return Check("FAIL", "host pause", f"{exc}; fix: {exc.fix}")
    if not held:
        return Check("PASS", "host pause", f"no preflight pause of the host holds this gate ({folder})")
    return Check("WARN", "host pause", "; ".join(p.reason() for p in held))


def pause_note(folder: Path, current: str, last: Launch | None) -> str:
    """#1725: whether a pause record holds for the token file's fingerprint (spec 089), and a
    record that still holds for the one the gate's last launch ran with, which the file no
    longer holds, as stale: no tick reads it, as each reads its current fingerprint's. Reads
    the records, never writes one"""
    mine = load_pause(folder, current)
    if mine is None:
        note = "; no pause record"
    elif mine.lifted is None:
        note = f"; paused: its pause record holds, {mine.cause.value} since {mine.at.isoformat(timespec='minutes')}"
    else:
        note = f"; its pause record lifted at {mine.lifted.isoformat(timespec='minutes')}"
    before = None if last is None else last.credential
    if before is None or before in {current, LOGIN_CREDENTIAL} or NAMED.fullmatch(before) is None:
        return note
    old = load_pause(folder, before)
    if old is not None and old.holds:
        note += (
            f"; the pause record of {before}, the fingerprint the gate's last launch ran with, is stale:"
            f" the file no longer holds that token, so the next tick reads {current}'s instead"
        )
    return note


_DOWNSTREAM_USES = "shipmill/shipmill/.github/workflows/downstream.yml"  # the reusable workflow the caller calls
_RUN_NAME = re.compile(r"^run-name:.*\binputs\.shipmill-id\b", re.MULTILINE)


def downstream_checks(root: Path, config: DownstreamConfig, reader: Reader | None, app: AppProbe | None) -> list[Check]:
    """S-032-15: the downstream block, for a policy with [downstream]: the library's caller
    workflow and its permissions, the SHIPMILL_DOWNSTREAM_KEY repository secret, each
    downstream's workflow as the maintainer's gh reads it, and the App's installation on each
    downstream when its key is on this host. A read that fails is a WARN, never a crash; no
    line holds a secret's value or a token"""
    checks = [_downstream_caller(root)]
    if reader is None:
        detail = "can't read the repository secrets or the downstream workflows: gh isn't installed"
        checks.append(Check("WARN", "downstream", detail))
    else:
        checks.append(_downstream_secret(reader, config.app_id))
        checks.extend(_downstream_workflow(reader, d) for d in config.downstreams)
    try:
        installed = None if app is None else app(config.app_id)
    except ReleaseError as exc:  # --app-key names no usable key: the check asked for can't run
        checks.append(Check("FAIL", "downstream", f"--app-key: {exc}"))
        return checks
    if installed is None:
        detail = (
            f"the App {config.app_id}'s installation on each downstream is unchecked: its private key isn't on"
            f" this host; pass --app-key, or save it at ~/.config/shipmill/app-{config.app_id}.pem"
        )
        checks.append(Check("WARN", "downstream", detail))
    else:
        checks.extend(_downstream_app(config.app_id, d, installed) for d in config.downstreams)
    return checks


def _downstream_caller(root: Path) -> Check:
    fix = f"`{cli_command()} init --downstream --force`"
    path = root / DOWNSTREAM_CALLER
    if not path.is_file():
        return Check("FAIL", "downstream", f"[downstream] is set, but there is no {DOWNSTREAM_CALLER}: {fix} writes it")
    text = _uncommented(path.read_text(encoding="utf-8"))
    missing = [
        f"the {t} trigger" for t in ("pull_request_target", "workflow_dispatch") if not re.search(rf"\b{t}\b", text)
    ]
    if not re.search(rf"^\s+uses:\s*{re.escape(_DOWNSTREAM_USES)}@", text, re.MULTILINE):
        missing.append(f"the call to {_DOWNSTREAM_USES}")
    for permission in ("actions", "checks"):
        if not re.search(rf"^\s*(?:{permission}:\s*write|permissions:\s*write-all)\b", text, re.MULTILINE):
            missing.append(f"{permission}: write")
    # a person's start is pinned to the head they read: a caller with neither half of the sha
    # input is one written before it, which still starts unpinned (S-032-20); one half is broken
    declared = declares_sha(text)
    passed = re.search(r"^\s+sha:\s*\$\{\{\s*inputs\.sha\s*\}\}\s*$", text, re.MULTILINE) is not None
    if declared != passed or missing:
        if not declared and "the workflow_dispatch trigger" not in missing:
            missing.append("the workflow_dispatch input sha")
        if not passed:
            missing.append("sha: ${{ inputs.sha }} passed to the reusable workflow")
    if missing:
        return Check("FAIL", "downstream", f"{DOWNSTREAM_CALLER} lacks {', '.join(missing)}: rewrite it with {fix}")
    if not declared:
        detail = (
            f"{DOWNSTREAM_CALLER} was written before the sha input: its downstream runs start and collect"
            " without it, but a person's start, which a fork's pull request or a rerun needs, is refused"
            f" until the caller has it; rewrite it with {fix}"
        )
        return Check("WARN", "downstream", detail)
    detail = (
        f"{DOWNSTREAM_CALLER} calls shipmill's downstream.yml on pull_request_target and workflow_dispatch"
        " with actions: write and checks: write, and passes the sha a person's start is pinned to"
    )
    return Check("PASS", "downstream", detail)


def _downstream_secret(reader: Reader, app_id: int) -> Check:
    try:
        names = reader.secrets()
    except ReleaseError as exc:
        return Check("WARN", "downstream", f"can't read the repository secrets for {SECRET}: {exc}")
    if SECRET in names:
        return Check("PASS", "downstream", f"the repository secret {SECRET} is set")
    detail = (
        f"no repository secret {SECRET}, so the workflow can't start a downstream run:"
        f" add App {app_id}'s private key with `gh secret set {SECRET} < <the key file>`"
    )
    return Check("FAIL", "downstream", detail)


def _downstream_workflow(reader: Reader, d: Downstream) -> Check:
    try:
        found = reader.workflow(d)
    except Unreadable as exc:
        detail = (
            f"{d.name}: {exc}, so {d.workflow} there is unchecked; the first pull request's"
            f" check `downstream: {d.name}` will show whether it starts"
        )
        return Check("WARN", "downstream", detail)
    except ReleaseError as exc:
        return Check("WARN", "downstream", f"{d.name}: can't read {d.workflow} in {d.repo}: {exc}")
    where = f"{d.workflow} on {found.ref} in {d.repo}"
    if found.text is None:
        return Check("FAIL", "downstream", f"{d.name}: {d.workflow} doesn't exist on {found.ref} in {d.repo}")
    missing = downstream_lacks(found.text)
    if missing:
        return Check("FAIL", "downstream", f"{d.name}: {where} lacks {'; '.join(missing)}")
    detail = (
        f"{d.name}: {where} runs on workflow_dispatch with {', '.join(INPUTS)}, and its run-name"
        " carries inputs.shipmill-id"
    )
    return Check("PASS", "downstream", detail)


def downstream_lacks(text: str) -> list[str]:
    """What a downstream's workflow lacks of the interface `downstream start` and `collect`
    need: the workflow_dispatch trigger, its three inputs, and a run-name carrying
    inputs.shipmill-id. A text check, not a YAML parse"""
    body = _uncommented(text)
    missing = []
    if not re.search(r"\bworkflow_dispatch\b", body):
        missing.append("the workflow_dispatch trigger")
    absent = [name for name in INPUTS if not _takes_input(body, "workflow_dispatch", re.escape(name))]
    if absent:
        missing.append(f"the workflow_dispatch input{'' if len(absent) == 1 else 's'} {', '.join(absent)}")
    if not _RUN_NAME.search(body):
        missing.append(f"a run-name containing inputs.shipmill-id ({RUN_NAME_RULE.removeprefix('its ')})")
    return missing


def _downstream_app(app_id: int, d: Downstream, installed: Installed) -> Check:
    try:
        installed(d.repo)
    except (NotInstalled, Lacks) as exc:
        return Check("FAIL", "downstream", f"{d.name}: {not_installed(app_id, d.repo)}: {exc}")
    except ReleaseError as exc:
        return Check("WARN", "downstream", f"{d.name}: can't check the App {app_id}'s installation on {d.repo}: {exc}")
    return Check(
        "PASS", "downstream", f"{d.name}: the App {app_id} is installed on {d.repo} with Actions: read and write"
    )


def _load(found: Path, platform: str = sys.platform) -> tuple[Policy, ReleaseError | None]:
    """The policy, and the refusal of its [product] table when that table alone is what the
    policy can't parse: then the policy is read without it, so doctor reports the table as one
    FAIL row and runs its other checks (S-038-27). Any other refusal raises, as before"""
    try:
        return Policy.load(found, platform), None
    except RolesError:
        raise
    except ReleaseError as exc:
        if not found.is_file():
            raise
        raw = read_config(found)
        if PRODUCT not in raw:
            raise
        try:
            policy = Policy.parse({k: v for k, v in raw.items() if k != PRODUCT}, found.name, platform)
        except ReleaseError:
            raise exc from None
        return policy, exc


PRODUCT = "product"  # the config's [product] table, and doctor's block for it (spec 038)
_PRODUCT_GRANTS = ", ".join(f"{p.label}: {p.access}" for p in PRODUCT_PERMISSIONS)


class ProductReads(Protocol):
    """What doctor reads in the product's home repo with the App's key on this host"""

    def installed(self, repo: str) -> None:
        """NotInstalled or Lacks when the App's installation on repo doesn't grant the product
        permissions; another ReleaseError when GitHub can't be asked"""
        ...

    def config(self, repos: tuple[str, ...], repo: str) -> str | None:
        """repo's config text on its default branch, read with the product token over repos
        (the listed repos of its owner); None when it has none"""
        ...


ProductProbe = Callable[[int], ProductReads | None]  # [agents] app_id's reads; None: no key on the host


class HomeReader(Protocol):
    """What a component's doctor reads of its home repo, through the maintainer's gh (D-53)"""

    def file(self, repo: str, path: str) -> str | None:
        """The file's text on repo's default branch; None when GitHub answers 404"""
        ...


@dataclass(frozen=True, slots=True)
class AppProductReads:
    """ProductReads through GitHub's API: the installation check `app-token --product` makes,
    and the product token it prints, minted or reused from its cache, never printed here"""

    app_id: int
    key: Path
    cache: Callable[[str], Path]  # the product token's cache for an owner
    signer: Signer
    api: Api
    clock: Clock

    def installed(self, repo: str) -> None:
        bearer = jwt(self.app_id, check_key(self.key), self.clock(), self.signer)
        installation(self.app_id, repo, bearer, self.api, PRODUCT_PERMISSIONS)

    def config(self, repos: tuple[str, ...], repo: str) -> str | None:
        owner = repo.partition("/")[0]
        token = product_token(self.cache(owner), repos, self.app_id, self.key, self.clock(), self.signer, self.api)
        return contents(repo, CONFIG_FILE, token, self.api)


def product_on_host(
    key: Path | None, home: Path, cache: Callable[[str], Path], signer: Signer, api: Api, clock: Clock
) -> ProductProbe:
    """doctor's reads of the product's repos, given [agents] app_id: None when the key isn't
    on the host (no key passed and none at the default path). A key that isn't a file only its
    owner can read raises ReleaseError at once, never a row per repo; its bytes are never read"""

    def probe(app_id: int) -> ProductReads | None:
        path = key if key is not None else default_key(app_id, home)
        if key is None and not path.exists():
            return None
        return AppProductReads(app_id, check_key(path), cache, signer, api, clock)

    return probe


APP = "app"  # doctor's row for the session App's optional permissions (D-77)


def session_app_on_host(key: Path | None, home: Path, signer: Signer, api: Api, clock: Clock) -> SessionApp:
    """doctor's read of [agents] app_id's installation on the repo: the JWT and the two reads the
    gate's App check makes, nothing minted; None when the key isn't on the host (no key passed and
    none at the default path). Its bytes are never read"""

    def probe(app_id: int, repo: str) -> Installation | None:
        path = key if key is not None else default_key(app_id, home)
        if key is None and not path.exists():
            return None
        return installation(app_id, repo, jwt(app_id, check_key(path), clock(), signer), api)

    return probe


def optional_permission_checks(read: SessionApp, app_id: int, repo: str) -> list[Check]:
    """D-77: a WARN per optional permission the App's installation on repo lacks, naming it and
    that the owner accepts it on the installation's page, else one PASS; sessions start either
    way, so none is a FAIL. A read that fails is a WARN (the gate's App check reports it as its
    own), and without the key on the host there is no row"""
    try:
        found = read(app_id, repo)
    except ReleaseError as exc:
        return [Check("WARN", APP, f"can't check the App {app_id}'s optional permissions on {repo}: {exc}")]
    if found is None:
        return []
    notices = found.notices(repo)
    if notices:
        return [Check("WARN", APP, notice) for notice in notices]
    names = ", ".join(p.named() for p in OPTIONAL_PERMISSIONS)
    return [Check("PASS", APP, f"app {found.slug} on {repo} is granted the optional {names}")]


def product_checks(
    config: ProductConfig, app_id: int | None, repo: str | None, probe: ProductProbe | None, home: HomeReader | None
) -> list[Check]:
    """Spec 038's product block: in the home repo, the App on each listed repo and each one's
    [product] home (S-038-27, S-038-28); in a component, its home's [product] repos (S-038-30)"""
    if config.home is not None:
        return [component_check(config.home, repo, home)]
    try:
        config.refuse_self(repo)
    except ReleaseError as exc:  # S-038-3: the gate refuses this config, so nothing else is checked
        return [Check("FAIL", PRODUCT, f"{exc}; delete it from [product] repos")]
    assert app_id is not None  # ProductConfig.parse refuses repos without [agents] app_id (S-038-2)
    return home_checks(config, app_id, repo, probe)


def home_checks(config: ProductConfig, app_id: int, home: str | None, probe: ProductProbe | None) -> list[Check]:
    """S-038-27, S-038-28: per listed repo, a FAIL naming the repo and `app-install` when the
    App isn't installed there or lacks a product permission, then, with the product token over
    its owner's listed repos, a WARN naming the fix when its config's [product] home is
    missing or names another repo. A read that fails is a WARN, never a crash"""
    try:
        reads = None if probe is None else probe(app_id)
    except ReleaseError as exc:  # --app-key names no usable key: the check asked for can't run
        return [Check("FAIL", PRODUCT, f"the App {app_id}'s key: {exc}")]
    if reads is None:
        detail = (
            f"the App {app_id}'s installation on each repo [product] repos lists, and their [product] home, are"
            f" unchecked: its private key isn't on this host; pass --app-key, or save it at"
            f" ~/.config/shipmill/app-{app_id}.pem"
        )
        return [Check("WARN", PRODUCT, detail)]
    checks = []
    ready = set()
    for listed in config.repos:
        try:
            reads.installed(listed)
        except (NotInstalled, Lacks) as exc:
            fix = f"`{cli_command()} app-install {listed}`"
            checks.append(Check("FAIL", PRODUCT, f"{listed}: {exc}; the coordinator can't reach it: run {fix}"))
        except ReleaseError as exc:
            detail = f"{listed}: can't check the App {app_id}'s installation: {exc}"
            checks.append(Check("WARN", PRODUCT, detail))
        else:
            detail = f"{listed}: the App {app_id} is installed with {_PRODUCT_GRANTS}"
            checks.append(Check("PASS", PRODUCT, detail))
            ready.add(listed.lower())
    if not ready:
        return checks
    if home is None:
        detail = (
            "can't check each listed repo's [product] home: this checkout's origin isn't a GitHub repo,"
            " so the home they should name can't be told"
        )
        checks.append(Check("WARN", PRODUCT, detail))
        return checks
    for listed in config.repos:
        if listed.lower() not in ready:
            continue
        covered = config.coordinated(listed, "doctor")
        waiting = [r for r in covered if r.lower() not in ready]
        if waiting:
            detail = (
                f"{listed}: its [product] home is unchecked: the product token over"
                f" {listed.partition('/')[0]}'s listed repos needs the App on {', '.join(waiting)} too"
            )
            checks.append(Check("WARN", PRODUCT, detail))
            continue
        # the token `gh --product` mints, the home of the same owner included, so both share its cache
        checks.append(_back_link(reads, with_home(covered, home), listed, home))
    return checks


def _back_link(reads: ProductReads, covered: tuple[str, ...], listed: str, home: str) -> Check:
    """S-038-28: the listed repo's [product] home, read with the product token"""
    fix = f'set [product] home = "{home}" in {listed}\'s {CONFIG_FILE}'
    try:
        text = reads.config(covered, listed)
        found = None if text is None else ProductConfig.of_text(text, f"{listed}:{CONFIG_FILE}")
    except ReleaseError as exc:
        return Check("WARN", PRODUCT, f"{listed}: can't read its {CONFIG_FILE} with the product token: {exc}")
    if text is None:
        detail = (
            f"{listed} has no {CONFIG_FILE}, so it names no product home and its sessions see no coordinator: {fix}"
        )
        return Check("WARN", PRODUCT, detail)
    if found is None or found.home is None:
        detail = f"{listed}'s {CONFIG_FILE} has no [product] home, so its sessions see no coordinator: {fix}"
        return Check("WARN", PRODUCT, detail)
    if found.home.lower() != home.lower():
        detail = f"{listed}'s [product] home names {found.home}, not this home {home}: {fix}"
        return Check("WARN", PRODUCT, detail)
    return Check("PASS", PRODUCT, f"{listed}'s [product] home names {home}")


def component_check(home: str, repo: str | None, reader: HomeReader | None) -> Check:
    """S-038-30, D-53: a component reads its home's config, and nothing else of the home repo,
    through the maintainer's gh, never the App's token: a WARN naming the fix when the home's
    [product] repos doesn't list this repo (case ignored), a WARN naming the home when that
    config can't be read. It writes nothing in the home repo"""
    if repo is None:
        detail = (
            f"can't check that {home}'s [product] repos lists this repo: this checkout's origin isn't a GitHub repo"
        )
        return Check("WARN", PRODUCT, detail)
    unread = f"can't read {home}'s {CONFIG_FILE}, so whether its [product] repos lists {repo} is unchecked"
    if reader is None:
        return Check("WARN", PRODUCT, f"{unread}: gh isn't installed")
    try:
        text = reader.file(home, CONFIG_FILE)
        found = None if text is None else ProductConfig.of_text(text, f"{home}:{CONFIG_FILE}")
    except ReleaseError as exc:
        return Check("WARN", PRODUCT, f"{unread}: {exc}")
    if text is None:
        return Check("WARN", PRODUCT, f"{unread}: GitHub has no such file, or your gh login can't read {home}")
    if found is None or not any(listed.lower() == repo.lower() for listed in found.repos):
        detail = (
            f"{home}'s [product] repos doesn't list {repo}, so its coordinator never routes this repo's upstream"
            f' reports: add "{repo}" to [product] repos in {home}\'s {CONFIG_FILE}'
        )
        return Check("WARN", PRODUCT, detail)
    return Check("PASS", PRODUCT, f"{home}'s [product] repos lists {repo}")


def _uncommented(text: str) -> str:
    """The text with each line's comment cut: a # at the line's start or after a space"""
    return "\n".join(re.sub(r"(?:^|\s)#.*$", "", line) for line in text.splitlines())


def app_key_case(app_id: int | None, home: Path) -> tuple[bool | None, Path | None]:
    """S-033-12's reading, which app-writes and spec 118's two rules share: (None, None) off
    without app_id; (True, key) on where the App's key is at its default path; (False, key) on
    in gate sessions only (which carry SHIPMILL_APP_KEY) where it isn't. The key is only looked
    for, never read"""
    if app_id is None:
        return None, None
    path = default_key(app_id, home)
    return path.is_file(), path


def app_writes(app_id: int | None, home: Path) -> str:
    """S-033-12: which case the host is in for the app-writes rule (app_key_case)"""
    on, path = app_key_case(app_id, home)
    if on is None:
        return "app-writes: off (no [agents] app_id), so gh writes go as your own login"
    if on:
        return (
            f"app-writes: on (the App's key is at {path}), so a gh write must go as the App through shipmill gh"
            " (D-14, D-54)"
        )
    return (
        f"app-writes: on in gate sessions only (no key at {path} on this host; in your own sessions shipmill's"
        " skills draft and you post, or set SHIPMILL_APP_KEY)"
    )


def session_rules(app_id: int | None, home: Path) -> list[str]:
    """S-118-16: the session-trailer and review-writer lines, on or off by app_writes's reading
    (app_key_case), since the hook holds them exactly where it holds app-writes (D-132)"""
    rules = (
        ("session-trailer", 'a git commit needs --trailer "Shipmill-Session: <session id>"'),
        ("review-writer", "shipmill review record needs --writer <session id>"),
    )
    on, path = app_key_case(app_id, home)
    if on is None:
        return [f"{name} off: no [agents] app_id, as app-writes" for name, _ in rules]
    if on:
        return [f"{name} on: the App's key is at {path}, so {needs} (D-132)" for name, needs in rules]
    return [
        f"{name} on in gate sessions only: no key at {path} on this host, so in a session with SHIPMILL_APP_KEY"
        f" {needs} (D-132)"
        for name, needs in rules
    ]


def deprecation_checks(policy: Policy, row: str) -> list[Check]:
    """S-047-11: a WARN for each entry of the deprecations catalogue the config relies on whose
    row is row, with the catalogue's text; never a FAIL, as the config still loads (D-63)"""
    return [Check("WARN", row, detail) for detail in deprecations.warnings(policy, row)]


def headless_wait_check(agents: AgentsConfig, raw: Mapping[str, Any]) -> Check | None:
    """#2487: a WARN when a headless [agents] sets max_wait_minutes, which stops only an
    interactive session waiting on you, and a headless session never waits; None when the
    mode is interactive or the key is unset, as the key keeps working there (D-15)"""
    section = raw.get("agents")
    if agents.mode is not AgentsMode.HEADLESS or not isinstance(section, Mapping) or "max_wait_minutes" not in section:
        return None
    return Check(
        "WARN",
        deprecations.WAITING_ROW,
        '[agents] max_wait_minutes does nothing under mode = "headless": it stops only an interactive session'
        " that waits on you, and a headless session never waits; delete max_wait_minutes",
    )


CLAIMS = "claims"


def claim_check(agents: AgentsConfig, every: int) -> Check | None:
    """S-102-15: a WARN when [agents] claim_minutes isn't more than the launchd job's --every,
    since the gate renews its claims on its ticks and a lease no longer than their spacing can
    lapse while the session still works; None (no row) when it is more (D-9)"""
    if agents.claim_minutes > every:
        return None
    return Check(
        "WARN",
        CLAIMS,
        f"[agents] claim_minutes = {agents.claim_minutes} isn't more than the launchd job's --every {every}, so a"
        f" gate's claim can lapse between two ticks and another session take its issue; set claim_minutes in"
        f" {CONFIG_FILE} above {every}",
    )


SESSIONS = "sessions"


def sessions_check(agents: AgentsConfig) -> Check | None:
    """S-116-19: a WARN when [agents] mode is interactive and max_sessions is above 1, since the
    gate reads it as 1 there (spec 116, Q-3); None (no row) at 1, absent, or in headless mode (D-9)"""
    if agents.mode is AgentsMode.HEADLESS or agents.max_sessions == 1:
        return None
    return Check(
        "WARN",
        SESSIONS,
        f'[agents] max_sessions = {agents.max_sessions} reads as 1 with mode = "{agents.mode}": the gate'
        f' runs more than one session at a time only in headless mode; set mode = "headless" in'
        f" {CONFIG_FILE}, or max_sessions = 1",
    )


def job_every(job: Mapping[str, object]) -> int | None:
    """The minutes between two ticks of a launchd job, its StartInterval; None when it names none.
    The --every an older job passes its gate is read by nothing (D-179)"""
    interval = job.get("StartInterval")
    if isinstance(interval, int) and not isinstance(interval, bool):
        return interval // 60
    return None


def credit_check(agents: AgentsConfig) -> Check:
    """S-049-11: the credit row, for a repo with [agents] and no [agents] credit: whom a merge
    through `shipmill gh` names in Co-authored-by, a setting rather than a fault, so a PASS.
    Spec 051 folds credit into [agents] author (D-63): a config that sets credit gets the
    deprecations catalogue's WARN in this row's place (S-051-3, S-051-4)"""
    if agents.author is not None:
        return Check("PASS", "credit", f'{deprecations.DECIDER} ([agents] author = "{agents.author}", spec 051)')
    return Check("PASS", "credit", "off")


def _client_secret_note(app_id: int, home: Path) -> tuple[bool, str]:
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


def author_check(agents: AgentsConfig, home: Path) -> Check:
    """S-051-15: the author row, for a repo with [agents]: the mode, a setting rather than a
    fault, so a PASS. Assisted mode lists the logins with a stored user access token for the
    App on this host, read from the files' names alone; none stored is still a PASS, as every
    write then goes as the App, and a store it can't read is a WARN. It ends with whether the
    App's client secret, which refreshes an expired token, is beside the App's key, by one
    stat and never read: a WARN when it is missing, wider than 0600, or empty"""
    if agents.author is Author.DECIDER and agents.app_id is not None:
        secret_ok, secret = _client_secret_note(agents.app_id, home)
        try:
            logins = stored_logins(agents.app_id, home)
        except ReleaseError as exc:
            return Check("WARN", "author", f"decider (spec 051); can't read the stored logins: {exc}; {secret}")
        state = "PASS" if secret_ok else "WARN"
        if not logins:
            return Check(
                state,
                "author",
                f"decider, 0 people authorized (spec 051): every write goes as the App until a person runs "
                f"`{cli_command()} app-login`; {secret}",
            )
        people = "1 person" if len(logins) == 1 else f"{len(logins)} people"
        return Check(
            state,
            "author",
            f"decider, {people} authorized (spec 051): {', '.join(f'`@{x}`' for x in logins)}; {secret}",
        )
    if agents.author is Author.APP:
        return Check("PASS", "author", "app, the App writes and names the decider (spec 051)")
    if agents.credit is not None:
        reading = "a merge names the decider in Co-authored-by" if agents.credit is Credit.DECIDER else "no trailer"
        detail = f'unset (spec 051); the deprecated [agents] credit = "{agents.credit}" reads as {reading} (spec 049)'
        return Check("PASS", "author", detail)
    return Check("PASS", "author", "unset (spec 051)")


IDENTITY_ROW = "identity"  # doctor's row for whom agents write to GitHub as (spec 082)


def identity_on_host(key: Path | None, home: Path, signer: Signer, api: Api, clock: Clock) -> IdentityProbe:
    """S-082-10: the App's read of the repo, as `app-install --check` makes it: the token the
    gate's preflight mints for the repo reads `GET /repos/<repo>` (app_read, spec 048), and goes
    nowhere else; None when the key isn't on the host (no key passed and none at the default
    path). Nothing is written"""

    def probe(app_id: int, repo: str) -> Checked | None:
        path = key if key is not None else default_key(app_id, home)
        if key is None and not path.exists():
            return None
        return app_reads(app_id, path, repo, api, signer, clock)

    return probe


def identity_check(agents: AgentsConfig | None, repo: str | None, probe: IdentityProbe | None) -> Check:
    """S-082-10: whom agents write to GitHub as here. With app_id, a PASS when the App's token
    reads the repo, a FAIL naming the installation page and `app-install` when it can't, and a
    WARN when it can't be checked (no key on the host, no repo, GitHub out of reach); without
    it, the recorded host or none is a PASS, and no recorded choice a WARN naming the three
    choices, or a PASS without an [agents] section (D-9)"""
    slug = repo or "<owner/name>"
    choices = "; ".join(identity_choices(slug))
    if agents is None:
        return Check("PASS", IDENTITY_ROW, f"not chosen (no [agents] section); {choices}")
    app_id = agents.app_id
    if app_id is None:
        if agents.identity is WriteAs.HOST:
            return Check("PASS", IDENTITY_ROW, "host: writes through shipmill gh go as the host's gh login")
        if agents.identity is WriteAs.NONE:
            return Check("PASS", IDENTITY_ROW, "none: agents don't write to GitHub here")
        return Check("WARN", IDENTITY_ROW, f"not chosen: a write through shipmill gh is refused; {choices}")
    if repo is None or probe is None:
        why = "no GitHub repo to read for this checkout" if repo is None else "doctor reads no GitHub here"
        return Check("WARN", IDENTITY_ROW, f"the App {app_id}, unchecked: {why}")
    try:
        checked = probe(app_id, repo)
    except ReleaseError as exc:  # an open key, a refused JWT, GitHub out of reach: each names its fix
        return Check("WARN", IDENTITY_ROW, f"the App {app_id}, unchecked on {repo}: {exc}")
    if checked is None:
        return Check("WARN", IDENTITY_ROW, f"the App {app_id}, unchecked: its key isn't on this host")
    if checked.reads:
        return Check("PASS", IDENTITY_ROW, f"the App {app_id} ({checked.slug}[bot]) can read {repo}")
    detail = (
        f"the App {app_id} can't read {repo}: {checked.problem}; install it on {repo} at {checked.page},"
        f" then run `{cli_command()} app-install {repo}`"
    )
    return Check("FAIL", IDENTITY_ROW, detail)


TRUST_ROW = "trust"  # D-223: whether the gate's token reads an author's permission on the repo


@dataclass(frozen=True, slots=True)
class TrustRead:
    """D-223: what `GET /repos/<repo>/collaborators/<login>/permission` answered the gate's read
    token for login, a person with write access, such as the host's gh login"""

    login: str
    status: int


TrustProbe = Callable[[int, str], TrustRead | None]
"""The read for [agents] app_id and repo; None when the key isn't on the host or no login is known"""


def trust_on_host(
    key: Path | None, home: Path, signer: Signer, api: Api, clock: Clock, login: Callable[[], str | None]
) -> TrustProbe:
    """D-223: mint the token the gate's tick reads with (mint_tick) and read login's permission on
    the repo with it, the read every trust read makes for an author whose association reads NONE
    or CONTRIBUTOR; the token goes nowhere else. None when the key isn't on the host (no key passed
    and none at the default path) or login names nobody"""

    def probe(app_id: int, repo: str) -> TrustRead | None:
        path = key if key is not None else default_key(app_id, home)
        if key is None and not path.exists():
            return None
        who = login()
        if who is None:
            return None
        token = mint_tick(app_id, (repo,), path, clock(), signer, api)
        answer = api.get(f"/repos/{repo}/collaborators/{who}/permission", token.value)
        return TrustRead(who, answer.status)

    return probe


def trust_check(app_id: int, repo: str, probe: TrustProbe) -> Check | None:
    """D-223: a PASS when the gate's token reads a person's permission on the repo, so an author
    with write access whose organization membership is private, whom the App's association reads
    as NONE, is trusted; a WARN naming that person and the workaround when the read is refused
    (403 or 404), as the gate then takes them for an outsider and never reads their comments or
    issues; a WARN when it can't be checked; no row without the key on the host"""
    try:
        read = probe(app_id, repo)
    except ReleaseError as exc:
        return Check("WARN", TRUST_ROW, f"can't check the App {app_id}'s read of a permission on {repo}: {exc}")
    if read is None:
        return None
    path = f"GET /repos/{repo}/collaborators/{read.login}/permission"
    if read.status == 200:
        return Check(
            "PASS",
            TRUST_ROW,
            f"the App {app_id} reads @{read.login}'s permission on {repo}: an author with write access is"
            " trusted whichever token reads (D-223)",
        )
    return Check(
        "WARN",
        TRUST_ROW,
        f"the App {app_id} can't read @{read.login}'s permission on {repo} ({path} answered {read.status}):"
        f" an author with write access whose organization membership is private, such as @{read.login}"
        f" may be, reads as an outsider to the gate, so their comments and issues are never read; add"
        f" them as a direct collaborator on {repo}, or make their organization membership public",
    )


MERGE_ROW = "merge"  # doctor's row for [agents] merge (spec 072)
_PULL_SETTINGS = "Settings > General > Pull Requests"


def merge_checks(agents: AgentsConfig, github: GitHub | None) -> list[Check]:
    """S-072-9: the merge method a pull request lands with and where it comes from, a PASS
    when the repo's settings allow it; a WARN naming the repo setting when they don't, when
    merge commits are off under "squash" (a stack's base can't take one), and when the settings
    can't be read, never a guess. Only for a repo with [agents] (D-9)"""
    method = agents.merge_method
    named = f"{method} ([agents] merge)" if agents.merge is not None else f"{method} (default, D-96)"
    if github is None:
        return [Check("WARN", MERGE_ROW, f"{named}; can't read the repo's merge settings: gh isn't installed")]
    try:
        allowed = github.merge_methods()
    except ReleaseError as exc:
        return [Check("WARN", MERGE_ROW, f"{named}; can't read the repo's merge settings: {exc}")]
    checks = []
    if method is MergeMethod.MERGE and not allowed.merge:
        detail = (
            f"{named}, but the repo doesn't allow merge commits (allow_merge_commit, {_PULL_SETTINGS}),"
            f' so every merge is refused: allow them, or set [agents] merge = "squash" in {CONFIG_FILE} (D-96)'
        )
        checks.append(Check("WARN", MERGE_ROW, detail))
    if method is MergeMethod.SQUASH and not allowed.squash:
        detail = (
            f"{named}, but the repo doesn't allow squash merges (allow_squash_merge, {_PULL_SETTINGS}),"
            f' so every merge is refused: allow them, or set [agents] merge = "merge" in {CONFIG_FILE} (D-96)'
        )
        checks.append(Check("WARN", MERGE_ROW, detail))
    if method is MergeMethod.SQUASH and not allowed.merge:
        detail = (
            f"{named}, but the repo doesn't allow merge commits (allow_merge_commit, {_PULL_SETTINGS}),"
            " so a stack's base lands with a squash and its child is rebased onto the default branch:"
            " allow them to land a stack's base with a merge commit (D-96)"
        )
        checks.append(Check("WARN", MERGE_ROW, detail))
    return checks or [Check("PASS", MERGE_ROW, named)]


def merge_checks_rows(root: Path, policy: Policy, repo: str | None, reader: RulesReader | None) -> list[Check]:
    """S-080-15: the lines `shipmill merge-checks` prints, judged at the configured [autonomy]
    land, never the hold's, as its rows; reader None: gh isn't installed. The row is never a
    FAIL: a checkout whose workflows or package.json can't be read is a WARN naming the file"""
    try:
        found = gating.report(
            workflow_files.in_checkout(root),
            partial(workflow_files.package_scripts, root),
            repo,
            policy.branch,
            policy.autonomy.land,
            reader,
        )
    except ReleaseError as exc:
        return [Check("WARN", gating.ROW, f"can't read the checks gating a merge: {exc}")]
    return [Check(status, gating.ROW, detail) for status, detail in found.lines()]


LEAKS_ROW = "leaks"  # doctor's block for the leak check (spec 081)
GITLEAKS_FLOOR = (8, 19)  # the least gitleaks the check runs
_GITLEAKS_VERSION = re.compile(r"v?(\d+)\.(\d+)(?:\.\d+)?")
_SHOWN_PRIVATE = f"~/{PRIVATE_FILE}"  # the private file as the rows name it


def leaks_checks(root: Path, probe: LeakProbe) -> list[Check]:
    """S-081-15: the leak check's block, for a repo with [agents]. `terms` on with their count,
    never a term (S-081-14), or off, a WARN when the repo is public or its visibility can't be
    read, which the check reads as public; `secrets` with each file read and how many values it
    gave, never a name or a value; `scanner` with gitleaks' version or its absence. A private
    file that doesn't load, or a secret file that can't be read, is a FAIL naming the fix, as
    the check then refuses every write"""
    checks: list[Check] = []
    try:
        private = Private.load(probe.home)
    except ReleaseError as exc:
        detail = (
            f"private file: {exc}; until it loads, every shipmill gh write and every push the hook"
            " checks is refused: fix it as docs/leaks.md describes"
        )
        checks.append(Check("FAIL", LEAKS_ROW, detail))
    else:
        checks.append(_terms_check(private, probe))
        if private.present:  # a missing file's terms row already names the touch step
            checks.append(_repos_check(private))
        checks.append(_secrets_check(root, private))
    checks.append(_scanner_check(probe))
    return checks


def _terms_check(private: Private, probe: LeakProbe) -> Check:
    """The terms line: their count, or off and whether the repo is public"""
    count = len(private.terms)
    if count:
        return Check("PASS", LEAKS_ROW, f"terms on: {count} term{'' if count == 1 else 's'} from {_SHOWN_PRIVATE}")
    off = f"terms off: {_SHOWN_PRIVATE} lists no terms" if private.present else f"terms off: no {_SHOWN_PRIVATE}"
    visibility = probe.visibility()
    private_repo = visibility in (Visibility.PRIVATE, Visibility.INTERNAL)
    if not private.present:  # S-081-19, D-102: shipmill gh refuses a public write from here until it exists
        seen = f"the repo is {visibility}" if visibility is not None else "the repo's visibility can't be read"
        detail = (
            f"{off} ({seen}), so shipmill gh refuses every write to a public repo from this checkout:"
            f" `mkdir -p ~/.config/shipmill && touch {_SHOWN_PRIVATE}` (an empty one is enough), then list"
            " your private names under terms, as docs/leaks.md describes"
        )
        return Check("PASS" if private_repo else "WARN", LEAKS_ROW, detail)
    if private_repo:
        return Check("PASS", LEAKS_ROW, f"{off} (the repo is {visibility})")
    seen = "the repo is public" if visibility is Visibility.PUBLIC else "the repo's visibility can't be read"
    detail = (
        f"{off}, and {seen}, so a private name in an agent's write goes out unchecked: list your private"
        f" names under terms in {_SHOWN_PRIVATE}, as docs/leaks.md describes"
    )
    return Check("WARN", LEAKS_ROW, detail)


def _repos_check(private: Private) -> Check:
    """S-081-20, D-107: the repos line: how many the private file lists, never one, or a WARN
    when it lists none, since the App's token reads no other installation's private repo"""
    count = len(private.repos)
    if count:
        return Check("PASS", LEAKS_ROW, f"repos on: {count} repo{'' if count == 1 else 's'} from {_SHOWN_PRIVATE}")
    detail = (
        f"repos off: {_SHOWN_PRIVATE} lists no repos, so an agent's write to a public repo is refused for"
        " naming a private repo only when the token at hand can read it, which the App's token can't for"
        " another installation's: list your private repos under repos, as docs/leaks.md describes"
    )
    return Check("WARN", LEAKS_ROW, detail)


def _secrets_check(root: Path, private: Private) -> Check:
    """The secrets line: each secret file the check reads and how many values it gave"""
    tracked = _tracked_dotenvs(root)
    try:
        found = secrets(root, tracked, private)
    except ReleaseError as exc:
        return Check("FAIL", LEAKS_ROW, f"secrets: {exc}")
    files = [*checkout_dotenvs(root, tracked), *(given for given, _ in private.secret_files)]
    if not files:
        return Check(
            "PASS",
            LEAKS_ROW,
            f"secrets: no untracked .env file in the checkout's root and no secret_files in {_SHOWN_PRIVATE};"
            " known token formats are still checked",
        )
    counts = ", ".join(f"{name} {sum(1 for s in found if s.source == name)}" for name in files)
    return Check("PASS", LEAKS_ROW, f"secrets: values by file: {counts}")


def _tracked_dotenvs(root: Path) -> list[str]:
    """The `.env` and `.env.*` files in root that git tracks, whose values are no secrets"""
    names = [entry.name for entry in root.iterdir() if entry.name == ".env" or entry.name.startswith(".env.")]
    if not names:
        return []
    out = Git(root).run("ls-files", "-z", "--", *(f":(literal){name}" for name in names))
    return [name for name in out.split("\0") if name]


def _scanner_check(probe: LeakProbe) -> Check:
    """The scanner line: gitleaks' version beside the built-in formats, or its absence"""
    try:
        version = probe.gitleaks()
    except ReleaseError as exc:
        return Check("WARN", LEAKS_ROW, f"scanner: built-in formats; can't tell gitleaks' version: {exc}")
    if version is None:
        return Check("PASS", LEAKS_ROW, "scanner: built-in formats; gitleaks is not on PATH")
    found = _GITLEAKS_VERSION.search(version)
    floor = ".".join(str(part) for part in GITLEAKS_FLOOR)
    if found is None or (int(found.group(1)), int(found.group(2))) < GITLEAKS_FLOOR:
        detail = (
            f"scanner: built-in formats; gitleaks {version} is on PATH, but the check runs only {floor} or"
            f" newer: upgrade gitleaks"
        )
        return Check("WARN", LEAKS_ROW, detail)
    return Check("PASS", LEAKS_ROW, f"scanner: built-in formats and gitleaks {version}")


def gitleaks_version() -> str | None:
    """`gitleaks version`'s output, None when gitleaks isn't on PATH; a run that fails stops"""
    found = shutil.which("gitleaks")
    if found is None:
        return None
    try:
        done = subprocess.run(
            [found, "version"], capture_output=True, text=True, encoding="utf-8", timeout=10, check=False
        )
    except subprocess.TimeoutExpired:
        raise ReleaseError(f"{found} version didn't finish in 10 seconds") from None
    if done.returncode != 0:
        raise ReleaseError(f"{found} version exited {done.returncode}: {done.stderr.strip()[:200]}")
    return done.stdout.strip()


def repo_visibility(root: Path, repo: str | None) -> Visibility | None:
    """The repo's visibility as `gh api repos/<repo>` reads it; None without a repo or gh, or
    when the read fails or says something else, which the leak check reads as public"""
    if repo is None or shutil.which("gh") is None:
        return None
    try:
        done = gh_call.run(["gh", "api", f"repos/{repo}", "--jq", ".visibility"], root, timeout=30)
    except subprocess.TimeoutExpired:
        return None
    if done.returncode != 0:
        return None
    try:
        return Visibility(done.stdout.strip())
    except ValueError:
        return None


def hooks_checks(policy: Policy, git: Git, test: HookTester | None, home: Path) -> list[Check]:
    """S-026-15: the delivery hooks' block, for a repo with [agents]: one line per rule the hook
    holds, on or off and why (app-writes by where the App's key is, S-033-12); the self-test
    against the install a session would load, a FAIL naming the fix when it fails (a WARN when
    nothing here runs a session, or when the test couldn't read what a session loads); and a
    WARN when origin/HEAD is unset, as a hook can't tell the default branch then"""
    agents = policy.agents
    if agents is None:
        return []
    hooks = policy.hooks
    default_branch = (
        "on: [hooks] default_branch is not false, so work reaches the default branch through a pull request"
        if hooks.default_branch
        else "off: [hooks] default_branch = false, so a push to the default branch goes through"
    )
    private = (
        f"on: [hooks] private holds {', '.join(hooks.private)},"
        " so a cp, mv, or rsync of those out of the repo is refused"
        if hooks.private
        else "off: no [hooks] private globs"
    )
    widened = f", and [hooks] uv_run's {', '.join(hooks.uv_run)}" if hooks.uv_run else ""
    uv_run = (
        "on: in a headless gate session, uv run starts only python, pytest, ruff, mypy, the checkout's"
        f" [project.scripts], a .py file{widened} (D-82)"
    )
    if agents.merge_method is MergeMethod.MERGE:
        refuses = '[agents] merge = "merge", so a squash merge (--squash, merge_method=squash) is refused'
    else:
        refuses = f"[agents] merge is squash ({'[agents] merge' if agents.merge else 'default'}), so it refuses none:"
        refuses += " --squash lands a pull request, --merge a stack's base"
    checks = [
        Check("PASS", "hooks", app_writes(agents.app_id, home)),
        Check("PASS", "hooks", f"default-branch-push {default_branch}"),
        Check(
            "PASS",
            "hooks",
            f"rebase-merge on: always, a pull request lands with the [agents] merge method ({agents.merge_method}),"
            " or a merge commit for a stack's base (D-96)",
        ),
        Check("PASS", "hooks", f"merge-method on: always, {refuses} (D-96)"),
        Check("PASS", "hooks", "force-push on: always, a force push needs a lease pinned to a commit"),
        Check("PASS", "hooks", f"private-paths {private}"),
        Check("PASS", "hooks", f"uv-run {uv_run}"),
        *(Check("PASS", "hooks", line) for line in session_rules(agents.app_id, home)),
    ]
    if test is not None:
        found = test()
        status = "PASS" if found.ok else ("FAIL" if found.failed else "WARN")
        checks.append(Check(status, "hooks", found.line()))
    if not git.ok("symbolic-ref", "-q", "refs/remotes/origin/HEAD"):
        detail = "origin/HEAD is unset, so a hook can't tell the default branch: git remote set-head origin --auto"
        checks.append(Check("WARN", "hooks", detail))
    return checks


# What a headless gate session's `uv run` starts by itself (D-82), besides [hooks] uv_run, a .py
# file, and the checkout's [project.scripts]: hooks/delivery.py's UV_RUN_PROGRAMS, which the
# package can't import; a test keeps the two equal (#2346)
UV_RUN_PROGRAMS = frozenset({"python", "python3", "pytest", "ruff", "mypy"})
# The programs a headless session runs as a Bash call of their own, its allowlist's Bash rules: a
# test_proof.py command led by one needs no [hooks] uv_run entry, but uv's own `uv run`
_RUNS_ITSELF = frozenset(re.findall(r"Bash\((\S+) \*\)", HEADLESS_TOOLS))
_UV_RUN = ("uv", "run")
# A test runner merge_checks' table can't name, as it reads a program's arguments without options
_OPTION_RUNNERS = frozenset({("node", "--test")})


def _test_words(command: command_kind.Command) -> tuple[list[str], list[str]] | None:
    """A command's words as its step writes them, and those of what it runs: the same, but for a
    package manager's script, whose command reads `<part>: <a part of the script's command>`;
    None when shlex can't split them"""
    head, sep, inner = command.text.partition(": ")
    if sep:
        words = command_kind.words_of(head)
        if words is not None and command_kind.script_of(command_kind.program_of(words)[0]) is not None:
            runs = command_kind.words_of(inner)
            return None if runs is None else (words, runs)
    words = command_kind.words_of(command.text)
    return None if words is None else (words, words)


def _runs_tests(command: command_kind.Command, runs: list[str]) -> bool:
    """Whether merge_checks reads the command as tests, or it runs a runner chosen by an option"""
    if command.kind is command_kind.Kind.TESTS:
        return True
    rest = command_kind.program_of(runs)[0]
    return any(tuple(rest[:1]) == (program,) and option in rest[1:] for program, option in _OPTION_RUNNERS)


def _proof_program(words: list[str]) -> str | None:
    """The program a session's `test_proof.py -- uv run <command>` asks uv run to start: the
    command's own program, or the one after its `uv run`; None for a command the headless
    allowlist runs as a call of its own (uvx, a uv command other than run)"""
    rest = list(words)
    while rest and command_kind.ASSIGNMENT.match(rest[0]):
        rest = rest[1:]
    if not rest:
        return None
    if tuple(rest[:2]) == _UV_RUN:
        after = command_kind.past_options(rest[2:], command_kind.WRAPPERS[_UV_RUN])
        return after[0] if after else None
    return None if rest[0] in _RUNS_ITSELF else rest[0]


# #2712: the ci row's cause and fix, which status --item reads a parked pull request by too
NO_PR_CI = f"no workflow under {WORKFLOWS_DIR}/ runs on pull_request, pull_request_target, or merge_group"
ADD_PR_CI = "add a workflow that runs the repo's tests, type check, or lint on pull_request"


def pr_ci_check(root: Path) -> Check:
    """#2269, Q-3: a FAIL in a repo with [agents] (the caller's D-9) when no workflow under
    .github/workflows/ runs on pull_request, pull_request_target, or merge_group, since the
    merge gate reads a pull request with no checks as PENDING and agents can't land it; a
    reusable-only workflow (workflow_call) doesn't count. It reads no visibility (the leaks
    block's S-081-15 reads it only when needed), so its fix names a self-hosted runner for a
    private repo either way"""
    folder = root / WORKFLOWS_DIR
    files = sorted(p for p in folder.iterdir() if p.is_file() and p.suffix in SUFFIXES) if folder.is_dir() else []
    running: list[str] = []
    for path in files:
        try:
            text = path.read_text(encoding="utf-8")
        except UnicodeDecodeError as exc:
            return Check(
                "FAIL", "ci", f"{WORKFLOWS_DIR}/{path.name} is not UTF-8 ({exc}), so its triggers can't be read"
            )
        if found := sorted(events(text) & required_check.PULL_REQUEST_EVENTS):
            running.append(f"{path.name} ({', '.join(found)})")
    if running:
        return Check("PASS", "ci", f"pull-request CI: {', '.join(running)}")
    detail = (
        f"{NO_PR_CI}, so an agent's pull request gets no checks and its merge is refused (no checks: none ran"
        f" on <sha7>): {ADD_PR_CI}, on a self-hosted runner (runs-on: [self-hosted, ...]) if the repo is private"
    )
    return Check("FAIL", "ci", detail)


def runner_checks(root: Path, policy: Policy) -> list[Check]:
    """#2346: a WARN when the test command of a job that runs on pull requests, as merge_checks
    reads the workflows, runs a program a headless gate session's uv run won't start (D-82), so
    the hook refuses the session's test_proof.py call; it names the [hooks] uv_run line to add.
    Only with [agents] in headless mode, the only sessions the rule holds (D-9); a checkout
    whose workflows can't be read is a WARN naming the file"""
    agents = policy.agents
    if agents is None or agents.mode is not AgentsMode.HEADLESS:
        return []
    try:
        found = required_check.reporters(
            workflow_files.in_checkout(root), partial(workflow_files.package_scripts, root)
        )
    except ReleaseError as exc:
        return [Check("WARN", "hooks", f"uv-run can't read the test command: {exc}")]
    listed = policy.hooks.uv_run
    refused: dict[str, list[str]] = {}
    for job in found:
        for command in job.reading.commands:
            split = _test_words(command)
            if split is None or not _runs_tests(command, split[1]):
                continue
            program = _proof_program(split[0])
            if program is None or program in UV_RUN_PROGRAMS or program in listed or program.endswith(".py"):
                continue
            shown = f"`{shlex.join(split[0])}` ({job})"
            if shown not in refused.setdefault(program, []):
                refused[program].append(shown)
    if not refused:
        return []
    commands = ", ".join(shown for shows in refused.values() for shown in shows)
    line = "uv_run = [" + ", ".join(f'"{name}"' for name in (*listed, *refused)) + "]"
    first = next(iter(refused))
    detail = (
        f"uv-run: the test command {commands} runs {', '.join(refused)}, which a headless gate session's uv run"
        f" won't start (D-82), so the hook refuses its test_proof.py -- uv run {first} ...: add {line} under"
        f" [hooks] in {CONFIG_FILE}"
    )
    return [Check("WARN", "hooks", detail)]


def _schedule(policy: Policy, caller: str, today: dt.date) -> Check:
    """Spec 015: a WARN naming each cron the policy's triggers need that the caller lacks,
    with the fix; an extra tick costs minutes, not releases, so it is never warned about (D-9)"""
    needs = ticks.needed(policy, today)
    lacks = ticks.missing(needs, ticks.crons(caller))
    if lacks:
        listed = ", ".join(f'"{line}"' for line in lacks)
        # the rewrite keeps the land job's opt-in, which it would otherwise drop (spec 054)
        opt_in = "" if land_environment(caller) is None else " --land-as-app"
        detail = (
            f"{CALLER} lacks the cron{'' if len(lacks) == 1 else 's'} {listed} the policy's triggers need,"
            " so a due lane waits for the next push:"
            f" rewrite it with `{cli_command()} init --caller --force{opt_in}`"
        )
        return Check("WARN", "schedule", detail)
    if needs.hourly:
        return Check("PASS", "schedule", f"{CALLER} has the hourly tick the policy's triggers need")
    if needs.windows:
        return Check("PASS", "schedule", f"{CALLER} has a cron for each window time: {', '.join(needs.lines())}")
    return Check("PASS", "schedule", "the policy needs no scheduled tick: a push or a person starts each run")


def _deploy(path: Path, environment: str, caller: Path, operated: bool) -> Check:
    """An environment's workflow takes the tag and the environment, and a job names the
    environment, without which GitHub records no deployment. A WARN when no step fails a run
    off the tag it deploys (#80), and when an environment operate watches (D-9) has a workflow
    that doesn't start the operate caller after the deploy, for a first check right away (#84)"""
    name = f"{path.name} ({environment})"
    if not path.is_file():
        return Check("FAIL", "environment", f"{name}: no .github/workflows/{path.name}")
    text = path.read_text(encoding="utf-8")
    missing = [f"the '{i}' input" for i in ("tag", "environment") if not _takes_input(text, "workflow_dispatch", i)]
    if not _sets_environment(path, set()):
        missing.append("a job with environment: (GitHub records a deployment only then)")
    if missing:
        return Check("FAIL", "environment", f"{name} lacks {', '.join(missing)}")
    passed = [f"{name} runs on workflow_dispatch with 'tag' and 'environment' inputs"]
    warned = []
    if _REF_GUARD.search(text):
        passed.append("fails a run that isn't on the tag")
    else:
        warned.append(
            "no step fails a run whose github.ref isn't refs/tags/<tag>: a run started without --ref <tag>"
            " deploys the tag under the branch's ref, which names no release tag (the README's deploy workflow"
            " shows the guard)"
        )
    return _deploy_row(text, caller, operated, passed, warned)


def _push_deploy(path: Path, environment: str, caller: Path, operated: bool) -> Check:
    """A push environment's workflow (spec 125): a job names the environment, without which
    GitHub records no deployment (a FAIL); a WARN without a `push` trigger, which deploys each
    push to the default branch, or without `workflow_dispatch` taking the `environment` input,
    on which operate starts a rollback on shipmill/rollback/<env>. It takes no tag, so neither
    the 'tag' input nor the ref guard is asked for"""
    name = f"{path.name} ({environment})"
    if not path.is_file():
        return Check("FAIL", "environment", f"{name}: no .github/workflows/{path.name}")
    text = path.read_text(encoding="utf-8")
    if not _sets_environment(path, set()):
        return Check(
            "FAIL", "environment", f"{name} lacks a job with environment: (GitHub records a deployment only then)"
        )
    warned = []
    if _on_push(text):
        passed = [f"{name} deploys on push"]
    else:
        passed = [f"{name} has a job with environment:"]
        warned.append('it has no push trigger, so a push to the default branch doesn\'t deploy it (deploy = "push")')
    branch = f"shipmill/rollback/{environment}"  # D-143: the branch a push environment's rollback runs on
    if _takes_input(text, "workflow_dispatch", "environment"):
        passed.append(f"runs on workflow_dispatch with an 'environment' input for a rollback on {branch}")
    else:
        warned.append(
            "it doesn't run on workflow_dispatch with an 'environment' input, so a rollback can't start: operate"
            f" moves {branch} to the commit to redeploy and runs the workflow there with -f environment={environment}"
        )
    return _deploy_row(text, caller, operated, passed, warned)


def _deploy_row(text: str, caller: Path, operated: bool, passed: list[str], warned: list[str]) -> Check:
    """The environment row, once its contract holds: a WARN when an environment operate
    watches (D-9) has a workflow that doesn't start the operate caller after the deploy, for a
    first check right away (#84)"""
    starts = _starts(text, caller.name)
    if starts is True:
        passed.append(f"starts {caller.name} after the deploy")
    elif operated and starts is False:
        warned.append(f"it starts {caller.name} as a dry run: add -f dry-run=false")
    elif operated:
        warned.append(
            f"it doesn't start {caller.name} after the deploy, so the first health check waits for the"
            f" schedule: add a job that needs the deploy job and runs `gh workflow run {caller.name}"
            " -f dry-run=false` with actions: write"
        )
    detail = "; ".join(passed)
    if warned:
        return Check("WARN", "environment", f"{detail}, but {'; and '.join(warned)}")
    return Check("PASS", "environment", detail)


def _on_push(text: str) -> bool:
    """Whether a workflow runs on `push`: `on: push`, `on: [push, ...]`, or a `push` key (or
    list item) directly under `on:`; a text check, not a YAML parse. The block runs to the first
    line at column 0 that is neither a comment nor a list item (`on:\n- push` is valid YAML)"""
    m = re.search(
        r"""^["']?on["']?:[ \t]*(?P<inline>[^#\n]*)(?:#.*)?$(?P<body>(?:\n(?:[ \t#].*|-(?:[ \t].*)?|[ \t]*)$)*)""",
        text,
        re.M,
    )
    if m is None:
        return False
    if m["inline"].strip():
        return re.search(r"(?<![\w-])push(?![\w-])", m["inline"]) is not None
    keys = [line for line in m["body"].splitlines() if line.strip() and not line.lstrip().startswith("#")]
    if not keys:
        return False
    indent = len(keys[0]) - len(keys[0].lstrip())
    return any(
        len(line) - len(line.lstrip()) == indent and re.match(r"(?:-[ \t]*)?push(?::|[ \t]*$|[ \t]+#)", line.strip())
        for line in keys
    )


# the guard a deploy workflow runs: a line that compares the run's ref (github.ref or
# GITHUB_REF; ref_name doesn't tell a branch from a tag) with refs/tags/<tag>, in either order
_REF_GUARD = re.compile(r"^(?=.*(?:\bgithub\.ref|\bGITHUB_REF)\b)(?=.*refs/tags/).*$", re.MULTILINE)


def _starts(text: str, workflow: str) -> bool | None:
    """Whether a deploy workflow starts the workflow with -f dry-run=false: False when it
    starts it only as a dry run, None when it doesn't start it. A text check that reads a
    command's backslash-continued lines as one"""
    command = re.compile(rf"\bgh\s+workflow\s+run\s+(?:\S*/)?{re.escape(workflow)}(?![\w.-])")
    lines = [line for line in text.replace("\\\n", " ").splitlines() if command.search(line)]
    if not lines:
        return None
    return any(re.search(r"\bdry-run=false\b", line) for line in lines)


def _sets_environment(path: Path, seen: set[Path]) -> bool:
    """Whether a job sets environment: as one of its own keys (not a step's `with:` or an
    `env:` entry), directly or in a local reusable workflow the job calls; a text check"""
    if path in seen or not path.is_file():
        return False
    seen.add(path)
    # the body runs to the first line that starts at column 0; a blank line doesn't end it
    jobs = re.search(r"^jobs:[ \t]*(?:#.*)?$(?P<body>(?:\n(?:[ \t#].*)?)*)", path.read_text(encoding="utf-8"), re.M)
    job_indent: int | None = None
    key_indent: int | None = None
    for line in jobs["body"].splitlines() if jobs else ():
        key = line.strip()
        if not key or key.startswith("#"):
            continue
        indent = len(line) - len(line.lstrip(" "))
        if job_indent is None or indent <= job_indent:
            job_indent, key_indent = indent, None  # a job's id
            continue
        if key_indent is None:
            key_indent = indent
        if indent != key_indent:
            continue
        if key.startswith("environment:"):
            return True
        if (local := _LOCAL_USES.match(key)) and _sets_environment(path.parent / local["file"], seen):
            return True
    return False


def _autonomy(policy: Policy, github: GitHub | None, caller: Path) -> tuple[list[Check], Hold]:
    """The effective autonomy per stage, and the stop switch: an open hold is a WARN, and so
    is a caller that can't open the issue a hold or propose leads to, when one can"""
    checks = []
    if github is None:
        hold = Hold()
        checks.append(Check("WARN", "hold", f"can't read issues for {HOLD_LABEL}: gh isn't installed"))
    else:
        try:
            hold = Hold.read(github)
        except ReleaseError as exc:
            hold = Hold()
            checks.append(Check("WARN", "hold", f"can't read issues for {HOLD_LABEL}: {exc}"))
        else:
            if hold.on:
                detail = (
                    f"{hold.reason}: no release, deploy, or rollback acts by itself, and only a hotfix can be"
                    " started by hand; close it to resume"
                )
                checks.append(Check("WARN", "hold", detail))
            else:
                checks.append(Check("PASS", "hold", f"no open {HOLD_LABEL} issue"))
    levels = [f"{stage} {policy.autonomy.effective(stage, hold)}" for stage in policy.autonomy.stages()]
    default = Autonomy.PROPOSE if hold.on else Autonomy.ACT
    other = "any other" if policy.autonomy.deploy else "every"
    detail = ", ".join(levels) + f"; {other} deploy environment {default}"
    if hold.on:
        detail += f" ({hold.reason})"
    detail += "; deploy and rollback act in shipmill operate"
    agent_stages = [Stage(kind) for kind in AGENT_STAGES]
    detail += "; " + ", ".join(f"{stage} {policy.autonomy.effective(stage, hold)}" for stage in agent_stages)
    detail += " in agent sessions"
    detail += f"; intake {policy.autonomy.intake} in the product-intake skill"
    detail += f"; upgrade {policy.autonomy.upgrades(hold)} for config upgrades"
    detail += f"; revert {policy.autonomy.reverts(hold)} for a red default branch"
    checks.append(Check("PASS", "autonomy", detail))
    unread = [str(stage) for stage in agent_stages if policy.autonomy.is_set(stage)]
    if unread and policy.agents is None:  # S-040-17: as decisions_checks does for [decisions]
        them = "it" if len(unread) == 1 else "them"
        detail = (
            f"[autonomy] sets {', '.join(unread)}, but nothing reads {them} without [agents]: the agent stages"
            f" bound agent sessions only; add [agents] or delete {them}"
        )
        checks.append(Check("WARN", "autonomy", detail))
    # S-040-9's [agents] prs and spec 040's legacy prompt reading: warned, never refused (D-63)
    checks.extend(deprecation_checks(policy, "autonomy"))
    proposes = any(policy.autonomy.configured(stage) is Autonomy.PROPOSE for stage in policy.autonomy.stages())
    breaks = policy.can_break  # S-029-7: a breaking stable candidate is proposed, whatever the autonomy
    if (
        (proposes or hold.on or breaks)
        and caller.is_file()
        and _job_grants(caller.read_text("utf-8"), "prepare.yml", "issues") is False
    ):
        why = hold.reason if hold.on else "the config sets a stage to propose" if proposes else _BREAKING
        detail = (
            f"{why}, so a run opens a proposal issue, but the prepare job in {CALLER} grants no"
            " `issues: write`: change its `issues: read` to `issues: write`"
        )
        checks.append(Check("WARN", "permissions", detail))
    return checks, hold


def _land_grant(policy: Policy, upgrades: int, caller: Path) -> Check | None:
    """One WARN naming every reason the caller's land job needs `issues: write` and lacks it
    (D-9): closing a proposal issue, under release = "propose" or for a breaking stable
    candidate (spec 029), proposing the upgrades pending under propose or act (spec 014), and
    closing the milestone of a lane that sets close_milestone (spec 068)"""
    # None, no land job at all, is the workflow check's failure, not this one's
    if not caller.is_file():
        return None
    text = caller.read_text("utf-8")
    grants = _job_grants(text, "land.yml", "issues")
    if grants is None:  # S-121-10: the job calling the local land job
        grants = _job_grants(text, LOCAL_LAND.name, "issues")
    if grants is not False:
        return None
    reasons = []
    if policy.autonomy.release is Autonomy.PROPOSE:
        reasons.append("release autonomy is propose, so a release closes its lane's proposal issue")
    elif policy.can_break:
        reasons.append(f"{_BREAKING}, so a release closes its lane's proposal issue")
    if closing := [str(rule.lane) for rule in policy.lanes.values() if rule.close_milestone]:
        lanes = ", ".join(f"lanes.{lane}" for lane in closing)
        verb = "sets" if len(closing) == 1 else "set"
        reasons.append(f"{lanes} {verb} close_milestone, so a release closes its milestone and moves what's left")
    if upgrades:
        reasons.append(f"upgrade autonomy is {policy.autonomy.upgrade} and {upgrades} upgrade(s) pending")
    if not reasons:
        return None
    job = f"the land job in {CALLER}" + (", whose grant proposes them," if upgrades else "")
    return Check("WARN", "permissions", f"{'; '.join(reasons)}, but {job} grants no `issues: write`: add it")


def _upgrades(
    root: Path, policy: Policy, raw: Mapping[str, Any], github: GitHub | None, repo: str | None
) -> tuple[list[Check], int]:
    """Spec 014: each pending upgrade with its fix, the open issue's link or the --apply
    command, as a PASS: an upgrade is an offer, never a failure; a WARN when the issues can't
    be read. With the count of pending upgrades land.yml's upgrade job proposes, under
    `upgrade` propose or act, whose grant _land_grant checks"""
    major = WorkflowsMajor.of(running(), partial(workflow_files.in_checkout, root))
    if not pending(raw) and (major is None or not major.pending):
        return [], 0
    if github is None:
        return [Check("WARN", "upgrades", f"can't read the {UPGRADE_LABEL} issues: gh isn't installed")], 0
    try:
        found = offers(raw, github.labelled_issues(UPGRADE_LABEL), major)
    except ReleaseError as exc:
        return [Check("WARN", "upgrades", f"can't read the {UPGRADE_LABEL} issues: {exc}")], 0
    checks = []
    for offer in found:
        upgrade = offer.upgrade
        if offer.issue is None:
            fix = f"{cli_command()} upgrade --apply {upgrade.id}"
        else:
            fix = f"https://github.com/{repo}/issues/{offer.issue}" if repo else f"#{offer.issue}"
        detail = f"{upgrade.id} pending (shipmill {upgrade.version}): {upgrade.changes}; fix: {fix}"
        checks.append(Check("PASS", "upgrade", detail))
    return checks, 0 if policy.autonomy.upgrade is Autonomy.OBSERVE else len(found)


def _operate_caller(root: Path) -> Path:
    """The workflow that runs shipmill operate, relative to root: OPERATE_CALLER, except in the
    repository hosting shipmill, whose .github/workflows/operate.yml is the reusable workflow
    itself; there, the first workflow calling it locally (uses: ./.github/workflows/operate.yml),
    as its Release workflow calls prepare.yml and land.yml"""
    hosted = root / OPERATE_CALLER
    if not (hosted.is_file() and _takes_input(hosted.read_text(encoding="utf-8"), "workflow_call", "tool")):
        return OPERATE_CALLER
    for path in sorted(hosted.parent.iterdir()):
        if path != hosted and path.suffix in (".yml", ".yaml") and _LOCAL_OPERATE.search(path.read_text("utf-8")):
            return path.relative_to(root)
    return OPERATE_CALLER


_LOCAL_OPERATE = re.compile(rf"^\s+uses:\s*\./\.github/workflows/{re.escape(OPERATE_CALLER.name)}\b", re.MULTILINE)


def _operate(policy: Policy, hold: Hold, root: Path, caller: Path) -> Check | None:
    """The operate caller (relative to root), only when an environment is promoted, has a
    health URL, or declares probes (D-9): it runs on a schedule, writes deployment statuses,
    and starts deploy workflows; contents: write only where a push environment sets health,
    whose rollback moves a branch (spec 125)"""
    used = [e.name for e in policy.environments.values() if e.source is not None or e.health or e.probes]
    if not used:
        return None
    probed = any(e.probes for e in policy.environments.values())
    keys = "from, health, or probes" if probed else "from or health"
    why = f"{', '.join(used)} {'uses' if len(used) == 1 else 'use'} {keys}"
    if not (root / caller).is_file():
        detail = f"{why}, but no {caller} runs shipmill operate: `{cli_command()} init --operate` writes it"
        return Check("WARN", "operate", detail)
    text = (root / caller).read_text(encoding="utf-8")
    if _job_grants(text, "operate.yml", "deployments") is None:
        return Check("WARN", "operate", f"{why}, but no job in {caller} calls shipmill's operate.yml")
    needed = ["deployments", "actions"]
    proposes = any(policy.autonomy.configured(s) is Autonomy.PROPOSE for s in policy.autonomy.stages())
    if proposes or hold.on or policy.incident_label:
        # the proposal issue a deploy under propose or the hold opens, and the incident a
        # failing environment with a health URL, or one whose probes answer differently, opens
        needed.append("issues")
    if policy.push_health:
        # spec 125, D-9: a push environment's rollback moves shipmill/rollback/<env>, a branch
        needed.append("contents")
    missing = [f"{name}: write" for name in needed if not _job_grants(text, "operate.yml", name)]
    if missing:
        return Check("WARN", "operate", f"the job in {caller} that calls operate.yml lacks {', '.join(missing)}")
    detail = f"{caller} runs shipmill operate with {', '.join(needed)}: write"
    if policy.incident_label:
        held = ", ".join(lane for lane in Lane if lane in policy.blocker_lanes)
        if any(e.health for e in policy.environments.values()):
            detail += (
                f"; rolls back after {policy.operate.rollback_after} failed checks in a row and opens an"
                f" incident labelled {policy.incident_label!r}, which holds {held}"
            )
        else:  # probes and no health URL: only a compare opens one (spec 084)
            detail += (
                f"; rolls back and opens an incident labelled {policy.incident_label!r} when an environment"
                f" answers differently than the previous release, which holds {held}"
            )
    return Check("PASS", "operate", detail)


_JOB = re.compile(r"^  (?P<name>[\w-]+):[ \t]*(?:#.*)?$", re.MULTILINE)


def _job_grants(text: str, workflow: str, permission: str) -> bool | None:
    """Whether the caller's job that calls shipmill's workflow grants `<permission>: write`;
    None when no job calls it. A text check, not a YAML parse: a job runs to the next
    two-space key"""
    starts = [m.start() for m in _JOB.finditer(text)] + [len(text)]
    for start, end in zip(starts, starts[1:], strict=False):
        job = text[start:end]
        if re.search(rf"^\s+uses:\s*\S*\.github/workflows/{re.escape(workflow)}\b", job, re.MULTILINE):
            grant = rf"^\s+(?:{permission}:\s*write|permissions:\s*write-all)\b"
            return re.search(grant, job, re.MULTILINE) is not None
    return None


def _landing(
    root: Path, policy: Policy, caller: str, stable: list[Version], repo: str | None, reader: RulesReader | None
) -> list[Check]:
    """Spec 054's landing row: the default branch, and release/<series> of the newest stable
    tag with a hotfix lane, read for rules that refuse land's push, and the tag rulesets that
    match the next release tag; a failed read is a WARN, never a crash. Before them, the local
    land job's copy when the release workflow calls it (spec 121)"""
    branches = [Branch(policy.branch, release=False)]
    if Lane.HOTFIX in policy.lanes and stable:
        branches.append(Branch(f"release/{max(stable).series}", release=True))
    next_tag = max(stable).bump(Part.PATCH).tag if stable else Version(0, 1, 0).tag
    app_id, agents_app = policy.land_app_id, None if policy.agents is None else policy.agents.app_id
    text = _uncommented(caller)
    copy = copy_check(root) if calls_local_land(text) else None
    found = Landing(
        repo,
        policy.branch,
        tuple(branches),
        next_tag,
        land_environment(text),
        app_id,
        opts_in_to_bot_land(text),
        copy,
        release_app=policy.release_app_id is not None,
        agents_app=agents_app if agents_app != app_id else None,
    )
    return [Check(status, LANDING, detail) for status, detail in landing_checks(found, reader)]


def _work_branch(git: Git) -> Check:
    """Asks origin itself, as prepare does: a shallow, single-branch, or stale clone's
    refs/remotes don't show every branch on origin"""
    work = f"{WORK_PREFIX}<tag>"
    if not git.ok("remote", "get-url", REMOTE):
        return Check("WARN", "work branch", f"no '{REMOTE}' remote to ask for a branch '{BLOCKING_BRANCH}'")
    try:
        on_origin = git.remote_branch(BLOCKING_BRANCH) is not None
    except ReleaseError as exc:
        return Check("WARN", "work branch", f"can't ask {REMOTE} for a branch '{BLOCKING_BRANCH}': {exc}")
    if on_origin:
        return Check("FAIL", "work branch", blocked(work))
    if git.ok("show-ref", "--verify", "-q", f"refs/heads/{BLOCKING_BRANCH}"):
        detail = f"a local branch '{BLOCKING_BRANCH}' would block the work branch {work} once pushed to {REMOTE}"
        return Check("WARN", "work branch", detail)
    return Check("PASS", "work branch", f"no branch '{BLOCKING_BRANCH}' on {REMOTE} to block {work}")


def _default_branch(git: Git, branch: str | None, repo: str | None) -> Check | None:
    """#694: GitHub's default branch against the config's branch, asked of origin itself as
    _work_branch asks, so it adds no gh read; None without a config's branch or an origin
    remote, which _work_branch reports. A differing default is a WARN, since the landing checks
    follow the config's branch: GitHub's pull requests and links still default to its own"""
    if branch is None or not git.ok("remote", "get-url", REMOTE):
        return None
    try:
        default = git.default_branch()
    except ReleaseError as exc:
        return Check("WARN", "default branch", f"can't ask {REMOTE} for its default branch: {exc}")
    if default == branch:
        return Check("PASS", "default branch", f"GitHub's default branch is the policy's branch {branch}")
    fix = f"gh api -X PATCH repos/{repo or '<owner>/<repo>'} -f default_branch={branch}"
    detail = (
        f"GitHub's default branch {default} is not the policy's branch {branch}, so pull requests open"
        f" against {default} by default; make {branch} the default: {fix}"
    )
    return Check("WARN", "default branch", detail)


def checkout_check(git: Git) -> Check | None:
    """#1632: whether HEAD contains the tip of origin's default branch, as the local origin/HEAD
    names it, since the workflows, the config, and pyproject.toml are read from the working
    tree; git alone, no fetch and no GitHub read. None without an origin remote, which
    _work_branch reports; an unset origin/HEAD or a count git can't make is a WARN"""
    if not git.ok("remote", "get-url", REMOTE):
        return None
    try:
        tip = git.run("symbolic-ref", "-q", "--short", f"refs/remotes/{REMOTE}/HEAD").strip()
    except ReleaseError:
        detail = (
            f"{REMOTE}/HEAD is unset, so doctor can't tell whether this checkout is behind {REMOTE}'s"
            f" default branch: git remote set-head {REMOTE} --auto"
        )
        return Check("WARN", "checkout", detail)
    try:
        behind = int(git.run("rev-list", "--count", f"HEAD..{tip}").strip())
    except ReleaseError as exc:
        return Check("WARN", "checkout", f"can't count the commits HEAD is behind {tip}: {exc}")
    if behind == 0:
        return Check("PASS", "checkout", f"HEAD contains {tip}, the default branch as last fetched")
    default = tip.removeprefix(f"{REMOTE}/")
    branch = git.run("branch", "--show-current").strip()
    where = f"branch {branch}" if branch else "a detached HEAD"
    detail = (
        f"{where} is {behind} commit{'' if behind == 1 else 's'} behind {tip}, so the rows read from the"
        f" working tree (workflows, {CONFIG_FILE}, pyproject.toml) describe {git.sha()[:7]}, not {tip}:"
        f" git switch {default} && git pull, or run doctor from a worktree of {tip}"
    )
    return Check("WARN", "checkout", detail)


def _local_sources(pyproject: Path) -> list[str]:
    """The [tool.uv.sources] packages taken from a local path, editable or not"""
    sources = tomllib.loads(pyproject.read_text(encoding="utf-8")).get("tool", {}).get("uv", {}).get("sources", {})
    local = []
    for name, source in sources.items():
        # a package may list several sources, one per marker
        entries = source if isinstance(source, list) else [source]
        if any(isinstance(e, dict) and ("path" in e or e.get("editable")) for e in entries):
            local.append(name)
    return sorted(local)


def _takes_input(text: str, event: str, name: str) -> bool:
    """Whether a workflow's event block declares the input; a text check, not a YAML parse"""
    # the block runs to the first line indented no deeper than the event; a blank line doesn't end it
    m = re.search(
        rf"^(?P<indent>[ \t]*){event}:[ \t]*(?:#.*)?$(?P<body>(?:\n(?:(?P=indent)[ \t]+.*|[ \t]*$))*)", text, re.M
    )
    return m is not None and re.search(rf"^\s+{name}:", m["body"], re.MULTILINE) is not None
