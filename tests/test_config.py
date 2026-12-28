# ruff: noqa: E501 (each message is pinned whole, as the user reads it)
"""Every refusal of the config file, byte for byte: each section is read through one
strict Table, and these messages are what a user sees when their config is wrong"""

import re
import subprocess
import sys
import tomllib
from collections.abc import Callable
from pathlib import Path

import pytest

from shipmill.commands._doctor.row import Row
from shipmill.deprecations import warnings
from shipmill.domain.errors import ShipmillError
from shipmill.domain.measures.drift import Series
from shipmill.domain.release.version import Part
from shipmill.ops.classify import _changelog as classify_changelog
from shipmill.policy import BumpFrom, HooksConfig, Lane, NoticesConfig, Policy, Style, VersionFiles
from shipmill.policy.agents import AgentsConfig
from shipmill.policy.table import CONFIG_PATH, Table, branch_in
from shipmill.policy.trends import TrendsConfig

from .conftest import POLICY, Repo
from .doctoring import a_row, doctor

TOP = 'name = "demo"\n'
CHANGELOG = '[changelog]\nstyle = "keep-a-changelog"\n'
BUMP = '[bump]\nfrom = "headings"\n'
HEADINGS = 'major = ["Breaking"]\nminor = ["Added", "Changed"]\npatch = ["Fixed"]\n'
VERSION_LINE = '[[version_lines]]\nfile = "README.md"\npattern = \'demo \\S+$\'\nreplace = "demo {version}"\n'
STAGING = '\n[environments.staging]\nlane = "rc"\nworkflow = "deploy.yml"\n'

type Change = tuple[str, str]  # (old, new): replace old, which occurs once; an empty old appends new


def top(line: str) -> list[Change]:
    return [(TOP, TOP + line + "\n")]


def add(text: str) -> list[Change]:
    return [("", text)]


def apply(text: str, changes: list[Change]) -> str:
    for old, new in changes:
        if old:
            assert text.count(old) == 1, old
            text = text.replace(old, new)
        else:
            text += new
    return text


