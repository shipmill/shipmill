"""Write a starting policy and the calling workflow into a repository, from what it has:
its CHANGELOG style, its version file, and its default branch; and, unless told not to, the
changelog fragments folder the policy names (spec 013)"""

import copy
import datetime as dt
import json
import re
import tomllib
from dataclasses import dataclass
from pathlib import Path

from shipmill import UVX, cli_command, label_registry, requires
from shipmill.autonomy import DEPLOY_DEFAULT, Autonomy, AutonomyPolicy
from shipmill.config import CONFIG_PATH, config_path, loads
from shipmill.domain.release.caller import CALLER, DOWNSTREAM_CALLER, ENVIRONMENT, OPERATE_CALLER, other_owner
from shipmill.domain.release.caller import land_environment as named_environment
from shipmill.errors import ReleaseError
from shipmill.host.git import Git
from shipmill.land_job import LOCAL_LAND
from shipmill.land_job import text as local_land_text
from shipmill.policy import Policy, Style, Unparsed, VersionFiles
from shipmill.policy import raw as raw_config
from shipmill.policy.upgrade_catalogue import FRAGMENTS, fragments_readme_text
from shipmill.policy.upgrade_edit import append_to_table
from shipmill.requires import Requires
from shipmill.ticks import HOURLY_TICKS, Ticks, needed

BOT_REPO = "shipmill/shipmill"
BOT_REF = "v0"


@dataclass(frozen=True, slots=True)
class RunsOn:
    """The runner the release workflows' jobs run on (spec 015): one label, or a list of
    labels that a runner must all carry, as prepare.yml's, land.yml's, and operate.yml's
    `runs-on` input takes"""

    labels: tuple[str, ...]
    listed: bool

    # a bare YAML scalar can't start with an indicator; a runner label never does
    _INDICATOR = re.compile(r"[-?:,\[\]{}#&*!|>'\"%@`]")
    # a label YAML reads as the string it is when bare; any other (true, null, ~, 123, foo:)
    # would reach the `string` input as a bool, a null, a number, or not parse at all
    _PLAIN = re.compile(r"[A-Za-z][A-Za-z0-9_./-]*")
    _NOT_STRINGS = frozenset({"true", "false", "null", "yes", "no", "on", "off", "y", "n"})

    @classmethod
    def parse(cls, text: str) -> RunsOn:
        """A label, or a JSON list of labels when it starts with `[`"""
        if text.startswith("["):
            try:
                value = json.loads(text)
            except json.JSONDecodeError as exc:
                raise ReleaseError(f"--runs-on {text!r} starts with '[' but isn't JSON: {exc.msg}") from exc
            if not (isinstance(value, list) and value and all(isinstance(v, str) and v for v in value)):
                raise ReleaseError(f"--runs-on {text!r} is not a non-empty JSON list of non-empty strings")
            return cls(tuple(value), listed=True)
        if not text:
            raise ReleaseError("--runs-on '' is empty; name a runner label, or a JSON list of labels")
        if re.search(r"[\s'\",]", text):
            raise ReleaseError(
                f"--runs-on {text!r} is not a runner label: it holds whitespace, a quote, or a comma;"
                ' for several labels pass a JSON list, such as \'["self-hosted", "linux"]\''
            )
        if cls._INDICATOR.match(text):
            raise ReleaseError(f"--runs-on {text!r} is not a runner label: it starts with {text[0]!r}")
        return cls((text,), listed=False)

    def yaml(self) -> str:
        """The input's value in release.yml: a label bare, a list as compact JSON in single quotes,
        since an unquoted list would reach the workflow as a YAML sequence, not a string; a label
        YAML would read as something else is single-quoted too"""
        if not self.listed:
            label = self.labels[0]
            if self._PLAIN.fullmatch(label) and label.lower() not in self._NOT_STRINGS:
                return label
            return "'" + label.replace("'", "''") + "'"
        return "'" + json.dumps(list(self.labels), separators=(",", ":")).replace("'", "''") + "'"


