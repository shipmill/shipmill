"""The starting `.github/shipmill.toml` `init` writes from what a repository has, and the operate stages
`init --operate` adds to its [autonomy] (S-040-16)"""

import copy
import json
import re

from shipmill import UVX
from shipmill.domain.errors import ShipmillError
from shipmill.domain.items.label import BLOCKER
from shipmill.policy import Unparsed, requires
from shipmill.policy import raw as raw_config
from shipmill.policy.autonomy import DEPLOY_DEFAULT, Autonomy, AutonomyPolicy
from shipmill.policy.callers import BOT_REPO, Detected
from shipmill.policy.release import Style, VersionFiles
from shipmill.policy.requires import Requires
from shipmill.policy.table import CONFIG_PATH, loads
from shipmill.policy.upgrade_catalogue import FRAGMENTS
from shipmill.policy.upgrade_edit import append_to_table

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
blocker_label = "{BLOCKER}"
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


def with_operate_autonomy(text: str, environments: list[str]) -> str:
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
        raise ShipmillError(f"can't add {lines} to [autonomy] in {CONFIG_PATH}; add them by hand")
    return edited


def _has_table(text: str, table: str) -> bool:
    """Whether the text has exactly one header line for the table"""
    return append_to_table(text, table, []) is not None


def _parses_to(text: str) -> dict[str, object] | None:
    try:
        return dict(raw_config(text))  # R-14: the config's edit, read raw
    except Unparsed:
        return None