CASES: dict[str, list[Change]] = {
    # the top level
    "top unknown key": top("colour = 1"),
    "top name required": [(TOP, "")],
    "top name a string": [(TOP, "name = 1\n")],
    "top mode enum": [('mode = "release"', 'mode = "on"')],
    "top version_files enum": [('version_files = "pyproject"', 'version_files = "setup"')],
    "top after_stamp a list": top('after_stamp = "x"'),
    "top after_stamp non-empty strings": top('after_stamp = [""]'),
    "top after_stamp empty command": top('after_stamp = ["  "]'),
    "top after_stamp unclosed quote": top("after_stamp = ['uv lock \"--check']"),
    "top version_files required": [('version_files = "pyproject"\n', "")],
    "top branch an option": [('branch = "main"', 'branch = "--upload-pack=touch x;git-upload-pack"')],
    # [changelog]
    "changelog unknown key": [(CHANGELOG, CHANGELOG + "colour = 1\n")],
    "changelog fragments a string": [(CHANGELOG, CHANGELOG + "fragments = 1\n")],
    "changelog fragments absolute": [(CHANGELOG, CHANGELOG + 'fragments = "/tmp/changelog.d"\n')],
    "changelog fragments outside": [(CHANGELOG, CHANGELOG + 'fragments = "../changelog.d"\n')],
    "changelog fragments trailing slash": [(CHANGELOG, CHANGELOG + 'fragments = "changelog.d/"\n')],
    "changelog fragments empty": [(CHANGELOG, CHANGELOG + 'fragments = ""\n')],
    "changelog style enum": [('style = "keep-a-changelog"', 'style = "plain"')],
    "changelog required": [(CHANGELOG, "")],
    "changelog a table": [(CHANGELOG, ""), (TOP, TOP + "changelog = 1\n")],
    "changelog path a string": [(CHANGELOG, CHANGELOG + "path = 1\n")],
    # [bump]
    "bump unknown key": [(BUMP, BUMP + "colour = 1\n")],
    "bump from enum": [('from = "headings"', 'from = "titles"')],
    "bump heading twice": [('patch = ["Fixed"]', 'patch = ["Added"]')],
    "bump no headings": [(HEADINGS, "")],
    "bump headings a list": [('patch = ["Fixed"]', 'patch = "Fixed"')],
    "bump paths unknown key": [('from = "headings"', 'from = "paths"\nminor_paths = ["src"]')],
    "bump paths required": [('from = "headings"', 'from = "paths"'), (HEADINGS, "")],
    "bump paths empty": [('from = "headings"', 'from = "paths"\nminor_paths = []'), (HEADINGS, "")],
    "bump required": [(BUMP + HEADINGS, "")],
    # [gates]
    "gates unknown key": add("\n[gates]\ncolour = 1\n"),
    "gates blocker_lanes enums": add('\n[gates]\nblocker_lanes = ["beta"]\n'),
    "gates freeze strings": add("\n[gates]\nfreeze = 1\n"),
    "gates veto_lanes enums": add('\n[gates]\nveto_lanes = ["beta"]\n'),
    "gates veto_lanes a list": add('\n[gates]\nveto_lanes = "rc"\n'),
    "gates veto_lanes hotfix": add('\n[gates]\nveto_lanes = ["rc", "hotfix"]\n'),
    "gates a table": top("gates = 1"),
    # [publish], [bot]
    "publish unknown key": add("\n[publish]\ncolour = 1\n"),
    "publish tag_message a string": add("\n[publish]\ntag_message = 1\n"),
    "publish tag_message placeholder": add('\n[publish]\ntag_message = "{nme} {version}"\n'),
    "publish release_title placeholder": add('\n[publish]\nrelease_title = "{name"\n'),
    "bot unknown key": add("\n[bot]\ncolour = 1\n"),
    "bot email a string": add("\n[bot]\nemail = 1\n"),
    # [lanes]
    "lanes unknown lane": [("[lanes.dev]", "[lanes.beta]")],
    "lanes stable promotes without rc": [('[lanes.rc]\nschedule = ["daily 07:00 UTC"]\ngithub_release = true\n', "")],
    "lanes none": [(POLICY[POLICY.index("[lanes.dev]") : POLICY.index("[[version_lines]]")], "[lanes]\n\n")],
    "lanes required": [(POLICY[POLICY.index("[lanes.dev]") : POLICY.index("[[version_lines]]")], "")],
    "lane hotfix unknown key": [("[lanes.hotfix]\n", "[lanes.hotfix]\nschedule = ['Mon 07:00 UTC']\n")],
    "lane dev unknown key": [("quiet_minutes = 30", "quiet_minutes = 30\nmarker = 'a'")],
    "lane quiet range": [("quiet_minutes = 30", "quiet_minutes = 301")],
    "lane quiet not a bool": [("quiet_minutes = 30", "quiet_minutes = true")],
    "lane promote_from": [('promote_from = "rc"', 'promote_from = "dev"')],
    "lane marker": [("[lanes.rc]\n", "[lanes.rc]\nmarker = 'c'\n")],
    "lane dispatch": [('dispatch = ["publish.yml"]', 'dispatch = ["../x.yml"]')],
    "lane schedule absolute zone": [('schedule = ["daily 07:00 UTC"]', 'schedule = ["Mon 07:00 /UTC"]')],
    "lane milestone a bool": [("quiet_minutes = 30", "quiet_minutes = 30\nmilestone = 1")],
    "lane a table": [("[lanes.dev]\nquiet_minutes = 30\n", ""), ("[lanes.rc]\n", "[lanes]\ndev = 1\n\n[lanes.rc]\n")],
    # [[version_lines]]
    "version_lines unknown key": [(VERSION_LINE, VERSION_LINE + "colour = 1\n")],
    "version_lines pattern": [("pattern = 'demo \\S+$'", "pattern = 'demo ('")],
    "version_lines array of tables": [(VERSION_LINE, ""), (TOP, TOP + "version_lines = [1]\n")],
    # [environments]
    "environments unknown key": add(STAGING + 'region = "eu"\n'),
    "environments a table": add("\n[environments]\nstaging = 1\n"),
    "environments the section a table": top("environments = 1"),
    # [operate]
    "operate unknown key": add(STAGING + "\n[operate]\nrollback = 3\n"),
    "operate range": add(STAGING + "\n[operate]\nrollback_after = 0\n"),
    "operate integer": add(STAGING + '\n[operate]\nrollback_after = "3"\n'),
    "operate empty label": add(STAGING + '\n[operate]\nincident_label = " "\n'),
    "operate a table": top("operate = 1"),
    # [autonomy]
    "autonomy unknown key": add('\n[autonomy]\nreleases = "act"\n'),
    "autonomy level": add('\n[autonomy]\nrelease = "auto"\n'),
    "autonomy level a string": add("\n[autonomy]\nrollback = true\n"),
    "autonomy deploy a table": add('\n[autonomy]\ndeploy = "propose"\n'),
    "autonomy deploy level": add(STAGING + '\n[autonomy]\ndeploy.staging = "yes"\n'),
    "autonomy deploy environment name": add('\n[autonomy]\ndeploy."pro duction" = "act"\n'),
    "autonomy deploy unknown environment": add(STAGING + '\n[autonomy]\ndeploy.qa = "act"\n'),
    "autonomy a table": top("autonomy = 1"),
    # [agents]
    "agents unknown key": add('\n[agents]\nprompt = "/t"\nwhen = 1\n'),
    "agents prompt required": add("\n[agents]\nprs = true\n"),
    "agents prompt empty": add('\n[agents]\nprompt = "  "\n'),
    "agents retry range": add('\n[agents]\nprompt = "/t"\nretry_hours = 0\n'),
    "agents prs a bool": add('\n[agents]\nprompt = "/t"\nprs = "yes"\n'),
    "agents a table": top("agents = 1"),
    # [roadmap]
    "roadmap unknown key": add("\n[roadmap]\nwip = 3\nvelocity = 2\n"),
    "roadmap wip range": add("\n[roadmap]\nwip = 0\n"),
    "roadmap cadence an integer": add('\n[roadmap]\ncadence = "2w"\n'),
    "roadmap cadence range": add("\n[roadmap]\ncadence = 27\n"),
    "roadmap a table": top("roadmap = 1"),
    # [notices]
    "notices unknown key": add("\n[notices]\nupgrade = 'uv add -U demo'\n"),
    "notices a string": add("\n[notices]\npin = 1\n"),
    "notices empty": add("\n[notices]\ninstall = ' '\n"),
    "notices placeholder": add("\n[notices]\npin = \"uv add 'demo=={semver}'\"\n"),
    "notices a table": top("notices = 1"),
    # [hooks]
    "hooks unknown key": add("\n[hooks]\nforce_push = false\n"),
    "hooks default_branch a bool": add('\n[hooks]\ndefault_branch = "false"\n'),
    "hooks default_branch not an integer": add("\n[hooks]\ndefault_branch = 0\n"),
    "hooks private a list": add('\n[hooks]\nprivate = "owner/**"\n'),
    "hooks private strings": add('\n[hooks]\nprivate = ["owner/**", 1]\n'),
    "hooks private non-empty": add('\n[hooks]\nprivate = [""]\n'),
    "hooks uv_run a list": add('\n[hooks]\nuv_run = "treaty"\n'),
    "hooks uv_run non-empty": add('\n[hooks]\nuv_run = [""]\n'),
    "hooks a table": top("hooks = 1"),
}