@dataclass(frozen=True, slots=True)
class Detected:
    name: str
    branch: str
    style: Style
    version_files: VersionFiles


def detect(root: Path) -> Detected:
    name = root.resolve().name
    version_files = VersionFiles.NONE
    pyproject = root / "pyproject.toml"
    git = Git(root)
    if pyproject.is_file():
        project = tomllib.loads(pyproject.read_text(encoding="utf-8")).get("project", {})
        name = str(project.get("name", name))
        # a version the tags never carried (a 0.0.0 placeholder) is not where releases live
        tagged = {str(t.version) for t in git.tags()}
        if "version" in project and (not tagged or str(project["version"]) in tagged):
            version_files = VersionFiles.PYPROJECT
    changelog = root / "CHANGELOG.md"
    if not changelog.is_file():
        raise ReleaseError("no CHANGELOG.md, whose Unreleased section shipmill releases; add one first")
    text = changelog.read_text(encoding="utf-8")
    if "## [Unreleased]" in text:
        style = Style.KEEP_A_CHANGELOG
    elif "## Unreleased" in text:
        style = Style.DASH
    else:
        raise ReleaseError("CHANGELOG.md has no '## [Unreleased]' or '## Unreleased' heading")
    if git.ok("symbolic-ref", "--quiet", "refs/remotes/origin/HEAD"):
        branch = git.run("symbolic-ref", "--short", "refs/remotes/origin/HEAD").strip().removeprefix("origin/")
    elif git.ok("symbolic-ref", "--quiet", "HEAD"):
        branch = git.run("symbolic-ref", "--short", "HEAD").strip()
    else:
        branch = "main"
    return Detected(name, branch, style, version_files)


_DEFAULTS = AutonomyPolicy()  # the parser's defaults, which init writes out (S-040-16)
_BARE_KEY = re.compile(r"[A-Za-z0-9_-]+")


def _level_line(key: str, level: Autonomy, does: str) -> str:
    """An [autonomy] line at its level, with a comment naming the three levels"""
    return f'{key} = "{level}"'.ljust(35) + f" # {' | '.join(a.value for a in Autonomy)}: {does}"


def _deploy_key(environment: str) -> str:
    """deploy.<env> as a TOML dotted key, the environment quoted when it isn't a bare key"""
    return f"deploy.{environment if _BARE_KEY.fullmatch(environment) else json.dumps(environment)}"