MESSAGES: dict[str, str] = {
    "top unknown key": "shipmill.toml: unknown keys ['colour']; allowed: ['after_stamp', 'agents', 'autonomy', 'bot', 'branch', 'bump', 'changelog', 'decisions', 'downstream', 'environments', 'gates', 'hooks', 'land', 'lanes', 'mode', 'name', 'notices', 'operate', 'product', 'publish', 'release', 'requires', 'roadmap', 'trends', 'version_files', 'version_lines']",
    "top name required": "shipmill.toml: name is required",
    "top name a string": "shipmill.toml: name must be a string, got 1",
    "top mode enum": "shipmill.toml: mode must be one of ['off', 'dry-run', 'release'], got 'on'",
    "top version_files enum": "shipmill.toml: version_files must be one of ['pyproject', 'none'], got 'setup'",
    "top after_stamp a list": "shipmill.toml: after_stamp must be a list of strings, got 'x'",
    "top after_stamp non-empty strings": "shipmill.toml: after_stamp must be a list of non-empty strings",
    "top after_stamp empty command": "shipmill.toml: after_stamp holds an empty command",
    "top after_stamp unclosed quote": "shipmill.toml: after_stamp holds a command that doesn't split into words, got 'uv lock \"--check': No closing quotation",
    "top branch an option": (
        "shipmill.toml: branch must be a git branch name, got '--upload-pack=touch x;git-upload-pack': it starts with -"
    ),
    "top version_files required": "shipmill.toml: version_files is required",
    "changelog unknown key": "shipmill.toml [changelog]: unknown keys ['colour']; allowed: ['fragments', 'path', 'style']",
    "changelog fragments a string": "shipmill.toml [changelog]: fragments must be a string, got 1",
    "changelog fragments absolute": "shipmill.toml [changelog]: fragments is a folder relative to the repo root, such as 'changelog.d'; got '/tmp/changelog.d'",
    "changelog fragments outside": "shipmill.toml [changelog]: fragments is a folder relative to the repo root, such as 'changelog.d'; got '../changelog.d'",
    "changelog fragments trailing slash": "shipmill.toml [changelog]: fragments is a folder relative to the repo root, such as 'changelog.d'; got 'changelog.d/'",
    "changelog fragments empty": "shipmill.toml [changelog]: fragments is a folder relative to the repo root, such as 'changelog.d'; got ''",
    "changelog style enum": "shipmill.toml [changelog]: style must be one of ['keep-a-changelog', 'dash'], got 'plain'",
    "changelog required": "shipmill.toml: changelog is required",
    "changelog a table": "shipmill.toml: changelog must be a table, got 1",
    "changelog path a string": "shipmill.toml [changelog]: path must be a string, got 1",
    "bump unknown key": "shipmill.toml [bump]: unknown keys ['colour']; allowed: ['from', 'major', 'minor', 'patch']",
    "bump from enum": "shipmill.toml [bump]: from must be one of ['headings', 'paths'], got 'titles'",
    "bump heading twice": "shipmill.toml: [bump] lists heading 'Added' twice",
    "bump no headings": "shipmill.toml: [bump] from = 'headings' needs major, minor, or patch lists",
    "bump headings a list": "shipmill.toml [bump]: patch must be a list of strings, got 'Fixed'",
    "bump paths unknown key": "shipmill.toml [bump]: unknown keys ['major', 'minor', 'patch']; allowed: ['from', 'minor_paths']",
    "bump paths required": "shipmill.toml [bump]: minor_paths is required",
    "bump paths empty": "shipmill.toml: [bump] from = 'paths' needs a non-empty minor_paths",
    "bump required": "shipmill.toml: bump is required",
    "gates unknown key": "shipmill.toml [gates]: unknown keys ['colour']; allowed: ['blocker_label', 'blocker_lanes', 'freeze', 'freeze_lanes', 'veto_lanes']",
    "gates veto_lanes enums": "shipmill.toml [gates]: veto_lanes holds values outside ['dev', 'rc', 'stable', 'hotfix']",
    "gates veto_lanes a list": "shipmill.toml [gates]: veto_lanes must be a list of strings, got 'rc'",
    "gates veto_lanes hotfix": "shipmill.toml [gates]: veto_lanes can't hold hotfix: a hotfix is started by hand, which never waits",
    "gates blocker_lanes enums": "shipmill.toml [gates]: blocker_lanes holds values outside ['dev', 'rc', 'stable', 'hotfix']",
    "gates freeze strings": "shipmill.toml [gates]: freeze must be a list of strings, got 1",
    "gates a table": "shipmill.toml: gates must be a table, got 1",
    "publish unknown key": "shipmill.toml [publish]: unknown keys ['colour']; allowed: ['release_title', 'tag_message']",
    "publish tag_message a string": "shipmill.toml [publish]: tag_message must be a string, got 1",
    "publish tag_message placeholder": "shipmill.toml [publish]: tag_message takes {name} and {version}; got '{nme} {version}'",
    "publish release_title placeholder": "shipmill.toml [publish]: release_title takes {name} and {version}; got '{name'",
    "bot unknown key": "shipmill.toml [bot]: unknown keys ['colour']; allowed: ['email', 'name']",
    "bot email a string": "shipmill.toml [bot]: email must be a string, got 1",
    "lanes unknown lane": "shipmill.toml [lanes]: unknown keys ['beta']; allowed: ['dev', 'hotfix', 'rc', 'stable']",
    "lanes stable promotes without rc": "shipmill.toml: lanes.stable promotes from rc, but lanes.rc is not enabled",
    "lanes none": "shipmill.toml: [lanes] enables no lane",
    "lanes required": "shipmill.toml: lanes is required",
    "lane hotfix unknown key": "shipmill.toml [lanes] [hotfix]: unknown keys ['schedule']; allowed: ['after_publish', 'dispatch', 'github_release']",
    "lane dev unknown key": "shipmill.toml [lanes] [dev]: unknown keys ['marker']; allowed: ['after_publish', 'close_milestone', 'dispatch', 'github_release', 'milestone', 'quiet_minutes', 'schedule']",
    "lane quiet range": "shipmill.toml [lanes] [dev]: quiet_minutes must be in 0..300, got 301",
    "lane quiet not a bool": "shipmill.toml [lanes] [dev]: quiet_minutes must be an integer, got True",
    "lane promote_from": "shipmill.toml [lanes] [stable]: promote_from is 'rc' or absent, got 'dev'",
    "lane marker": "shipmill.toml [lanes] [rc]: marker is a, b, or rc, got 'c'",
    "lane dispatch": "shipmill.toml [lanes] [stable]: dispatch names a file in .github/workflows, got '../x.yml'",
    "lane schedule absolute zone": "window 'Mon 07:00 /UTC': unknown time zone '/UTC'",
    "lane milestone a bool": "shipmill.toml [lanes] [dev]: milestone must be true or false, got 1",
    "lane a table": "shipmill.toml [lanes]: dev must be a table, got 1",
    "version_lines unknown key": "shipmill.toml [[version_lines]][0]: unknown keys ['colour']; allowed: ['file', 'pattern', 'replace']",
    "version_lines pattern": "shipmill.toml [[version_lines]][0].pattern: missing ), unterminated subpattern at position 5",
    "version_lines array of tables": "shipmill.toml: version_lines must be an array of tables, [[version_lines]]",
    "environments unknown key": "shipmill.toml [environments] [staging]: unknown keys ['region']; allowed: ['bake_minutes', 'deploy', 'from', 'health', 'lane', 'probes', 'workflow']",
    "environments a table": "shipmill.toml [environments]: staging must be a table, got 1",
    "environments the section a table": "shipmill.toml: environments must be a table, got 1",
    "operate unknown key": "shipmill.toml [operate]: unknown keys ['rollback']; allowed: ['incident_label', 'rollback_after']",
    "operate range": "shipmill.toml [operate]: rollback_after must be in 1..20, got 0",
    "operate integer": "shipmill.toml [operate]: rollback_after must be an integer, got '3'",
    "operate empty label": "shipmill.toml [operate]: incident_label must not be empty",
    "operate a table": "shipmill.toml: operate must be a table, got 1",
    "autonomy unknown key": "shipmill.toml [autonomy]: unknown keys ['releases']; allowed: ['deploy', 'fix', 'intake', 'land', 'release', 'revert', 'rollback', 'triage', 'upgrade']",
    "autonomy level": "shipmill.toml [autonomy]: release must be one of ['observe', 'propose', 'act'], got 'auto'",
    "autonomy level a string": "shipmill.toml [autonomy]: rollback must be one of ['observe', 'propose', 'act'], got True",
    "autonomy deploy a table": "shipmill.toml [autonomy]: deploy is a table of environments, such as deploy.production = 'propose'",
    "autonomy deploy level": "shipmill.toml [autonomy] [deploy]: staging must be one of ['observe', 'propose', 'act'], got 'yes'",
    "autonomy deploy environment name": "an environment name is letters, digits, '.', '_', or '-'; got 'pro duction'",
    "autonomy deploy unknown environment": "shipmill.toml [autonomy]: deploy.qa names no environment in [environments]; known: staging",
    "autonomy a table": "shipmill.toml: autonomy must be a table, got 1",
    "agents unknown key": "shipmill.toml [agents]: unknown keys ['when']; allowed: ['app_id', 'author', 'cache_days', 'catch_up', 'claim_minutes', 'credit', 'fanout_usage', 'identity', 'idle_days', 'max_sessions', 'max_wait_minutes', 'merge', 'mode', 'notify', 'outcomes', 'parked_days', 'plugin', 'projects', 'prompt', 'prs', 'prune_hours', 'questions', 'remind_hours', 'retry_hours', 'roles', 'sandbox', 'self_found_held_since', 'stall_minutes', 'state_labels', 'sweep_hours', 'verify', 'wip']",
    "agents prompt required": "shipmill.toml [agents]: prompt is required",
    "agents prompt empty": "shipmill.toml [agents]: prompt must not be empty",
    "agents retry range": "shipmill.toml [agents]: retry_hours must be in 1..168, got 0",
    "agents prs a bool": "shipmill.toml [agents]: prs must be true or false, got 'yes'",
    "agents a table": "shipmill.toml: agents must be a table, got 1",
    "roadmap unknown key": "shipmill.toml [roadmap]: unknown keys ['velocity']; allowed: ['cadence', 'wip']",
    "roadmap wip range": "shipmill.toml [roadmap]: wip must be in 1..100, got 0",
    "roadmap cadence an integer": "shipmill.toml [roadmap]: cadence must be an integer, got '2w'",
    "roadmap cadence range": "shipmill.toml [roadmap]: cadence must be in 1..26, got 27",
    "roadmap a table": "shipmill.toml: roadmap must be a table, got 1",
    "notices unknown key": "shipmill.toml [notices]: unknown keys ['upgrade']; allowed: ['install', 'pin']",
    "notices a string": "shipmill.toml [notices]: pin must be a string, got 1",
    "notices empty": "shipmill.toml [notices]: install must not be empty",
    "notices placeholder": "shipmill.toml [notices]: pin takes {version}, {tag}, and {name}; got ['semver']",
    "notices a table": "shipmill.toml: notices must be a table, got 1",
    "hooks unknown key": (
        "shipmill.toml [hooks]: unknown keys ['force_push']; allowed: ['default_branch', 'private', 'uv_run']"
    ),
    "hooks default_branch a bool": "shipmill.toml [hooks]: default_branch must be true or false, got 'false'",
    "hooks default_branch not an integer": "shipmill.toml [hooks]: default_branch must be true or false, got 0",
    "hooks private a list": "shipmill.toml [hooks]: private must be a list of strings, got 'owner/**'",
    "hooks private strings": "shipmill.toml [hooks]: private must be a list of non-empty strings",
    "hooks private non-empty": "shipmill.toml [hooks]: private must be a list of non-empty strings",
    "hooks uv_run a list": "shipmill.toml [hooks]: uv_run must be a list of strings, got 'treaty'",
    "hooks uv_run non-empty": "shipmill.toml [hooks]: uv_run must be a list of non-empty strings",
    "hooks a table": "shipmill.toml: hooks must be a table, got 1",
}


def test_each_case_has_its_message() -> None:
    assert CASES.keys() == MESSAGES.keys()


@pytest.mark.parametrize("name", CASES)
def test_the_config_refuses_with_the_same_words(name: str) -> None:
    with pytest.raises(ShipmillError) as caught:
        Policy.parse(tomllib.loads(apply(POLICY, CASES[name])), "shipmill.toml")
    assert str(caught.value) == MESSAGES[name]


AGENTS_ONLY = (
    'name = "demo"\nmode = "off"\n\n[agents]\nprompt = "/github-issue-triage"\nmode = "headless"\napp_id = 1\n'
)
MISSING = ("changelog required", "bump required", "top version_files required", "lanes required")
RELEASE_SIDE = [
    n for n in CASES if n.startswith(("changelog", "bump", "lane", "top version_files")) and n not in MISSING
]


def test_856_an_agents_only_config_loads_without_the_release_tables() -> None:
    policy = Policy.parse(tomllib.loads(AGENTS_ONLY), "shipmill.toml")
    assert (policy.changelog_config, policy.bump_config, policy.version_files_config) == (None, None, None)
    assert policy.lanes == {}
    assert (policy.settle_minutes, policy.quiet_minutes, policy.can_break) == (0, 0, False)
    assert policy.major_headings == frozenset()
    assert policy.agents is not None
    # the contract-change zone reads no changelog and no [bump] major heading here, and doesn't crash
    assert not classify_changelog(policy, "CHANGELOG.md")