def policy_text(d: Detected, fragments: bool = True) -> str:
    """The starting policy; fragments: it sets [changelog] fragments (spec 013)"""
    folder = (
        "# Each pull request adds its entry as a file in this folder instead of editing the CHANGELOG;\n"
        f'# a stable release writes them into its section and deletes them\nfragments = "{FRAGMENTS}"\n'
        if fragments
        else ""
    )
    if d.style is Style.KEEP_A_CHANGELOG:
        bump = (
            '[bump]\nfrom = "headings"\nmajor = ["Breaking"]\n'
            'minor = ["Added", "Changed", "Deprecated", "Removed"]\npatch = ["Fixed", "Security"]\n'
        )
    else:
        bump = (
            "# A change under these paths since the last stable tag makes a minor release; anything\n"
            "# else a patch. fnmatch patterns, where * also matches /\n"
            '[bump]\nfrom = "paths"\nminor_paths = ["src/*"]\n'
        )
    after = ""
    if d.version_files is VersionFiles.PYPROJECT:
        after = (
            "\n# Commands run after the version is written, before the commit; a failure stops the release\n"
            'after_stamp = ["uv lock --check"]\n'
        )
    return f'''# shipmill reads this file on every run: https://github.com/{BOT_REPO}
# The oldest shipmill this file is written for; an older one stops and says how to update
requires = "{Requires.series(requires.running())}"
name = "{d.name}"

# off: do nothing; dry-run: show the release commit it would make; release: release
mode = "dry-run"
branch = "{d.branch}"

# pyproject: [project] version in pyproject.toml and uv.lock; none: tags and CHANGELOG only
version_files = "{d.version_files}"
{after}
[changelog]
path = "CHANGELOG.md"
style = "{d.style}"
{folder}
{bump}
[gates]
# An open issue with this label holds the listed lanes
blocker_label = "{label_registry.BLOCKER}"
blocker_lanes = ["rc", "stable"]
# Inclusive UTC date ranges when the listed lanes hold, such as "2026-12-24..2027-01-02"
freeze = []
freeze_lanes = ["dev", "rc", "stable"]

# Each lane releases when one of its triggers is due and no gate holds it; every lane can
# also be started by hand. One run releases one lane, in the order hotfix, stable, rc, dev.

# [lanes.dev]                       # X.Y.Z.devN after every batch of merges
# quiet_minutes = 30
# dispatch = ["publish.yml"]

# [lanes.rc]                        # X.Y.ZrcN for people who try a change first, by hand or on a schedule
# schedule = ["Mon-Fri 07:00 UTC"]
# github_release = true

[lanes.stable]                      # X.Y.Z after every batch of merges; a breaking change waits for you
quiet_minutes = 30
github_release = true

[lanes.hotfix]                      # X.Y.(Z+1) from release/X.Y with chosen PRs, by hand only
github_release = true

# Environments a release deploys to. The workflow runs on workflow_dispatch with `tag` and
# `environment` inputs, and its job sets `environment: ${{{{ inputs.environment }}}}`, so
# GitHub records a deployment for each run. With from or health, run
# `{UVX} init --operate`:
# its workflow checks health every 10 minutes and promotes after the bake.
# [environments.staging]
# lane = "stable"                   # deploy every release of this lane when it lands
# workflow = "deploy.yml"
# health = "https://staging.example.com/health"
#
# [environments.production]
# from = "staging"                  # promoted from staging once it baked there
# workflow = "deploy.yml"
# health = "https://example.com/health"
# bake_minutes = 60                 # how long staging stays healthy before promotion

# Lines a release rewrites besides the version files; each pattern matches exactly once.
# The replacement can use {{name}}, {{version}}, {{semver}}, {{minor}} (X.Y), and {{date}}.
# [[version_lines]]
# file = "README.md"
# pattern = '{d.name} v\\d+\\.\\d+\\.\\d+'
# replace = "{d.name} v{{version}}"

# How far shipmill goes by itself at each stage: observe (report only), propose (open an issue
# saying what it would do; a person does it), or act. An open issue labelled shipmill-hold
# turns every act into propose until it is closed. intake is observe or propose, never act:
# under propose it still groups the requests and files the opportunities, and the
# maintainer's accept or decline is the one step left to a person.
[autonomy]
{_level_line("release", _DEFAULTS.release, "cut the release a lane is due")}

# What the gate starts a Claude Code session for; shipmill-setup writes this section with you.
# [agents]
# prompt = "/shipmill:github-issue-triage {{repo}} triage the new issues; do not merge"
# plugin = "host"  # each person installs the plugin; "repo" enables it in .claude/settings.json for everyone
'''