@pytest.mark.parametrize(
    ("read", "table"),
    [
        (lambda p: p.changelog, "[changelog]"),
        (lambda p: p.style, "[changelog]"),
        (lambda p: p.fragments, "[changelog]"),
        (lambda p: p.bump_from, "[bump]"),
        (lambda p: p.bump_headings, "[bump]"),
        (lambda p: p.minor_paths, "[bump]"),
        (lambda p: p.version_files, "version_files"),
        (lambda p: p.rule(Lane.STABLE), "[lanes]"),
    ],
)
def test_856_a_release_setting_left_out_refuses_where_it_is_read(read: Callable[[Policy], object], table: str) -> None:
    policy = Policy.parse(tomllib.loads(AGENTS_ONLY), "shipmill.toml")
    with pytest.raises(ShipmillError) as caught:
        read(policy)
    assert str(caught.value) == (
        f'releases off (mode = "off"): the config has no {table}, which this command reads; add {table} to release'
    )


@pytest.mark.parametrize("missing", MISSING)
def test_856_releases_off_leaves_each_release_table_optional(missing: str) -> None:
    text = apply(POLICY.replace('mode = "release"', 'mode = "off"'), CASES[missing])
    Policy.parse(tomllib.loads(text), "shipmill.toml")


@pytest.mark.parametrize("name", RELEASE_SIDE)
def test_856_a_release_table_there_under_releases_off_refuses_with_the_same_words(name: str) -> None:
    text = apply(POLICY.replace('mode = "release"', 'mode = "off"'), CASES[name])
    with pytest.raises(ShipmillError) as caught:
        Policy.parse(tomllib.loads(text), "shipmill.toml")
    assert str(caught.value) == MESSAGES[name]


def test_856_an_environment_naming_a_lane_still_refuses_with_releases_off() -> None:
    with pytest.raises(ShipmillError) as caught:
        Policy.parse(tomllib.loads(AGENTS_ONLY + STAGING), "shipmill.toml")
    assert str(caught.value) == "shipmill.toml [environments] [staging]: lane rc is not enabled in [lanes]"


def test_856_a_config_that_releases_reads_its_tables_as_before() -> None:
    policy = Policy.parse(tomllib.loads(POLICY), "shipmill.toml")
    assert (policy.changelog, policy.style, policy.fragments) == ("CHANGELOG.md", Style.KEEP_A_CHANGELOG, None)
    assert (policy.bump_from, policy.minor_paths, policy.version_files) == (
        BumpFrom.HEADINGS,
        (),
        VersionFiles.PYPROJECT,
    )
    assert dict(policy.bump_headings) == {
        "Breaking": Part.MAJOR,
        "Added": Part.MINOR,
        "Changed": Part.MINOR,
        "Fixed": Part.PATCH,
    }
    assert list(policy.lanes) == [Lane.DEV, Lane.RC, Lane.STABLE, Lane.HOTFIX]


def refusal(load: Callable[[], object]) -> str:
    with pytest.raises(ShipmillError) as caught:
        load()
    return str(caught.value)


def test_the_file_is_read_with_the_same_words(tmp_path: Path) -> None:
    path = tmp_path / ".github" / "shipmill.toml"
    assert refusal(lambda: Policy.load(path)) == f"no release policy at {path}"
    path.parent.mkdir()
    path.write_text("name demo\n", encoding="utf-8")
    assert (
        refusal(lambda: Policy.load(path))
        == f"{path}: Expected '=' after a key in a key/value pair (at line 1, column 6)"
    )


def test_the_agents_section_alone_is_read_with_the_same_words(tmp_path: Path) -> None:
    assert refusal(lambda: AgentsConfig.load(tmp_path)) == (
        f"no .github/shipmill.toml in {tmp_path}; add an [agents] section with a prompt to use the gate"
    )
    path = tmp_path / ".github" / "shipmill.toml"
    path.parent.mkdir()
    path.write_text("name demo\n", encoding="utf-8")
    assert refusal(lambda: AgentsConfig.load(tmp_path)) == (
        f"{path}: Expected '=' after a key in a key/value pair (at line 1, column 6)"
    )
    path.write_text('name = "demo"\n', encoding="utf-8")
    assert refusal(lambda: AgentsConfig.load(tmp_path)) == (
        f"{path} has no [agents] section; add one with a prompt to use the gate"
    )
    path.write_text("agents = 1\n", encoding="utf-8")
    assert refusal(lambda: AgentsConfig.load(tmp_path)) == "shipmill.toml: agents must be a table, got 1"
    path.write_text('[agents]\nprompt = "/t"\nwhen = 1\n', encoding="utf-8")
    assert refusal(lambda: AgentsConfig.load(tmp_path)) == (
        "shipmill.toml [agents]: unknown keys ['when']; allowed: ['app_id', 'author', 'cache_days', 'catch_up', 'claim_minutes', 'credit', 'fanout_usage', 'identity', 'idle_days', 'max_sessions', 'max_wait_minutes', 'merge', 'mode', 'notify', 'outcomes', 'parked_days', 'plugin', 'projects', 'prompt', 'prs', 'prune_hours', 'questions', 'remind_hours', 'retry_hours', 'roles', 'sandbox', 'self_found_held_since', 'stall_minutes', 'state_labels', 'sweep_hours', 'verify', 'wip']"
    )


def agents(text: str) -> AgentsConfig:
    return AgentsConfig.parse(Table(tomllib.loads('[agents]\nprompt = "/t"\n' + text), "shipmill.toml").table("agents"))


def test_s003_1_the_wait_keys_default_and_read_what_is_given() -> None:
    omitted = agents("")
    # D-161: notify and remind_hours are deprecated, None when unset so doctor warns only when set
    assert (omitted.notify, omitted.remind_hours, omitted.max_wait_minutes) == (None, None, 15)
    given = agents("notify = false\nremind_hours = 1\nmax_wait_minutes = 10080\n")
    assert (given.notify, given.remind_hours, given.max_wait_minutes) == (False, 1, 10080)
    edges = agents("notify = true\nremind_hours = 168\nmax_wait_minutes = 0\n")
    assert (edges.notify, edges.remind_hours, edges.max_wait_minutes) == (True, 168, 0)
    assert agents("remind_hours = 24\nmax_wait_minutes = 120\n").remind_hours == 24  # larger than the stop is allowed


def test_s048_18_stall_minutes_defaults_to_30_and_reads_0_to_1440() -> None:
    assert agents("").stall_minutes == 30
    assert (agents("stall_minutes = 0\n").stall_minutes, agents("stall_minutes = 1440\n").stall_minutes) == (0, 1440)


@pytest.mark.parametrize(
    ("line", "refused"),
    [
        ("stall_minutes = -1", "stall_minutes must be in 0..1440, got -1"),
        ("stall_minutes = 1441", "stall_minutes must be in 0..1440, got 1441"),
        ("stall_minutes = true", "stall_minutes must be an integer, got True"),
        ('stall_minutes = "30"', "stall_minutes must be an integer, got '30'"),
        ("stall_minutes = 2.5", "stall_minutes must be an integer, got 2.5"),
    ],
)
def test_s048_18_a_stall_minutes_that_isnt_an_integer_from_0_to_1440_is_refused(line: str, refused: str) -> None:
    assert refusal(lambda: agents(line + "\n")) == f"shipmill.toml [agents]: {refused}"


def test_the_wip_limit_is_read_from_agents_and_is_none_when_omitted() -> None:
    """D-32 (#377): the work-in-progress limit triage reads is [agents] wip, 1..100"""
    assert agents("").wip is None
    assert (agents("wip = 1\n").wip, agents("wip = 100\n").wip) == (1, 100)


@pytest.mark.parametrize(
    ("line", "refused"),
    [
        ("wip = 0", "wip must be in 1..100, got 0"),
        ("wip = 101", "wip must be in 1..100, got 101"),
        ('wip = "3"', "wip must be an integer, got '3'"),
        ("wip = true", "wip must be an integer, got True"),
    ],
)
def test_a_bad_wip_limit_is_refused_naming_it(line: str, refused: str) -> None:
    assert refusal(lambda: agents(line + "\n")) == f"shipmill.toml [agents]: {refused}"


def test_s101_1_the_outcomes_limit_reads_1_to_wips_ceiling_and_is_none_when_omitted() -> None:
    assert agents("").outcomes is None
    assert agents("outcomes = 3\n").outcomes == 3
    assert (agents("outcomes = 1\n").outcomes, agents("outcomes = 100\n").outcomes) == (1, 100)


@pytest.mark.parametrize(
    ("line", "refused"),
    [
        ("outcomes = 0", "outcomes must be in 1..100, got 0"),
        ("outcomes = -1", "outcomes must be in 1..100, got -1"),
        ("outcomes = 101", "outcomes must be in 1..100, got 101"),
        ('outcomes = "3"', "outcomes must be an integer, got '3'"),
        ("outcomes = 2.5", "outcomes must be an integer, got 2.5"),
        ("outcomes = true", "outcomes must be an integer, got True"),
    ],
)
def test_s101_1_a_bad_outcomes_limit_is_refused_naming_the_key(line: str, refused: str) -> None:
    assert refusal(lambda: agents(line + "\n")) == f"shipmill.toml [agents]: {refused}"


def test_s106_13_the_projects_limit_reads_1_to_wips_ceiling_and_is_none_when_omitted() -> None:
    assert agents("").projects is None
    assert agents("projects = 2\n").projects == 2
    assert (agents("projects = 1\n").projects, agents("projects = 100\n").projects) == (1, 100)


@pytest.mark.parametrize(
    ("line", "refused"),
    [
        ("projects = 0", "projects must be in 1..100, got 0"),
        ("projects = -1", "projects must be in 1..100, got -1"),
        ("projects = 101", "projects must be in 1..100, got 101"),
        ('projects = "2"', "projects must be an integer, got '2'"),
        ("projects = 2.5", "projects must be an integer, got 2.5"),
        ("projects = true", "projects must be an integer, got True"),
    ],
)
def test_s106_13_a_bad_projects_limit_is_refused_naming_the_key(line: str, refused: str) -> None:
    assert refusal(lambda: agents(line + "\n")) == f"shipmill.toml [agents]: {refused}"


def test_s120_1_the_questions_limit_reads_1_to_wips_ceiling_and_is_none_when_omitted() -> None:
    assert agents("").questions is None
    assert agents("questions = 3\n").questions == 3
    assert (agents("questions = 1\n").questions, agents("questions = 100\n").questions) == (1, 100)