def caller_text(
    d: Detected,
    ci: str,
    runs_on: RunsOn | None = None,
    ticks: Ticks = HOURLY_TICKS,
    land_environment: str | None = None,
    local_land: bool = False,
) -> str:
    """The Release workflow; runs_on: the runner prepare.yml's and land.yml's jobs run on,
    which without it stay on their default, ubuntu-latest; ticks: the schedule the policy
    needs, the hourly tick by default (spec 015); land_environment: the environment whose
    SHIPMILL_LAND_KEY the land job pushes the protected branches with, as the App (spec 054);
    local_land: the land job calls the local land job, .github/workflows/shipmill-land.yml,
    in place of shipmill's land.yml (spec 121)"""
    uses = f"{BOT_REPO}/.github/workflows"
    land_uses = f"./{LOCAL_LAND.as_posix()}" if local_land else f"{uses}/land.yml@{BOT_REF}"
    runner = "" if runs_on is None else f"\n      runs-on: {runs_on.yaml()}"
    # a called workflow reads no secret, its environment's SHIPMILL_LAND_KEY included, unless
    # the caller passes it (#1180)
    land = (
        ""
        if land_environment is None
        else f"\n      land-environment: {land_environment}"
        "\n    secrets: inherit # the land job reads SHIPMILL_LAND_KEY"
    )
    return f"""name: Release

# shipmill: https://github.com/{BOT_REPO}. The policy in
# .github/shipmill.toml decides what releases and when; this file only wires
# shipmill's workflows to this repository's CI.

on:
  push:
    branches: [{d.branch}]
{ticks.yaml()}  workflow_dispatch:
    inputs:
      lane:
        description: "policy: follow the policy; a lane: release it now, skipping triggers but not gates"
        type: choice
        options: [policy, dev, rc, stable, hotfix]
        default: policy
      dry-run:
        description: "Show the release commit, push nothing"
        type: boolean
        default: true
      hotfix-prs:
        description: "hotfix: merged pull requests to ship, such as 12,15"
        type: string
        default: ""
      hotfix-from:
        description: "hotfix: the stable tag to fix; empty takes the latest"
        type: string
        default: ""

permissions:
  contents: read

jobs:
  prepare:
    uses: {uses}/prepare.yml@{BOT_REF}
    with:
      lane: ${{{{ inputs.lane != 'policy' && inputs.lane || '' }}}}
      dry-run: ${{{{ inputs.dry-run || false }}}}
      hotfix-prs: ${{{{ inputs.hotfix-prs || '' }}}}
      hotfix-from: ${{{{ inputs.hotfix-from || '' }}}}{runner}
    permissions:
      contents: write # pushes the release commit's work branch
      issues: write # blockers and milestones; opens the issue a hold or release = "propose" leads to
      pull-requests: read # a hotfix's merge commits
      actions: read # replaces a work branch a cancelled run left, once no other run owns it

  ci:
    needs: prepare
    if: needs.prepare.outputs.sha != ''
    uses: ./.github/workflows/{ci}
    with:
      ref: ${{{{ needs.prepare.outputs.sha }}}}

  land:
    needs: [prepare, ci]
    if: always() && needs.prepare.outputs.sha != ''
    uses: {land_uses}
    with:
      ci-result: ${{{{ needs.ci.result }}}}
      lane: ${{{{ needs.prepare.outputs.lane }}}}
      version: ${{{{ needs.prepare.outputs.version }}}}
      sha: ${{{{ needs.prepare.outputs.sha }}}}
      base: ${{{{ needs.prepare.outputs.base }}}}{runner}{land}
    permissions:
      contents: write # main, release branches, tags, and releases
      actions: write # starts the lane's dispatch workflows
      issues: write # closes the issue release = "propose" opens, and proposes config upgrades
"""


_CONTENTS_READ = "contents: read # the config and the release tags"
_CONTENTS_WRITE = "contents: write # moves shipmill/rollback/<env> for a push environment's rollback"


def operate_caller_text(rollback_branch: bool = False, runs_on: RunsOn | None = None) -> str:
    """The operate caller; rollback_branch: a push environment sets health, so its rollback
    moves shipmill/rollback/<env> and the job needs contents: write (spec 125, D-9, D-143);
    runs_on: the runner operate.yml's job runs on, which without it stays on its default,
    ubuntu-latest (#2275)"""
    uses = f"{BOT_REPO}/.github/workflows"
    contents = _CONTENTS_WRITE if rollback_branch else _CONTENTS_READ
    runner = "" if runs_on is None else f"\n      runs-on: {runs_on.yaml()}"
    return f"""name: Operate

# shipmill: https://github.com/{BOT_REPO}. Every 10 minutes shipmill operate checks the
# health of each environment in .github/shipmill.toml, records it as GitHub deployment
# statuses, promotes a release once its source environment baked it, and rolls back an
# environment that fails its checks, opening an incident issue. Approve a deploy that waits
# on a proposal issue with: gh workflow run operate.yml -f approve=<environment> -f
# dry-run=false; a proposed rollback with -f approve-rollback=<environment> instead

on:
  schedule:
    - cron: "*/10 * * * *"
  workflow_dispatch:
    inputs:
      approve:
        description: "Deploy the tag proposed for this environment, once"
        type: string
        default: ""
      approve-rollback:
        description: "Start the rollback an incident proposes for this environment, once"
        type: string
        default: ""
      dry-run:
        description: "Show what it would do, change nothing"
        type: boolean
        default: true

permissions:
  contents: read

jobs:
  operate:
    uses: {uses}/operate.yml@{BOT_REF}
    with:
      approve: ${{{{ inputs.approve || '' }}}}
      approve-rollback: ${{{{ inputs.approve-rollback || '' }}}}
      dry-run: ${{{{ inputs.dry-run || false }}}}{runner}
    permissions:
      {contents}
      deployments: write # reads deployments and records health as their statuses
      actions: write # starts the deploy workflows
      issues: write # the hold, the issue a deploy under propose or the hold opens, and incidents
"""


def downstream_caller_text() -> str:
    """The Downstream tests workflow, which runs each [downstream] repository's tests on a
    pull request through shipmill's downstream.yml (spec 032)"""
    uses = f"{BOT_REPO}/.github/workflows"
    return f"""name: Downstream tests

# shipmill: https://github.com/{BOT_REPO}. On each pull request shipmill starts the test
# workflow of every repository in .github/shipmill.toml's [downstream] and writes its result
# as a check named "downstream: <name>". A fork's pull request waits for a person, who starts
# it for the head SHA they read: gh workflow run downstream.yml -f pr=<N> -f sha=<head SHA>

on:
  pull_request_target:
    types: [opened, synchronize, reopened]
  workflow_dispatch:
    inputs:
      pr: {{description: "pull request to test", required: true, type: number}}
      sha: {{description: "the head SHA you read; the run refuses any other", required: true, type: string}}
      collect: {{description: "set by shipmill: the head SHA to collect results for", type: string, default: ""}}
permissions:
  actions: write          # start this workflow's collect run
  checks: write           # write one check per downstream on the pull request's head
  contents: read
  pull-requests: read
jobs:
  downstream:
    uses: {uses}/downstream.yml@{BOT_REF}
    with:
      pr: ${{{{ github.event.pull_request.number || inputs.pr }}}}
      sha: ${{{{ inputs.sha }}}}
      collect: ${{{{ inputs.collect }}}}
    secrets:
      downstream-key: ${{{{ secrets.SHIPMILL_DOWNSTREAM_KEY }}}}
"""


@dataclass(frozen=True, slots=True)
class Initialized:
    written: tuple[Path, ...]


def init(
    root: Path,
    ci: str,
    force: bool,
    fragments: bool = True,
    runs_on: RunsOn | None = None,
    today: dt.date | None = None,
    land_as_app: bool = False,
) -> Initialized:
    """Write .github/shipmill.toml and the caller workflow, and with fragments the fragments
    folder's README.md (spec 013); runs_on: the caller passes it as the release workflows'
    runner, and its schedule is the one the written policy needs from today, by default the
    UTC date (spec 015). The policy or the caller already there refuses without force; with
    force, they are overwritten. A README.md already in the folder is kept. land_as_app
    refuses before any write: the policy init writes names no App to land as (spec 054)"""
    d = detect(root)
    policy = policy_text(d, fragments)
    parsed = Policy.parse(loads(policy, str(CONFIG_PATH)), CONFIG_PATH.name)
    environment = land_as(parsed, land_as_app, "the policy init writes")
    ticks = needed(parsed, today or _today())
    files = [(root / CONFIG_PATH, policy), (root / CALLER, caller_text(d, ci, runs_on, ticks, environment))]
    present = [path for path, _ in files if path.exists()]
    if present and not force:
        names = ", ".join(str(p.relative_to(root)) for p in present)
        raise ReleaseError(f"{names} {'exists' if len(present) == 1 else 'exist'}; pass --force to overwrite")
    readme = root / FRAGMENTS / "README.md"
    if fragments and not readme.exists():
        files.append((readme, fragments_readme_text(d.style)))
    for path, text in files:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    return Initialized(tuple(path for path, _ in files))