@pytest.mark.parametrize(
    ("line", "refused"),
    [
        ("questions = 0", "questions must be in 1..100, got 0"),
        ("questions = -1", "questions must be in 1..100, got -1"),
        ("questions = 101", "questions must be in 1..100, got 101"),
        ('questions = "3"', "questions must be an integer, got '3'"),
        ("questions = 2.5", "questions must be an integer, got 2.5"),
        ("questions = true", "questions must be an integer, got True"),
    ],
)
def test_s120_1_a_bad_questions_limit_is_refused_naming_the_key(line: str, refused: str) -> None:
    assert refusal(lambda: agents(line + "\n")) == f"shipmill.toml [agents]: {refused}"


def test_no_doc_or_skill_still_names_the_removed_roadmap_plan() -> None:
    """D-32 (#377): outside the history (CHANGELOG, fragments, decisions), nothing points at
    roadmap_state.py or a [roadmap] wip limit"""
    root = Path(__file__).resolve().parents[1]
    history = {root / "CHANGELOG.md", root / "docs" / "decisions.md"}
    found = [
        f"{path.relative_to(root)}: {stale}"
        for folder in ("docs", "skills", "src", ".claude-plugin")
        for path in sorted((root / folder).rglob("*"))
        if path.is_file() and path.suffix in {".md", ".py", ".json", ".toml"} and path not in history
        for stale in ("roadmap_state", "[roadmap] wip")
        if stale in path.read_text(encoding="utf-8")
    ]
    assert found == []


WAIT_REFUSALS = {
    "notify = 1": "notify must be true or false, got 1",
    'notify = "yes"': "notify must be true or false, got 'yes'",
    "remind_hours = 0": "remind_hours must be in 1..168, got 0",
    "remind_hours = 169": "remind_hours must be in 1..168, got 169",
    "remind_hours = true": "remind_hours must be an integer, got True",
    "remind_hours = 1.5": "remind_hours must be an integer, got 1.5",
    "max_wait_minutes = -1": "max_wait_minutes must be in 0..10080, got -1",
    "max_wait_minutes = 10081": "max_wait_minutes must be in 0..10080, got 10081",
    "max_wait_minutes = false": "max_wait_minutes must be an integer, got False",
    'max_wait_minutes = "4"': "max_wait_minutes must be an integer, got '4'",
    "max_wait_hours = 4": (
        "unknown keys ['max_wait_hours']; allowed: "
        "['app_id', 'author', 'cache_days', 'catch_up', 'claim_minutes', 'credit', 'fanout_usage', 'identity', 'idle_days', 'max_sessions', 'max_wait_minutes', 'merge', 'mode', 'notify', 'outcomes', 'parked_days', 'plugin', 'projects', 'prompt', 'prs', 'prune_hours', 'questions', 'remind_hours', 'retry_hours', "
        "'roles', 'sandbox', 'self_found_held_since', 'stall_minutes', 'state_labels', 'sweep_hours', 'verify', 'wip']"
    ),
    "wait_hours = 4": (
        "unknown keys ['wait_hours']; allowed: "
        "['app_id', 'author', 'cache_days', 'catch_up', 'claim_minutes', 'credit', 'fanout_usage', 'identity', 'idle_days', 'max_sessions', 'max_wait_minutes', 'merge', 'mode', 'notify', 'outcomes', 'parked_days', 'plugin', 'projects', 'prompt', 'prs', 'prune_hours', 'questions', 'remind_hours', 'retry_hours', "
        "'roles', 'sandbox', 'self_found_held_since', 'stall_minutes', 'state_labels', 'sweep_hours', 'verify', 'wip']"
    ),
}


@pytest.mark.parametrize("line", WAIT_REFUSALS)
def test_s003_2_a_bad_wait_key_is_refused_naming_it(line: str) -> None:
    assert refusal(lambda: agents(line + "\n")) == f"shipmill.toml [agents]: {WAIT_REFUSALS[line]}"


def test_s003_2_a_bad_wait_key_exits_2(tmp_path: Path) -> None:
    path = tmp_path / ".github" / "shipmill.toml"
    path.parent.mkdir()
    path.write_text(POLICY + '\n[agents]\nprompt = "/t"\nremind_hours = 0\n', encoding="utf-8")
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    done = subprocess.run(
        [sys.executable, "-m", "shipmill", "--repo", str(tmp_path), "settle-minutes"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert (done.returncode, done.stdout) == (2, "")
    assert "[agents]: unknown keys ['remind_hours']" in done.stderr


def test_d69_a_notices_section_still_loads_and_an_unknown_key_still_exits_2(tmp_path: Path) -> None:
    # D-69 (#921) deprecates [notices] by D-63: a config that loaded keeps loading, read by nothing
    text = POLICY + "\n[notices]\npin = \"uv add 'demo=={version}'\"\ninstall = 'uv add {name}'\n"
    notices = Policy.parse(tomllib.loads(text), "shipmill.toml").notices
    assert notices == NoticesConfig("uv add 'demo=={version}'", "uv add {name}")
    assert Policy.parse(tomllib.loads(POLICY), "shipmill.toml").notices is None
    warned = warnings(Policy.parse(tomllib.loads(text), "shipmill.toml"), "notices")
    assert len(warned) == 1 and "D-69" in warned[0] and "spec 021" in warned[0]
    path = tmp_path / ".github" / "shipmill.toml"
    path.parent.mkdir()
    path.write_text(POLICY + "\n[notices]\ninstall = 'uv add demo'\nupgrade = 'uv add -U demo'\n", encoding="utf-8")
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    done = subprocess.run(
        [sys.executable, "-m", "shipmill", "--repo", str(tmp_path), "settle-minutes"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert done.returncode == 2 and done.stderr.startswith("shipmill: ")
    said = "shipmill.toml [notices]: unknown keys ['upgrade']; allowed: ['install', 'pin']"
    assert refusal(lambda: Policy.load(path)) == said


def hooks(text: str) -> HooksConfig:
    return Policy.parse(tomllib.loads(POLICY + text), "shipmill.toml").hooks


def test_s026_14_the_policy_reads_hooks_with_its_defaults() -> None:
    assert hooks("") == HooksConfig(default_branch=True, private=())
    assert hooks("\n[hooks]\n") == HooksConfig(default_branch=True, private=())
    given = hooks('\n[hooks]\ndefault_branch = false\nprivate = ["owner/**", "notes/*.md"]\n')
    assert given == HooksConfig(default_branch=False, private=("owner/**", "notes/*.md"))
    assert hooks("\n[hooks]\nprivate = []\n").private == ()


def test_d82_the_policy_reads_hooks_uv_run() -> None:
    assert hooks("").uv_run == ()
    assert hooks('\n[hooks]\nuv_run = ["treaty", "demo-watch"]\n').uv_run == ("treaty", "demo-watch")


@pytest.mark.parametrize("name", ["main", "release/1.x", "feat/a-b", "v1", "a.b", "a-", "x@y"])
def test_889_a_git_branch_name_is_accepted(name: str) -> None:
    assert branch_in(f'branch = "{name}"\n', "shipmill.toml") == name
    text = apply(POLICY, [('branch = "main"', f'branch = "{name}"')])
    assert Policy.parse(tomllib.loads(text), "shipmill.toml").branch == name


INVALID_BRANCHES = [
    "-x",
    "--upload-pack=touch x;git-upload-pack",
    "a..b",
    "a b",
    "a\\tb",
    "a\\u007fb",
    "a~1",
    "a^",
    "a:b",
    "a?",
    "a*",
    "a[b",
    "a\\\\b",
    "a@{1}",
    "@",
    "HEAD",
    "/a",
    "a/",
    "a//b",
    "a/.b",
    ".a",
    "a.",
    "a.lock",
    "a.lock/b",
]


@pytest.mark.parametrize("name", INVALID_BRANCHES)
def test_889_a_branch_git_refuses_is_refused_naming_the_key_and_where(name: str) -> None:
    """#889: a configured branch reaches git, and one git's branch-name rules refuse (such as
    one starting with -, which git reads as an option) fails to load, naming `branch`"""
    text = f'branch = "{name}"\n'
    where = ".github/shipmill.toml at origin/main"
    with pytest.raises(ShipmillError, match=rf"^{re.escape(where)}: branch must be a git branch name, got "):
        branch_in(text, where)
    with pytest.raises(ShipmillError, match=r"^shipmill\.toml: branch must be a git branch name"):
        Policy.parse(tomllib.loads(apply(POLICY, [('branch = "main"\n', text)])), "shipmill.toml")


def test_889_the_policy_refuses_an_empty_branch() -> None:
    with pytest.raises(ShipmillError, match=r"^shipmill\.toml: branch must be a git branch name, got '': it is empty$"):
        Policy.parse(tomllib.loads(apply(POLICY, [('branch = "main"', 'branch = ""')])), "shipmill.toml")


def trends(body: str) -> Policy:
    return Policy.parse(tomllib.loads(POLICY + f"\n[trends]\n{body}\n"), "shipmill.toml")


def test_s078_8_a_config_without_trends_loads_with_none() -> None:
    assert Policy.parse(tomllib.loads(POLICY), "shipmill.toml").trends is None


def test_s078_8_trends_reads_its_series_and_defaults() -> None:
    read = trends('series = ["ci_pass_rate", "lead_time"]').trends
    assert read == TrendsConfig((Series.CI_PASS_RATE, Series.LEAD_TIME), 7, 8, 1.0, 2.0)
    given = trends('series = ["review_time"]\nbucket_days = 1\nbaseline = 4\nlog_sigma = 0.5\nreport_sigma = 0.5')
    assert given.trends == TrendsConfig((Series.REVIEW_TIME,), 1, 4, 0.5, 0.5)
    assert (
        str(read) == "series ci_pass_rate, lead_time; buckets of 7 days against the 8 before; log at 1σ, report at 2σ"
    )


@pytest.mark.parametrize(
    ("body", "refused"),
    [
        ("bucket_days = 7", "series is required"),
        (
            "series = []",
            "series must name at least one of ['ci_pass_rate', 'flaky_reruns', 'review_time', 'lead_time']",
        ),
        ('series = ["ci_pass_rate", "uptime"]', "series holds ['uptime'], outside"),
        ('series = ["lead_time", "lead_time"]', "series names a series twice"),
        ('series = ["lead_time"]\ncolour = 1', "unknown keys ['colour']; allowed:"),
        ('series = ["lead_time"]\nbucket_days = 0', "bucket_days must be 1 or more, got 0"),
        ('series = ["lead_time"]\nbaseline = 3', "baseline must be 4 or more, got 3"),
        ('series = ["lead_time"]\nlog_sigma = 0', "log_sigma must be above 0, got 0.0"),
        ('series = ["lead_time"]\nlog_sigma = -1.5', "log_sigma must be above 0, got -1.5"),
        ('series = ["lead_time"]\nlog_sigma = true', "log_sigma must be a number, got True"),
        ('series = ["lead_time"]\nlog_sigma = nan', "log_sigma must be a number, got nan"),
        ('series = ["lead_time"]\nreport_sigma = inf', "report_sigma must be a number, got inf"),
        ('series = ["lead_time"]\nreport_sigma = 0.5', "report_sigma must be at least log_sigma (1.0), got 0.5"),
    ],
)
def test_s078_8_a_bad_trends_section_fails_the_load_naming_the_key(body: str, refused: str) -> None:
    assert refusal(lambda: trends(body)).startswith(f"shipmill.toml [trends]: {refused}")


def test_doctor_prints_one_trends_line_only_with_the_section(repo: Repo) -> None:
    """Spec 078: one doctor line for [trends], its series and bands; none without it (D-9)"""

    def lines() -> list[Row]:
        return [c for c in doctor(repo.root, repo.github) if c.name == "trends"]

    assert lines() == []
    repo.write(str(CONFIG_PATH), repo.read(str(CONFIG_PATH)) + '\n[trends]\nseries = ["lead_time"]\nbucket_days = 1\n')
    detail = "series lead_time; buckets of 1 day against the 8 before; log at 1σ, report at 2σ"
    assert lines() == [a_row("PASS", "trends", detail)]