def land_as(policy: Policy, land_as_app: bool, which: str, caller: str = "") -> str | None:
    """The environment the caller's land job names under `--land-as-app`, None without it: the
    one the release workflow there, caller, names already (S-172-8), else shipmill-land. The
    opt-in needs an App to land as, in [release] app_id or [agents] app_id, one of which
    `which` policy must set (spec 054, S-172-7)"""
    if not land_as_app:
        return None
    if policy.land_app_id is None:
        raise ReleaseError(
            f"--land-as-app lands as the App in [release] app_id, else [agents] app_id, but {which} sets no"
            f" [agents] app_id and no [release] app_id; set one in {CONFIG_PATH}, then run"
            f" `{cli_command()} init --caller --land-as-app --force`. Nothing was written"
        )
    return named_environment(caller) or ENVIRONMENT


@dataclass(frozen=True, slots=True)
class CallerWritten:
    """What init --caller wrote; unused_local_land: the checkout holds the local land job,
    which the release workflow it wrote doesn't call (S-121-6); environment: the one its land
    job names, None without --land-as-app"""

    written: tuple[Path, ...]
    unused_local_land: bool
    environment: str | None


def init_caller(
    root: Path,
    ci: str,
    force: bool,
    runs_on: RunsOn | None = None,
    today: dt.date | None = None,
    land_as_app: bool = False,
    repo: str | None = None,
) -> CallerWritten:
    """Write only the caller workflow, from the policy already in .github/shipmill.toml, so
    its schedule follows an edited policy (spec 015); a policy that isn't there or doesn't
    load refuses, and so does land_as_app with a policy that names no App to land as
    (spec 054). repo: origin's owner/name; under land_as_app, one whose owner isn't shipmill gets
    the local land job too, .github/workflows/shipmill-land.yml, which its land job calls
    (spec 121). A file already there refuses without force, before anything is written"""
    policy = Policy.load(config_path(root))
    there = root / CALLER
    named = there.read_text(encoding="utf-8") if there.is_file() else ""
    environment = land_as(policy, land_as_app, str(CONFIG_PATH), named)
    local = environment is not None and other_owner(repo) is not None
    d = Detected(policy.name, policy.branch, policy.style, policy.version_files)
    text = caller_text(d, ci, runs_on, needed(policy, today or _today()), environment, local_land=local)
    files = [(root / CALLER, text)] + ([(root / LOCAL_LAND, local_land_text())] if local else [])
    present = [path for path, _ in files if path.exists()]
    if present and not force:
        names = ", ".join(str(p.relative_to(root)) for p in present)
        raise ReleaseError(f"{names} {'exists' if len(present) == 1 else 'exist'}; pass --force to overwrite")
    for path, content in files:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
    return CallerWritten(tuple(path for path, _ in files), not local and (root / LOCAL_LAND).is_file(), environment)


def _today() -> dt.date:
    return dt.datetime.now(dt.UTC).date()


def init_operate(root: Path, force: bool, runs_on: RunsOn | None = None) -> tuple[Path, ...]:
    """Write the operate caller, for a repository whose environments use from or health, and
    add to the policy's [autonomy] each operate stage it doesn't set, at its default: rollback,
    and deploy.<env> for each environment (S-040-16). A policy that isn't there or doesn't load
    refuses, and so does a caller already there without force, before anything is written; the
    rest of the policy stays byte for byte. The job gets contents: write only where a push
    environment sets health, the grant doctor's operate row asks for (#2323); runs_on: the
    caller passes it as operate.yml's runner (#2275)"""
    config = config_path(root)
    policy = Policy.load(config)
    path = root / OPERATE_CALLER
    if path.exists() and not force:
        raise ReleaseError(f"{OPERATE_CALLER} exists; pass --force to overwrite")
    text = config.read_bytes().decode("utf-8")
    edited = _with_operate_autonomy(text, sorted(policy.environments))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(operate_caller_text(policy.push_health, runs_on), encoding="utf-8")
    if edited == text:
        return (path,)
    config.write_bytes(edited.encode("utf-8"))
    return (path, config)


def _with_operate_autonomy(text: str, environments: list[str]) -> str:
    """The policy with rollback and each environment's deploy.<env> added to [autonomy] at
    their defaults where it doesn't set them: after its body, or as a new [autonomy] at the end
    without one. An edit that wouldn't mean exactly those keys more refuses, naming the lines"""
    raw = loads(text, str(CONFIG_PATH))
    expected = copy.deepcopy(dict(raw))
    table = expected.setdefault("autonomy", {})
    deploy = table.get("deploy", {})
    added: list[str] = []
    if "rollback" not in table:
        table["rollback"] = _DEFAULTS.rollback.value
        added.append(_level_line("rollback", _DEFAULTS.rollback, "roll back an environment that fails its checks"))
    # into an [autonomy.deploy] table when the policy has one, as its own keys; else dotted under [autonomy]
    nested = _has_table(text, "autonomy.deploy")
    environments_added: list[str] = []
    for name in (n for n in environments if n not in deploy):
        deploy[name] = DEPLOY_DEFAULT.value
        key = _deploy_key(name).removeprefix("deploy.") if nested else _deploy_key(name)
        environments_added.append(_level_line(key, DEPLOY_DEFAULT, f"deploy a release to {name}"))
    if deploy:
        table["deploy"] = deploy
    if not added and not environments_added:
        return text
    edited: str | None = text
    if nested and environments_added:
        edited = append_to_table(text, "autonomy.deploy", environments_added)
    else:
        added += environments_added
    if edited is not None and added and "autonomy" in raw:
        edited = append_to_table(edited, "autonomy", added)
    elif edited is not None and added:
        newline = "\r\n" if "\r\n" in edited else "\n"
        ending = "" if not edited or edited.endswith("\n") else newline
        edited = edited + ending + newline + newline.join(["[autonomy]", *added]) + newline
    if edited is None or _parses_to(edited) != expected:
        lines = "; ".join([*added, *(environments_added if nested else [])])
        raise ReleaseError(f"can't add {lines} to [autonomy] in {CONFIG_PATH}; add them by hand")
    return edited


def _has_table(text: str, table: str) -> bool:
    """Whether the text has exactly one header line for the table"""
    return append_to_table(text, table, []) is not None


def _parses_to(text: str) -> dict[str, object] | None:
    try:
        return dict(raw_config(text))  # R-14: the config's edit, read raw
    except Unparsed:
        return None


def init_downstream(root: Path, force: bool) -> Path:
    """Write only the downstream caller (spec 032), for a policy that has [downstream]; a
    policy that isn't there, doesn't load, or has no [downstream] refuses, and so does a
    caller already there without force"""
    policy = Policy.load(config_path(root))
    if policy.downstream is None:
        raise ReleaseError(
            f"{CONFIG_PATH} has no [downstream] section naming the repositories to test; add it before"
            f" writing {DOWNSTREAM_CALLER}"
        )
    path = root / DOWNSTREAM_CALLER
    if path.exists() and not force:
        raise ReleaseError(f"{DOWNSTREAM_CALLER} exists; pass --force to overwrite")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(downstream_caller_text(), encoding="utf-8")
    return path
