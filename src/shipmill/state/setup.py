"""Report what a repo still needs before the shipmill skills can triage, land, and
release it on their own, and with --fix make the parts that need no decision.

Usage: setup_state.py <owner/repo> [--repo-dir PATH] [--fix] [--json]

Releases (.github/shipmill.toml):
  RELEASE_MISSING  no config with release keys: shipmill-setup's steps 1 to 5
  RELEASE_FOREIGN  a config, but .github/workflows/release.yml doesn't call shipmill's
                   workflows
  RELEASE_OFF      mode = "off"
  RELEASE_DRY_RUN  mode = "dry-run": run the Release workflow by hand, then the user
                   sets mode = "release"
  RELEASE_READY    mode = "release"

Agents (the config's [agents] section, read by `shipmill gate`):
  AGENTS_MISSING   no [agents] section: the gate has no prompt. Fine when agents run
                   only on demand
  AGENTS_NO_WRITE  a prompt and identity = "none": agents don't write to GitHub here, so
                   the gate's sessions stop at their first write. Remove the [agents]
                   prompt, or choose an App or identity = "host" (D-98). --fix leaves it
  AGENTS_NO_APP    a prompt but no app_id, in either mode, with identity unchosen or
                   "app": no App is connected, so sessions write as the host's gh login
                   (their PRs, comments, and commits read as the user's, who can't
                   approve them, and GitHub won't notify them of a needs-decision
                   mention). The gate still runs; shipmill-setup's step 3 under The gate
                   connects one (D-98). --fix leaves it: it needs the user
  AGENTS_NO_MODE   a prompt and app_id (or identity = "host") but no mode key: the gate
                   runs interactive by default, but nobody chose it, so a machine nobody
                   watches may hold the repo on a question. shipmill-setup's step 4 under
                   The gate asks and writes mode = "interactive" or "headless" (D-20).
                   --fix leaves it
  AGENTS_OK        a section with a prompt, app_id, and mode; or a prompt and mode with
                   identity = "host", the detail naming the host's gh login the sessions
                   write as (`gh api user`, read only then)

The section reads as one row, the first that applies: AGENTS_MISSING, AGENTS_NO_WRITE,
AGENTS_NO_APP, AGENTS_NO_MODE, then AGENTS_OK. Setup asks for the App and the mode together,
so the one PR that sets app_id sets mode too. One more row follows it when it applies:
  AGENTS_UNPREFIXED  the prompt calls a shipmill skill as /<name>, not /shipmill:<name>: a
                   skill of that name in ~/.claude/skills or ~/.agents/skills answers it in
                   place of the plugin's (#236). The detail names the prefixed form to write.
                   --fix leaves it: the config changes through a pull request
And one more after it (spec 040):
  AUTONOMY_IMPLICIT  an [agents] section, but [autonomy] sets none of triage, fix, and
                   land: how far a session goes was never chosen, so it comes from the
                   defaults (or from the prompt's words, with no end date: D-63).
                   shipmill-setup's Autonomy step asks and writes all three. --fix leaves it

Identity (spec 082: whom agents write to GitHub as, from [agents] app_id and identity; one
row, after the agents rows, the first that applies):
  IDENTITY_APP     [agents] app_id is set: agents write as that App; the detail names its id
  IDENTITY_HOST    [agents] identity = "host": agents write as the host's gh login
  IDENTITY_NONE    [agents] identity = "none": agents don't write to GitHub here
  IDENTITY_UNCHOSEN none of them: shipmill-setup asks once whom agents write as and writes
                   the answer to [agents]. The detail names the Apps the host already has,
                   each as <app_id> (<where>): a key file ~/.config/shipmill/app-<app_id>.pem
                   (listed by name, never opened), and each sibling's app_id, the owner's
                   repos listed as the Product row lists them, one config read each (a 404
                   or a config it can't parse is skipped). The reads are best effort: one
                   that fails with anything but 404 (a 5xx, a rate limit, SAML) names the
                   repo as `owner/name (unread: <reason>)` and the run goes on, its exit
                   code set by the rows; a failed listing still exits 2 (#1375). An action
                   (exit 1) with an [agents] section, informational without one. --fix
                   leaves it
  [agents] identity other than "app", "host", or "none", or not a string, and "host" or
  "none" with app_id, exits 2

Product (spec 043: whether the repo is one of several that make up one product; one row,
after the agents rows, the first that applies):
  PRODUCT_LISTED   this repo has no [product], and a sibling's [product] repos lists it
                   (case ignored): the detail names the sibling and the home = "<sibling>"
                   line to write, both when two list it. --fix leaves it
  PRODUCT_SIBLINGS this repo has no [product], and siblings exist, named in the detail:
                   shipmill-setup's Product step asks once, and writes home, repos, or
                   standalone = true. --fix leaves it
  PRODUCT_OK       [product] is set in any form (standalone = true too), there is no
                   [agents] app_id, or no sibling exists; the first two read no sibling
  A sibling is a repo of the same owner, other than this one and not archived, whose
  default-branch .github/shipmill.toml sets the same [agents] app_id: the owner's repos
  are listed with the host's gh (/user/repos?affiliation=owner for the gh login's own
  account, /orgs/<owner>/repos for an organization, /users/<owner>/repos for another
  user), then each one's config is read, one call each. A 404 is no config, and so no
  sibling; for the Product row, any other gh failure exits 2 (S-043-6), while the Identity
  row names that repo unread and goes on. A sibling config that can't be parsed is named
  in the row's detail and skipped

Skills (the home folder's user skills, which shadow the plugin's by name):
  SKILL_SHADOWED   a link or copy of a shipmill skill in ~/.claude/skills or ~/.agents/skills
                   that doesn't resolve into the plugin's cache, one row each, as
                   github-ship-watch's SKILL_SHADOWED reads it, with its fix: remove it, or
                   call the skill as /shipmill:<name> (#236). --fix leaves it: it is the
                   user's home folder
  SKILLS_OK        none

Plugin (spec 033: the config's [agents] plugin, "host" by default, says where it loads):
  With plugin = "host" (the default, also without the key or a config): each person
  installs the plugin on their own host, and nothing in the repo turns it on. --fix never
  creates .claude/settings.json, and changes it only to remove a committed plugin
  PLUGIN_OK        an install of shipmill@shipmill applies to the repo's folder, read from
                   `claude plugin list --json`: user scope, or local or project scope keyed
                   on the repo's main checkout; the detail names its scope and version (or
                   says claude isn't on PATH, installs not read)
  PLUGIN_MISSING   no install applies; the detail gives the command, which the skill runs
                   after asking: an install changes the person's host. --fix leaves it
  PLUGIN_COMMITTED .claude/settings.json enables shipmill@shipmill, so every contributor's
                   Claude Code is offered it (D-59, #778): --fix removes it from
                   enabledPlugins, and the shipmill entry from extraKnownMarketplaces when
                   no other enabled <name>@shipmill uses it, keeping every other key, the
                   indent, and the trailing newline; it drops an object left empty, and
                   deletes the file when no key is left. Set [agents] plugin = "repo" to
                   keep it instead
  With plugin = "repo": .claude/settings.json enables it, so every session in the repo
  loads the skills
  PLUGIN_MISSING   shipmill@shipmill is not enabled; --fix adds the marketplace and
                   enables it, keeping every other key
  PLUGIN_OK        enabled
  In either mode:
  PLUGIN_DISABLED  enabledPlugins sets it to false on purpose; --fix leaves it
  PLUGIN_OUTDATED  in place of a PLUGIN_OK, when the user-scope install is behind shipmill's
                   latest release, with its one update, as github-ship-watch's
                   SHIPMILL_OUTDATED reads it (spec 039); and a `gate:` row when the install a
                   session loads is behind, which the gate reports and still starts sessions
                   on (spec 031). --fix leaves it
  PLUGIN_SHADOWING in place of a PLUGIN_OK too, when the host has project- or local-scope
                   installs of shipmill@shipmill, as github-ship-watch's PLUGIN_SHADOWING
                   reads them: one row, whose fix is `uvx shipmill==<version> plugin-clean`
                   (spec 039). --fix leaves the installs as they are
  [agents] plugin other than "host" or "repo", or not a string, exits 2

Labels (the triage skills and shipmill read them):
  LABELS_MISSING   some of postponed, blocked, shipmill-hold, text-wait (an
                   issue's wait no blocked-by relation records, spec 126,
                   S-160-23), the config's
                   blocker_label (default release-blocker), and, with an [agents]
                   section in either mode, needs-decision, role:maintainer and
                   role:<name> for each role [agents.roles] defines (a role's item,
                   spec 036; roles that isn't a table, or a name outside
                   [a-z0-9][a-z0-9-]{0,44}, exits 2), human (a person's item,
                   spec 017), shipmill-upgrade-later (a config upgrade's "not
                   now", spec 014), upstream (a report for another repo, spec
                   038), decided (a notify decision, spec 030), and
                   shipmill-direction (the question for a missing direction,
                   spec 034), opportunity and planned (product intake's
                   opportunity and its accept, spec 068), expedite and
                   fixed-date (an accepted opportunity's class of service,
                   spec 070), and rule-proposal (the weekly retro's proposed
                   rule, spec 077) don't exist, with
                   [agents] app_id also
                   shipmill-permission (the App owner's item for a permission
                   to grant, spec 060), and with a [land.window] section, with
                   or without [agents], its queued_label (default land-queued,
                   the land window's queue, spec 056), and with [autonomy] revert
                   propose or act, revert (the revert pull request, spec 079; a
                   value outside the three levels exits 2); --fix creates
                   them on GitHub through `uvx shipmill==<version> gh` (the version in
                   the plugin's .claude-plugin/plugin.json, spec 031) when the config has
                   an [agents] section (spec 012, spec 050), as the App with app_id,
                   else with plain gh; a `shipmill gh`
                   exit 2 stops --fix, never retried with plain gh, and a missing or
                   malformed plugin.json exits 2 naming it
  LABELS_OK        all exist

Branches (the repo setting delete_branch_on_merge; github-pr-triage's stacked merges rely
on GitHub retargeting a stacked PR when the branch under it is deleted):
  BRANCH_DELETE_OFF  merged PR branches stay on GitHub; --fix turns the setting on, with
                     plain gh even with app_id set: the App has no Administration permission
  BRANCH_DELETE_ON   GitHub deletes a PR's branch when it merges

Whether the gate lands open pull requests is [autonomy] land's (spec 040), which
AUTONOMY_IMPLICIT asks for; [agents] prs is deprecated and read here no more.

Runner (spec 015; a warning, read only when release.yml passes shipmill's prepare.yml or
land.yml a runs-on other than ubuntu-latest and a lane sets quiet_minutes above 0):
  RUNNER_SHARED  a workflow named by an environment's workflow or a lane's dispatch has a
                 job whose runs-on labels are the same set as shipmill's, a subset, or a
                 superset, one row per workflow: the settle wait holds that runner for up
                 to quiet_minutes after each push, and a deploy queues behind it. A job
                 whose runs-on is an expression (${{ ... }}) or a runner group's mapping
                 isn't compared. --fix leaves it

Contributor rules (a warning, read only when the config's [changelog] sets fragments):
  CHANGELOG_RULES  a line of CLAUDE.md, AGENTS.md, CONTRIBUTING.md, .github/CONTRIBUTING.md,
                   or docs/CONTRIBUTING.md that mentions Unreleased, one row each, as
                   <file>:<line>: with fragments on, each pull request adds a fragment and
                   leaves CHANGELOG.md alone, so a rule to edit Unreleased is stale. The
                   repo's own docs are the maintainer's (D-42): --fix leaves them

Gate checkout (a warning, read only on a Mac with the repo's gate job in ~/Library/LaunchAgents):
  GATE_IN_TMP    the job's WorkingDirectory is under the main checkout's tmp/, where
                 shipmill-setup put the gate's checkout before #1156: a cleanup of tmp/
                 deletes it, and launchd then fails every tick with exit 78 (#1155). The
                 detail names the folder and ~/.local/share/shipmill/gates/<owner>/<name>,
                 where shipmill-setup's Move the gate step moves it once the person agrees.
                 --fix leaves it: the job and the folder are the person's. A job with no
                 WorkingDirectory exits 2

Exit 0 when every row is RELEASE_READY, AGENTS_OK, IDENTITY_APP, IDENTITY_HOST, IDENTITY_NONE,
PRODUCT_OK, PLUGIN_OK, SKILLS_OK, LABELS_OK, or BRANCH_DELETE_ON (RUNNER_SHARED,
CHANGELOG_RULES, GATE_IN_TMP, and IDENTITY_UNCHOSEN without an [agents] section, warnings,
leave the exit code alone), 1 otherwise (AGENTS_NO_WRITE, AGENTS_NO_APP, AGENTS_NO_MODE,
AGENTS_UNPREFIXED, AUTONOMY_IMPLICIT, IDENTITY_UNCHOSEN with an [agents] section,
PRODUCT_LISTED, PRODUCT_SIBLINGS, PLUGIN_COMMITTED, PLUGIN_OUTDATED, PLUGIN_SHADOWING, and
SKILL_SHADOWED included; --fix reads the rows after its changes, so a PLUGIN_COMMITTED it
removed reads as the host's install), 2 on bad input, a malformed
settings.json or config (its [agents] read as github-ship-watch reads it; its [lanes] and
[environments] too when the runner is read; its [autonomy] with an [agents] section), both
config files,
a runs-on in release.yml that isn't a label or a quoted JSON list of labels, a git or gh
failure (a failed read of the repo setting never reads as off), or a malformed
`claude plugin list --json`.
Needs git and an authenticated gh, uvx for --fix's labels with an [agents] section, and claude on PATH
to read the plugin's installs.

The logic of shipmill-setup's setup_state.py, moved as it is (spec 148, S-148-9): the script keeps
the guard and the shim, and `shipmill state setup` calls main here.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import re
import shutil
import sys
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from types import ModuleType
from typing import Any, NoReturn

from shipmill import model
from shipmill.domain import ShipmillError
from shipmill.domain.release.version import Version
from shipmill.policy import requires
from shipmill.scripts import gh_call

# github-ship-watch's watch_state.py: one reading of the plugin's installs for both skills; not
# moved yet, so loaded from the package's skills folder, the one the script sat in (spec 148)
CONFIG = Path(".github/shipmill.toml")
CALLER = Path(".github/workflows/release.yml")
SETTINGS = Path(".claude/settings.json")
PLUGIN = "shipmill@shipmill"
# SHIPMILL_VERSION's clause when the install a session loads is behind (spec 031: reported, never a pause)
SESSION_BEHIND = re.compile(r"; (a session loads [^;]*, older than v[^;]+)")
MARKETPLACE = {"source": {"source": "github", "repo": "shipmill/shipmill"}, "autoUpdate": True}
# Where release.yml calls shipmill from: the repo, and its path before it moved to the org
SHIPMILL_REPOS = ("shipmill/shipmill/", "romamo/shipmill/")
# The labels setup creates, each name's (color, description) a *_STYLE: a checked copy of
# shipmill.label_registry, which tests/test_label_registry_skills.py holds them to (spec 128)
LABELS = {
    "postponed": ("c5def5", "Triage decided not now; revisited after the next stable release"),
    "blocked": ("fbca04", "Waits on another issue, here or upstream"),
    "shipmill-hold": ("000000", "While open, no lane releases except a hotfix started by hand"),
    # spec 126: chains.py link and unlink write it, with or without [agents]
    "text-wait": ("c2e0c6", "A wait no blocked-by relation records (written by shipmill)"),
}
BLOCKER = ("b60205", "Holds the release lanes the policy names until closed")
# Wanted only with [agents] mode = "headless" (spec 005): a session's question waits under it
NEEDS_DECISION = "needs-decision"
NEEDS_DECISION_STYLE = ("d876e3", "A shipmill session asked a question here; waits for a reply")
# Wanted wherever needs-decision is (spec 017): a person's item, which its assignees do
HUMAN = "human"
HUMAN_STYLE = ("0e8a16", "A person's item: its assignees do it, and a shipmill session hands it off")
# Wanted wherever needs-decision is (spec 036): a role's item, role:maintainer and role:<name> for
# each role [agents.roles] defines; a name as shipmill's, so the label fits GitHub's 50 characters
ROLE = "role:"
ROLE_NAME = re.compile(r"[a-z0-9][a-z0-9-]{0,44}")
MAINTAINER = "maintainer"
# Wanted with an [agents] section too (spec 014): a session marks a config upgrade's "not now" with it
UPGRADE_LATER = "shipmill-upgrade-later"
# Wanted once [autonomy] revert isn't observe (spec 079): the revert pull request `shipmill revert open` opens
REVERT = "revert"
REVERT_STYLE = ("b60205", "Backs out merges that turned the default branch red (spec 079)")  # revert.py's (spec 128)
REVERT_LEVELS = ("observe", "propose", "act")
UPGRADE_LATER_STYLE = ("ededed", "A config upgrade the maintainer put off until shipmill changes it")
# Wanted wherever needs-decision is (spec 038): a report of a fault another repo owns, which waits outside
UPSTREAM = "upstream"
UPSTREAM_STYLE = ("5319e7", "A report for another repo: the product's coordinator or the maintainer routes it")
# Wanted wherever needs-decision is (spec 030): an agent's notify decision, which the maintainer may veto
DECIDED = "decided"
DECIDED_STYLE = ("bfd4f2", "A shipmill session decided here without waiting; the maintainer may veto it")
# Wanted wherever needs-decision is (spec 034): shipmill's question for the product's direction
DIRECTION = "shipmill-direction"
DIRECTION_STYLE = ("1d76db", "shipmill's question for the product's direction")
# Wanted wherever needs-decision is (spec 070): the classes of service a person adds to an
# accepted opportunity; a build issue never carries one
EXPEDITE = "expedite"
EXPEDITE_STYLE = ("b60205", "Class of service: the maintainer chose to expedite this accepted outcome")
FIXED_DATE = "fixed-date"
FIXED_DATE_STYLE = ("fbca04", "Class of service: this accepted outcome is due by its milestone's due date")
# Wanted wherever needs-decision is (spec 068): product intake's opportunity, and the label the
# maintainer accepts it with
OPPORTUNITY = "opportunity"
OPPORTUNITY_STYLE = ("0e8a16", "A user outcome waiting for the maintainer to accept or decline")
PLANNED = "planned"
PLANNED_STYLE = ("1d76db", "Accepted opportunity, goes through the spec gate")
# Wanted wherever needs-decision is (spec 077): the weekly retro's proposed rule for a finding
# that recurred, which the maintainer accepts or declines
RULE_PROPOSAL = "rule-proposal"
RULE_PROPOSAL_STYLE = ("c5def5", "A rule or check the weekly retro proposes for a recurring review finding")
# Wanted with [agents] app_id (spec 060): the App's owner's item for a permission a release
# added, which the gate finds its issue by
PERMISSION = "shipmill-permission"
PERMISSION_STYLE = ("d93f0b", "A permission the App's owner grants and accepts on its installation")
# Wanted with [land.window] (spec 056): a held pull request waiting for the land window, named
# by the section's queued_label
QUEUED_DEFAULT = "land-queued"
QUEUED_STYLE = ("fef2c0", "A held pull request queued for the land window; it merges once the window allows")
# D-98 (superseding D-19): the gate runs without an App, but setup isn't done until one is
# connected, unless [agents] identity records the owner's choice of "host" or "none"
NO_APP = (
    "no app connected: sessions write as the host's gh login, so you can't approve their PRs"
    " and GitHub won't notify you of their mentions; run shipmill-setup's step 3 (app-create)"
)
NO_WRITE = (
    "identity = \"none\": the gate's sessions stop at their first write, since agents don't write to GitHub"
    ' here; remove the [agents] prompt, or choose an App (shipmill-setup\'s step 3, app-create) or identity = "host"'
)
# D-20: the gate defaults to interactive, but setup writes the mode the user chose
NO_MODE = (
    'no mode in [agents]: the gate runs interactive by default, which nobody chose; set mode = "interactive"'
    ' or mode = "headless" (shipmill-setup\'s step 4)'
)
DONE = {
    "RELEASE_READY",
    "AGENTS_OK",
    "IDENTITY_APP",
    "IDENTITY_HOST",
    "IDENTITY_NONE",
    "PRODUCT_OK",
    "PLUGIN_OK",
    "SKILLS_OK",
    "LABELS_OK",
    "BRANCH_DELETE_ON",
}
# rows that warn without being part of setup's done states: they leave the exit code alone
WARNINGS = {"RUNNER_SHARED", "CHANGELOG_RULES", "GATE_IN_TMP"}
# the repo's own contributor rules, read for a stale rule to edit Unreleased and never written (D-42)
RULES_FILES = ("CLAUDE.md", "AGENTS.md", "CONTRIBUTING.md", ".github/CONTRIBUTING.md", "docs/CONTRIBUTING.md")
UNRELEASED = re.compile(r"\bUnreleased\b")
# the runner prepare.yml's and land.yml's runs-on input defaults to (spec 015)
DEFAULT_RUNNER = "ubuntu-latest"
# a job of release.yml that calls shipmill's prepare.yml or land.yml, from a repo or locally
SHIPMILL_JOB = re.compile(r"(?:^|/)\.github/workflows/(?:prepare|land)\.ya?ml(?:@\S*)?$")
# the plugin's name: a prompt calls its skills as /shipmill:<name> (#236)
PREFIX = PLUGIN.partition("@")[0]
# shipmill's autonomy.AGENT_STAGES: the [autonomy] keys of the stages agent sessions run (spec 040)
AGENT_STAGES = ("triage", "fix", "land")
IMPLICIT = (
    "[autonomy] sets none of triage, fix, and land: how far a gate session goes was never chosen, so it"
    " comes from the defaults or the prompt's words; run shipmill-setup's Autonomy step, which writes all three"
)


@dataclass(frozen=True)
class Row:
    state: str
    detail: str
    warning: bool = False  # informational here, whatever its state: it leaves the exit code alone

    def text(self) -> str:
        return f"{self.state:<17} {self.detail}"


# gh_call (shipmill.scripts.gh_call, github-ship-watch's gh_call.py until spec 148): the one way
# shipmill's scripts run gh, a read that failed on a transient error run once more (S-011-11, #2117)


def run(cmd: list[str], cwd: Path | None = None) -> str:
    proc = gh_call.run(cmd, cwd)
    if proc.returncode != 0:
        sys.stderr.write(f"error: {' '.join(cmd[:3])}...: {proc.stderr.strip()}\n")
        raise SystemExit(2)
    return proc.stdout


def fail(message: str) -> NoReturn:
    sys.stderr.write(f"error: {message}\n")
    raise SystemExit(2)


# -- config --------------------------------------------------------------------------------


def config_file(repo_dir: Path) -> Path | None:
    path = repo_dir / CONFIG
    return path if path.is_file() else None


def check_requires(repo_dir: Path, ws: ModuleType) -> None:
    """The config's requires against the plugin's version, as watch_state.py checks it and with
    its words (spec 031): a plugin too old for the config exits 2 saying how to update"""
    config = config_file(repo_dir)
    if config is None:
        return
    try:
        raw = ws.tomllib.loads(config.read_text(encoding="utf-8"))
    except ws.tomllib.TOMLDecodeError as exc:
        fail(f"{CONFIG}: {exc}")
    if requires.KEY not in raw:
        return
    try:
        bound = requires.Requires.parse(raw[requires.KEY])
        have = Version.parse(ws.plugin_version())  # read only when the config sets one
    except (ws.Refused, ShipmillError) as refused:
        fail(str(refused).removeprefix("error: "))
    if not bound.met(have):
        sys.stderr.write(f"{requires.unmet(str(bound), str(have))}\n")
        raise SystemExit(2)


def policy_value(text: str, key: str) -> str | None:
    found = re.search(rf'^{key}\s*=\s*"([^"]*)"', text, re.MULTILINE)
    return found.group(1) if found else None


def top_level(text: str) -> str:
    """The config's keys before its first table: the release keys, never [agents]'s mode"""
    return re.split(r"^\[", text, maxsplit=1, flags=re.MULTILINE)[0]


def agents_section(repo_dir: Path) -> str | None:
    """The [agents] section's body, or None without one"""
    config = config_file(repo_dir)
    text = config.read_text(encoding="utf-8") if config else ""
    section = re.search(r"^\[agents\][^\n]*\n?(.*?)(?=^\[|\Z)", text, re.MULTILINE | re.DOTALL)
    return section.group(1) if section else None


def calls_shipmill(repo_dir: Path) -> bool:
    """release.yml calls shipmill's prepare workflow, from shipmill/shipmill (or its old
    path, romamo/shipmill) or, in shipmill itself and its forks, from a local copy"""
    caller = repo_dir / CALLER
    if not caller.is_file():
        return False
    text = caller.read_text(encoding="utf-8")
    local = repo_dir / ".github" / "workflows" / "prepare.yml"
    return any(path in text for path in SHIPMILL_REPOS) or (
        "./.github/workflows/prepare.yml" in text
        and local.is_file()
        and local.read_text(encoding="utf-8").startswith("name: shipmill prepare")
    )


def release_row(repo_dir: Path) -> Row:
    config = config_file(repo_dir)
    mode = policy_value(top_level(config.read_text(encoding="utf-8")), "mode") if config else None
    if config is None or mode is None:
        return Row("RELEASE_MISSING", f"no release keys in {CONFIG}: shipmill-setup steps 1 to 5")
    if not calls_shipmill(repo_dir):
        return Row("RELEASE_FOREIGN", f"{CALLER} doesn't call shipmill's workflows")
    if mode == "release":
        return Row("RELEASE_READY", "mode = release")
    if mode == "dry-run":
        return Row("RELEASE_DRY_RUN", "run the Release workflow by hand, then set mode = release")
    if mode == "off":
        return Row("RELEASE_OFF", "mode = off: shipmill never releases")
    fail(f"{config}: mode must be off, dry-run, or release, got {mode!r}")


def host_login() -> str:
    """The host's gh login, read for identity = "host" alone: a 404 or any other failure exits 2"""
    return gh_need(gh_get, ["gh", "api", "user", "--jq", ".login"]).strip()


def agents_row(repo_dir: Path, identity: str = "app", login: Callable[[], str] = host_login) -> Row:
    """Presence only; `shipmill gate` and the release config loader validate the section, and
    identity_of reads identity (one of IDENTITIES). A prompt without app_id is unfinished setup
    in either mode unless the owner chose otherwise (D-98, superseding D-19): identity = "none"
    reads AGENTS_NO_WRITE, since the gate's sessions stop at their first write, and identity =
    "host" skips the App, its AGENTS_OK naming the login the sessions write as (read once,
    only then). Without a mode key it is unfinished too (D-20): the gate's default,
    interactive, was never chosen"""
    section = agents_section(repo_dir)
    if section is None or not re.search(r"^prompt\s*=", section, re.MULTILINE):
        return Row("AGENTS_MISSING", f"no [agents] prompt in {CONFIG}: needed only for `shipmill gate`")
    if identity == "none":
        return Row("AGENTS_NO_WRITE", NO_WRITE)
    if identity != "host" and not sets_app_id(section):
        return Row("AGENTS_NO_APP", NO_APP)
    if not re.search(r"^[ \t]*mode\s*=", section, re.MULTILINE):
        return Row("AGENTS_NO_MODE", NO_MODE)
    if identity == "host":
        return Row("AGENTS_OK", f'[agents] has a prompt and mode, and identity = "host": sessions write as {login()}')
    return Row("AGENTS_OK", "[agents] has a prompt, app_id, and mode")


def unprefixed(prompt: str, names: list[str]) -> list[str]:
    """The skills in names the prompt calls as /<name>, in order, each once. /shipmill:<name>,
    a path such as skills/<name>/, and a longer name that starts with one are no call"""
    if not names:
        return []
    alternatives = "|".join(re.escape(name) for name in names)
    found = re.findall(rf"(?<![\w/:.-])/({alternatives})(?![\w/-])", prompt)
    return list(dict.fromkeys(found))


def prompt_rows(repo_dir: Path, ws: ModuleType) -> list[Row]:
    """AGENTS_UNPREFIXED when the [agents] prompt calls a shipmill skill without the plugin's
    prefix (#236); the config's [agents] is read as watch_state.py reads it"""
    config = config_file(repo_dir)
    if config is None:
        return []
    try:
        table = ws.agents_table(config.read_text(encoding="utf-8"), config)
    except ws.Refused as refused:
        fail(str(refused).removeprefix("error: "))
    raw = (table or {}).get("prompt")
    if raw is None or not raw.startswith('"'):  # no prompt, or not a string: the gate refuses it
        return []
    found = unprefixed(json.loads(raw), ws.skill_names())
    if not found:
        return []
    calls = ", ".join(f"/{name}" for name in found)
    fixed = ", ".join(f"/{PREFIX}:{name}" for name in found)
    return [
        Row(
            "AGENTS_UNPREFIXED",
            f"[agents] prompt calls {calls}: a skill of that name in ~/.claude/skills or ~/.agents/skills"
            f" runs in place of the plugin's; write {fixed}",
        )
    ]


def autonomy_rows(repo_dir: Path, ws: ModuleType) -> list[Row]:
    """AUTONOMY_IMPLICIT when the config has an [agents] section and its [autonomy] sets none
    of the agent stages (spec 040); the levels are shipmill's to validate"""
    if agents_section(repo_dir) is None or agent_stages_set(repo_dir, ws):
        return []
    return [Row("AUTONOMY_IMPLICIT", IMPLICIT)]


def agent_stages_set(repo_dir: Path, ws: ModuleType) -> list[str]:
    """The agent stages [autonomy] sets, in AGENT_STAGES' order, read as watch_state.py reads the
    config: with tomllib on Python 3.11+, a plain [autonomy] table on 3.10. An autonomy that
    isn't a table exits 2"""
    config = repo_dir / CONFIG
    text = config.read_text(encoding="utf-8")
    if ws.tomllib is None:
        return agent_stages_set_310(text, config, ws)
    try:
        raw = ws.tomllib.loads(text)
    except ws.tomllib.TOMLDecodeError as exc:
        fail(f"{config}: {exc}")
    table = raw.get("autonomy", {})
    if not isinstance(table, dict):
        fail(f"{config}: autonomy must be a table, got {type(table).__name__}")
    return [stage for stage in AGENT_STAGES if stage in table]


def agent_stages_set_310(text: str, config: Path, ws: ModuleType) -> list[str]:
    """agent_stages_set on Python 3.10, without tomllib: keys that start their lines in a plain
    [autonomy] table, or an [autonomy.<stage>] table; an autonomy set from the top level (a
    dotted key or an inline table) is refused rather than misread"""
    tables = ws.toml_tables(text)
    if re.search(r"^\s*[\"']?autonomy[\"']?\s*[.=]", tables.get("", ""), re.MULTILINE):
        fail(f"{config}: can't read [autonomy] on Python 3.10: use 3.11+ or a plain [autonomy] table")
    body = tables.get("autonomy", "")
    found = []
    for stage in AGENT_STAGES:
        key = re.search(rf"^\s*[\"']?{stage}[\"']?\s*[.=]", body, re.MULTILINE)
        if key is not None or f"autonomy.{stage}" in tables:
            found.append(stage)
    return found


# -- product -------------------------------------------------------------------------------

NOT_FOUND = re.compile(r"\(HTTP 404\)")  # gh's words for a 404: "gh: Not Found (HTTP 404)"
APP_ID = re.compile(r"[1-9][0-9]*")  # shipmill reads [agents] app_id as a positive integer
# a line of the owner's repo listing, as the listing's --jq writes it: archived, then owner/name
LISTED = re.compile(r"(true|false) ([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+)")
LISTING_JQ = '.[] | "\\(.archived) \\(.full_name)"'
RAW = "Accept: application/vnd.github.raw"
STEP = "shipmill-setup's Product step"


class GhFailed(Exception):
    """A gh read that failed with anything but 404: the whole command, and gh's own words"""

    def __init__(self, cmd: list[str], stderr: str) -> None:
        super().__init__(f"{' '.join(cmd)}: {stderr}")
        self.reason = stderr.splitlines()[0][:120] if stderr else "gh failed with no message"


def gh_try(cmd: list[str]) -> str | None:
    """A gh read: its output, or None when GitHub answers 404; any other failure raises GhFailed"""
    proc = gh_call.run(cmd)
    if proc.returncode == 0:
        return proc.stdout
    if NOT_FOUND.search(proc.stderr):
        return None
    raise GhFailed(cmd, proc.stderr.strip())


def gh_strict(gh: Callable[[list[str]], str | None]) -> Callable[[list[str]], str | None]:
    """gh, with a GhFailed turned into exit 2, the whole command naming the repo read"""

    def read(cmd: list[str]) -> str | None:
        try:
            return gh(cmd)
        except GhFailed as failed:
            sys.stderr.write(f"error: {failed}\n")
            raise SystemExit(2) from None

    return read


def gh_get(cmd: list[str]) -> str | None:
    """A gh read: its output, or None when GitHub answers 404; any other failure exits 2"""
    return gh_strict(gh_try)(cmd)


def gh_need(gh: Callable[[list[str]], str | None], cmd: list[str]) -> str:
    """A gh read that must find what it reads: a 404 exits 2 too"""
    out = gh(cmd)
    if out is None:
        fail(f"{' '.join(cmd)}: not found")
    return out


def owner_repos(repo: str, gh: Callable[[list[str]], str | None]) -> list[str]:
    """The owner's unarchived repos other than this one, as owner/name, sorted with case
    ignored: the gh login's own account lists its private repos through /user/repos, an
    organization through /orgs, another user through /users. One listing, paged. The login is
    read for a user owner alone: a gate session's gh runs on the App's installation token,
    which `gh api user` refuses"""
    owner = repo.partition("/")[0]
    kind = gh_need(gh, ["gh", "api", f"users/{owner}", "--jq", ".type"]).strip()
    if kind not in ("Organization", "User"):
        fail(f"users/{owner}: expected the type Organization or User, got {kind!r}")
    if kind == "Organization":
        endpoint = f"orgs/{owner}/repos?per_page=100"
    elif gh_need(gh, ["gh", "api", "user", "--jq", ".login"]).strip().lower() == owner.lower():
        endpoint = "user/repos?affiliation=owner&per_page=100"
    else:
        endpoint = f"users/{owner}/repos?per_page=100"
    listing = gh_need(gh, ["gh", "api", "--paginate", endpoint, "--jq", LISTING_JQ])
    found: dict[str, str] = {}
    for line in listing.splitlines():
        if not line.strip():
            continue
        entry = LISTED.fullmatch(line.strip())
        if entry is None:
            fail(f"{endpoint}: expected '<archived> <owner/name>', got {line.strip()!r}")
        archived, name = entry.group(1) == "true", f"{entry.group(2)}/{entry.group(3)}"
        if archived or entry.group(2).lower() != owner.lower() or name.lower() == repo.lower():
            continue
        found.setdefault(name.lower(), name)
    return [found[key] for key in sorted(found)]


def has_product(text: str, config: Path, ws: ModuleType) -> bool:
    """Whether the config has a [product] table in any form, standalone = true too (spec 043),
    read as watch_state.py reads it: a table shipmill would refuse exits 2"""
    try:
        ws.product_repos(text, config)
        if ws.tomllib is None:
            return ws.product_table_310(text, config) is not None
    except ws.Refused as refused:
        fail(str(refused).removeprefix("error: "))
    return "product" in ws.tomllib.loads(text)


def product_rows(
    repo: str, repo_dir: Path, ws: ModuleType, gh: Callable[[list[str]], str | None] = gh_get
) -> list[Row]:
    """The Product row (spec 043), the first that applies: PRODUCT_LISTED, PRODUCT_SIBLINGS,
    then PRODUCT_OK. Siblings are read only with [agents] app_id and no [product], through gh
    reads alone, so --fix has nothing to change here"""
    config = config_file(repo_dir)
    if config is None:
        return [Row("PRODUCT_OK", "no [agents] app_id: a product's repos meet through the App, siblings not read")]
    text = config.read_text(encoding="utf-8")
    try:
        app_id = (ws.agents_table(text, config) or {}).get("app_id")
    except ws.Refused as refused:
        fail(str(refused).removeprefix("error: "))
    if app_id is None:
        return [Row("PRODUCT_OK", "no [agents] app_id: a product's repos meet through the App, siblings not read")]
    if APP_ID.fullmatch(app_id) is None:
        fail(f"{config}: [agents] app_id must be a positive integer, got {app_id}")
    if has_product(text, config, ws):
        return [Row("PRODUCT_OK", f"{CONFIG} sets [product]")]
    siblings, listing, skipped = [], [], []
    for name in owner_repos(repo, gh):
        found = gh(["gh", "api", "-H", RAW, f"repos/{name}/contents/{CONFIG.as_posix()}"])
        if found is None:  # no config, so no sibling
            continue
        where = Path(f"{name}:{CONFIG.as_posix()}")
        try:
            if (ws.agents_table(found, where) or {}).get("app_id") != app_id:
                continue
            repos = ws.product_repos(found, where)
        except ws.Refused as refused:  # another repo's to fix: named, and skipped
            skipped.append(str(refused).removeprefix("error: "))
            continue
        siblings.append(name)
        if repos is not None and repo.lower() in {listed.lower() for listed in repos}:
            listing.append(name)
    unread = "".join(f"; skipped, its config can't be read: {reason}" for reason in skipped)
    if listing:
        homes = " or ".join(f'home = "{name}"' for name in listing)
        pick = "; the maintainer picks one" if len(listing) > 1 else ""
        verb = "lists" if len(listing) == 1 else "list"
        detail = f"{', '.join(listing)} {verb} {repo} in [product] repos: write [product] {homes} in {CONFIG}{pick}"
        return [Row("PRODUCT_LISTED", f"{detail} ({STEP}){unread}")]
    if siblings:
        verb = "sets" if len(siblings) == 1 else "set"
        detail = (
            f"{', '.join(siblings)} {verb} app_id {app_id} too and {CONFIG} has no [product]: {STEP} asks whether"
            " they make up one product, and writes home, repos, or standalone = true"
        )
        return [Row("PRODUCT_SIBLINGS", f"{detail}{unread}")]
    owner = repo.partition("/")[0]
    return [Row("PRODUCT_OK", f"no other repo of {owner} sets app_id {app_id}{unread}")]


# -- identity (spec 082) -------------------------------------------------------------------

# [agents] identity, as shipmill's agents.WriteAs reads it: "app" is the default, also when absent
IDENTITIES = ("app", "host", "none")
IDENTITY_VALUES = '"app" (the default), "host", or "none"'
KEYS = Path(".config") / "shipmill"  # under the home folder: the App's key file, app-<app_id>.pem (spec 004)
KEY_FILE = re.compile(r"app-([1-9][0-9]*)\.pem")
CHOICES = (
    'the App (app_id = <id>, from `shipmill app-create`), your own login (identity = "host"),'
    ' or nobody (identity = "none")'
)


@dataclass(frozen=True)
class Identity:
    """Whom agents write to GitHub as (spec 082), read from [agents]: app_id, then identity"""

    section: bool  # the config has an [agents] section
    app_id: str | None  # [agents] app_id as TOML writes it, a positive integer
    identity: str  # one of IDENTITIES


def identity_of(repo_dir: Path, ws: ModuleType) -> Identity:
    """[agents] app_id and identity, read as watch_state.py reads [agents] (Python 3.10 too) and
    validated as shipmill's AgentsConfig.parse validates them: an identity other than the three
    values, or one that isn't a string, exits 2, and so does "host" or "none" with app_id"""
    config = config_file(repo_dir)
    if config is None:
        return Identity(False, None, "app")
    try:
        table = ws.agents_table(config.read_text(encoding="utf-8"), config)
    except ws.Refused as refused:
        fail(str(refused).removeprefix("error: "))
    if table is None:
        return Identity(False, None, "app")
    app_id = table.get("app_id")
    if app_id is not None and APP_ID.fullmatch(app_id) is None:
        fail(f"{config}: [agents] app_id must be a positive integer, got {app_id}")
    raw = table.get("identity", '"app"')
    value = json.loads(raw) if raw.startswith('"') else None
    if value not in IDENTITIES:
        fail(f"{config}: [agents] identity must be {IDENTITY_VALUES}, got {raw}")
    if value != "app" and app_id is not None:
        fail(
            f'{config}: [agents] identity = "{value}" and [agents] app_id can\'t both be set: a repo with an App'
            " writes as the App; delete one of them"
        )
    return Identity(True, app_id, value)


def known_apps(
    repo: str, home: Path, ws: ModuleType, gh: Callable[[list[str]], str | None]
) -> tuple[dict[str, list[str]], list[str]]:
    """The Apps the host already has, each id mapped to where it was found, in id order: a key
    file at ~/.config/shipmill/app-<app_id>.pem (listed by name, never opened), and the app_id
    of each sibling's default-branch config, the owner's repos the Product row lists (spec 043).
    Then the repos whose config read failed with anything but 404, each as `owner/name (unread:
    <reason>)`: the reads are best effort (#1375), while the owner's listing exits 2 on a failure"""
    found: dict[str, list[str]] = {}
    unread: list[str] = []
    keys = home / KEYS
    if keys.is_dir():
        for name in sorted(path.name for path in keys.iterdir()):
            key = KEY_FILE.fullmatch(name)
            if key is not None:
                found.setdefault(key.group(1), []).append(f"key at ~/{(KEYS / name).as_posix()}")
    for name in owner_repos(repo, gh_strict(gh)):
        try:
            text = gh(["gh", "api", "-H", RAW, f"repos/{name}/contents/{CONFIG.as_posix()}"])
        except GhFailed as failed:  # a 5xx, a rate limit, SAML: named, and the row goes on
            unread.append(f"{name} (unread: {failed.reason})")
            continue
        if text is None:  # no config, so no App there
            continue
        try:
            app_id = (ws.agents_table(text, Path(f"{name}:{CONFIG.as_posix()}")) or {}).get("app_id")
        except ws.Refused:  # another repo's to fix, as the Product row skips it
            continue
        if app_id is not None and APP_ID.fullmatch(app_id) is not None:
            found.setdefault(app_id, []).append(name)
    return {app_id: found[app_id] for app_id in sorted(found, key=int)}, unread


def identity_row(
    repo: str, chosen: Identity, home: Path, ws: ModuleType, gh: Callable[[list[str]], str | None] = gh_try
) -> Row:
    """The Identity row (spec 082), the first that applies: IDENTITY_APP, IDENTITY_HOST,
    IDENTITY_NONE, then IDENTITY_UNCHOSEN, which is a warning without an [agents] section.
    gh raises GhFailed on a failure other than 404, as gh_try does: a sibling's config read
    that fails is named unread (#1375)"""
    if chosen.app_id is not None:
        return Row("IDENTITY_APP", f"agents write to GitHub as the App {chosen.app_id} ([agents] app_id)")
    if chosen.identity == "host":
        return Row("IDENTITY_HOST", '[agents] identity = "host": agents write to GitHub as the host\'s gh login')
    if chosen.identity == "none":
        return Row("IDENTITY_NONE", '[agents] identity = "none": agents don\'t write to GitHub here; a person posts')
    apps, unread = known_apps(repo, home, ws, gh)
    named = (
        "; the host's Apps: " + ", ".join(f"{app_id} ({', '.join(where)})" for app_id, where in apps.items())
        if apps
        else "; the host has no App yet"
    )
    skipped = f"; a sibling's app_id may be missing: {', '.join(unread)}" if unread else ""
    detail = (
        f"whom agents write to GitHub as isn't chosen in [agents] of {CONFIG}: {CHOICES};"
        f" shipmill-setup asks once and records it{named}{skipped}"
    )
    return Row("IDENTITY_UNCHOSEN", detail, warning=not chosen.section)


# -- plugin --------------------------------------------------------------------------------


def load_settings(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        fail(f"{path}: {exc}")
    if not isinstance(data, dict):
        fail(f"{path}: the top level must be a JSON object")
    for key in ("extraKnownMarketplaces", "enabledPlugins"):
        if not isinstance(data.get(key, {}), dict):
            fail(f"{path}: {key} must be a JSON object")
    return data


def plugin_row(settings: dict[str, Any]) -> Row:
    enabled = settings.get("enabledPlugins", {}).get(PLUGIN)
    if enabled is True:
        return Row("PLUGIN_OK", f"{SETTINGS} enables {PLUGIN}")
    if enabled is False:
        return Row("PLUGIN_DISABLED", f"{SETTINGS} disables {PLUGIN} on purpose")
    return Row("PLUGIN_MISSING", f"{SETTINGS} doesn't enable {PLUGIN}")


SHADOWING = "PLUGIN_SHADOWING"  # watch_state.py's row, shown as it is (S-039-6)


def plugin_rows(settings: dict[str, Any], outdated: Callable[[], list[Row]]) -> list[Row]:
    """plugin_row, and with the plugin enabled, the PLUGIN_OUTDATED and PLUGIN_SHADOWING rows
    in its place (#233, spec 039); outdated reads them only then"""
    row = plugin_row(settings)
    if row.state != "PLUGIN_OK":
        return [row]
    return outdated() or [row]


HOST, REPO = "host", "repo"  # [agents] plugin (spec 033): per person, or committed for the repo
PLUGIN_MODES = (HOST, REPO)
# An install at user scope: the command PLUGIN_MISSING gives with plugin = "host", run after asking
INSTALL = "claude plugin marketplace add shipmill/shipmill && claude plugin install shipmill@shipmill --scope user"
INSTALL_PRECEDENCE = ("local", "project", "user")  # the most specific install that applies is named


def plugin_mode(repo_dir: Path, ws: ModuleType) -> str:
    """[agents] plugin, read as watch_state.py reads [agents]: "host" without the key, the
    section, or a config; any other value, or one that isn't a string, exits 2 (S-033-1)"""
    config = config_file(repo_dir)
    if config is None:
        return HOST
    try:
        table = ws.agents_table(config.read_text(encoding="utf-8"), config)
    except ws.Refused as refused:
        fail(str(refused).removeprefix("error: "))
    raw = (table or {}).get("plugin")
    if raw is None:
        return HOST
    value = json.loads(raw) if raw.startswith('"') else None
    if value not in PLUGIN_MODES:
        fail(f'{config}: [agents] plugin must be "host" (the default) or "repo", got {raw}')
    return str(value)


def host_install(plugins: object, project: Path) -> tuple[str, str] | None:
    """The install of the plugin that applies to the project, from `claude plugin list
    --json`: the most specific of local or project scope keyed on the project, then user
    scope, as (scope, version); None when none applies. A malformed listing exits 2"""
    if not isinstance(plugins, list):
        fail("claude plugin list --json: expected a JSON array")
    found: dict[str, str] = {}
    for entry in plugins:
        if not isinstance(entry, dict) or entry.get("id") != PLUGIN:
            continue
        scope, version, where = entry.get("scope"), entry.get("version"), entry.get("projectPath")
        if not isinstance(scope, str) or not isinstance(version, str) or not isinstance(where, (str, type(None))):
            fail(f"claude plugin list --json: {PLUGIN} install {entry!r}")
        applies = (scope == "user" and where is None) or (
            scope in ("local", "project") and where is not None and Path(where) == project
        )
        if applies:
            found.setdefault(scope, version)
    return next(((scope, found[scope]) for scope in INSTALL_PRECEDENCE if scope in found), None)


def host_plugin_rows(
    settings: dict[str, Any], plugins: Callable[[], object], project: Path, outdated: Callable[[], list[Row]]
) -> list[Row]:
    """The Plugin rows with plugin = "host" (spec 033). plugins is `claude plugin list --json`
    parsed, None when claude isn't on PATH; it and outdated are read only when the settings
    neither disable nor commit the plugin"""
    enabled = settings.get("enabledPlugins", {}).get(PLUGIN)
    if enabled is False:
        return [Row("PLUGIN_DISABLED", f"{SETTINGS} disables {PLUGIN} on purpose")]
    if enabled is True:
        detail = (
            f"{SETTINGS} enables {PLUGIN}, so every contributor's Claude Code is offered it, but [agents] plugin"
            f' is "host" (the default): --fix removes "{PLUGIN}" from enabledPlugins (and the "shipmill" entry'
            ' from extraKnownMarketplaces when no other plugin uses it), or set plugin = "repo" in [agents] to'
            " keep it"
        )
        return [Row("PLUGIN_COMMITTED", detail)]
    listed = plugins()
    if listed is None:
        row = Row("PLUGIN_OK", "claude isn't on PATH, installs not read")
    else:
        install = host_install(listed, project)
        if install is None:
            return [Row("PLUGIN_MISSING", f"no install of {PLUGIN} applies to {project}: {INSTALL}")]
        scope, version = install
        keyed = "" if scope == "user" else f" for {project}"
        row = Row("PLUGIN_OK", f"{PLUGIN} {version} is installed at {scope} scope{keyed}")
    return outdated() or [row]


def main_folder(repo_dir: Path, ws: ModuleType) -> Path:
    """The checkout's project folder, a worktree's main checkout"""
    try:
        folder: Path = ws.project_folder(repo_dir, os.environ)
    except ShipmillError as refused:
        fail(str(refused).removeprefix("error: "))
    return folder


def listed_plugins(ws: ModuleType) -> object:
    """`claude plugin list --json`, parsed; None when claude isn't on PATH"""
    claude = shutil.which("claude")
    if claude is None:
        return None
    try:
        return ws.claude_json(claude, "plugin", "list")
    except ShipmillError as refused:
        fail(str(refused).removeprefix("error: "))


def fix_plugin(settings_path: Path, settings: dict[str, Any], mode: str) -> dict[str, Any]:
    """--fix's plugin step: with plugin = "repo", the marketplace and enabledPlugins written
    into the settings when they don't enable it, keeping every other key; with "host", a
    committed plugin removed (S-033-3, #778), and otherwise the settings file never created
    or changed (S-033-2). A plugin disabled on purpose is left in either mode"""
    if mode == HOST:
        if settings.get("enabledPlugins", {}).get(PLUGIN) is not True:
            return settings
        kept = remove_plugin(settings)
        if kept:
            text = settings_path.read_text(encoding="utf-8")
            settings_path.write_text(json_like(kept, text), encoding="utf-8")
        else:
            settings_path.unlink()
        return kept
    if plugin_row(settings).state != "PLUGIN_MISSING":
        return settings
    merged = enable_plugin(settings)
    settings_path.parent.mkdir(exist_ok=True)
    settings_path.write_text(json.dumps(merged, indent=2) + "\n", encoding="utf-8")
    return merged


def remove_plugin(settings: dict[str, Any]) -> dict[str, Any]:
    """The settings without shipmill@shipmill in enabledPlugins, and without the shipmill
    marketplace when no other enabled <name>@shipmill uses it; an object left empty is
    dropped, and every other key keeps its place"""
    marketplace = PLUGIN.partition("@")[2]
    plugins = {name: on for name, on in settings["enabledPlugins"].items() if name != PLUGIN}
    used = any(on is True and name.partition("@")[2] == marketplace for name, on in plugins.items())
    known = dict(settings.get("extraKnownMarketplaces", {}))
    if not used:
        known.pop(marketplace, None)
    kept = dict(settings)
    for key, value in (("enabledPlugins", plugins), ("extraKnownMarketplaces", known)):
        if key not in kept:
            continue
        if value:
            kept[key] = value
        else:
            del kept[key]
    return kept


def json_like(data: dict[str, Any], original: str) -> str:
    """data as JSON in the original's layout: its indent (none for a file on one line) and
    its trailing newline, or none"""
    found = re.search(r'^([ \t]+)"', original, re.MULTILINE)
    text = json.dumps(data, indent=found.group(1) if found else None, ensure_ascii=False)
    return text + "\n" if original.endswith("\n") else text


def watch_module() -> ModuleType:
    """watch_state.py's logic: the package's shipmill.state.watch (S-148-7), loading no file"""
    return importlib.import_module("shipmill.state.watch")


def outdated_installs(repo: str, repo_dir: Path, ws: ModuleType) -> list[Row]:
    """watch_state.py's SHIPMILL_OUTDATED rows as PLUGIN_OUTDATED, each detail `<subject>:
    <detail>`: the user install with its single update (spec 039); then, when the install a
    session loads is behind, SHIPMILL_VERSION's words for it: the gate's sessions run that
    release's skills until it is updated (spec 031); then its PLUGIN_SHADOWING row, the
    project- and local-scope installs on the host with plugin-clean's fix (S-039-6)"""
    try:
        rows = ws.shipmill_rows(repo, repo_dir, host_wide=False)  # the repo's keyed installs (#764)
    except ShipmillError as refused:
        fail(str(refused).removeprefix("error: "))
    found = [Row("PLUGIN_OUTDATED", f"{r.subject}: {r.detail}") for r in rows if r.state == "SHIPMILL_OUTDATED"]
    for r in rows:
        behind = SESSION_BEHIND.search(r.detail) if r.state == "SHIPMILL_VERSION" else None
        if behind is not None:
            found.append(Row("PLUGIN_OUTDATED", f"gate: {behind.group(1)}"))
    found += [Row(r.state, f"{r.subject}: {r.detail}") for r in rows if r.state == SHADOWING]
    return found


def gate_rows(repo: str, main: Path, home: Path, job: dict[str, Any] | None, ws: ModuleType) -> list[Row]:
    """GATE_IN_TMP when the repo's gate job, job (None without one), runs in a folder under
    the main checkout's tmp/, which a cleanup of tmp/ deletes (#1155); the detail names
    where shipmill-setup puts the checkout now (#1156)"""
    if job is None:
        return []
    folder = job.get("WorkingDirectory")
    if not isinstance(folder, str) or not folder:
        fail(f"the launchd job for {repo} has no WorkingDirectory")
    tmp = (main / "tmp").resolve()
    where = Path(folder).resolve()
    if where != tmp and tmp not in where.parents:
        return []
    detail = (
        f"the gate's checkout {folder} is under the repo's tmp/, which a cleanup of tmp/ deletes, and launchd"
        f" then fails every tick (#1155); move it to {ws.gate_home(repo, home)} with shipmill-setup's"
        " Move the gate step"
    )
    return [Row("GATE_IN_TMP", detail)]


def gate_job(repo: str, ws: ModuleType) -> dict[str, Any] | None:
    """The repo's gate job on this Mac, as github-ship-watch reads it; None without one"""
    try:
        job: dict[str, Any] | None = ws.gate_plist(repo)
    except ShipmillError as refused:
        fail(str(refused).removeprefix("error: "))
    return job


def skill_rows(home: Path, ws: ModuleType) -> list[Row]:
    """watch_state.py's SKILL_SHADOWED rows for the home folder, each as `<name>: <detail>`,
    or SKILLS_OK (#236)"""
    rows = [Row(r.state, f"{r.subject}: {r.detail}") for r in ws.shadow_rows(home)]
    none = "no link or copy in ~/.claude/skills or ~/.agents/skills shadows a shipmill skill"
    return rows or [Row("SKILLS_OK", none)]


def enable_plugin(settings: dict[str, Any]) -> dict[str, Any]:
    """The settings with the shipmill marketplace known and the plugin on. An existing
    marketplace entry (a fork, a local path) is kept"""
    merged = dict(settings)
    merged["extraKnownMarketplaces"] = {"shipmill": MARKETPLACE, **settings.get("extraKnownMarketplaces", {})}
    merged["enabledPlugins"] = {**settings.get("enabledPlugins", {}), PLUGIN: True}
    return merged


# -- labels --------------------------------------------------------------------------------


def wanted_labels(repo_dir: Path, ws: ModuleType | None = None) -> dict[str, tuple[str, str]]:
    """The labels the repo needs; ws is watch_state.py, which reads [agents.roles], loaded
    here when not given"""
    wanted = dict(LABELS)
    config = config_file(repo_dir)
    blocker = policy_value(config.read_text(encoding="utf-8"), "blocker_label") if config else None
    wanted[blocker or "release-blocker"] = BLOCKER
    section = agents_section(repo_dir)
    if section is not None:  # every gate session asks this way, in either mode (D-21)
        wanted[NEEDS_DECISION] = NEEDS_DECISION_STYLE
        wanted.update(role_labels(repo_dir, ws or watch_module()))  # a role's item (spec 036)
        wanted[HUMAN] = HUMAN_STYLE  # a person's item in a chain (spec 017)
        wanted[UPGRADE_LATER] = UPGRADE_LATER_STYLE  # a config upgrade's "not now" (spec 014)
        wanted[UPSTREAM] = UPSTREAM_STYLE  # a report for another repo (spec 038)
        wanted[DECIDED] = DECIDED_STYLE  # a notify decision, open to a veto (spec 030)
        wanted[DIRECTION] = DIRECTION_STYLE  # the question for a missing direction (spec 034)
        wanted[OPPORTUNITY] = OPPORTUNITY_STYLE  # product intake's opportunity (spec 068)
        wanted[PLANNED] = PLANNED_STYLE  # the maintainer's accept of an opportunity (spec 068)
        wanted[EXPEDITE] = EXPEDITE_STYLE  # an accepted opportunity's classes of service (spec 070)
        wanted[FIXED_DATE] = FIXED_DATE_STYLE
        wanted[RULE_PROPOSAL] = RULE_PROPOSAL_STYLE  # the retro's proposed rule (spec 077)
        if sets_app_id(section):  # the App's owner's item for a permission to grant (spec 060)
            wanted[PERMISSION] = PERMISSION_STYLE
    mentions_land = config is not None and "land" in config.read_text(encoding="utf-8")
    queued = queued_label(repo_dir, ws) if mentions_land else None
    if queued is not None:  # the land window's queue (spec 056), with or without [agents]
        wanted[queued] = QUEUED_STYLE
    mentions_revert = config is not None and "revert" in config.read_text(encoding="utf-8")
    if mentions_revert and revert_level(repo_dir, ws) != "observe":  # the revert pull request's (spec 079)
        wanted[REVERT] = REVERT_STYLE
    return wanted


def revert_level(repo_dir: Path, ws: ModuleType | None = None) -> str:
    """[autonomy] revert (spec 079), observe without the key, read as watch_state.py reads the
    config: with tomllib on Python 3.11+, a plain string key of a plain [autonomy] table on 3.10.
    A value outside the three levels exits 2, as shipmill refuses it"""
    config = repo_dir / CONFIG
    text = config.read_text(encoding="utf-8")
    ws = ws or watch_module()
    if ws.tomllib is None:
        try:
            value: object = ws.autonomy_string_310(text, config, "revert")
        except ws.Refused as refused:
            fail(str(refused).removeprefix("error: "))
    else:
        try:
            raw = ws.tomllib.loads(text)
        except ws.tomllib.TOMLDecodeError as exc:
            fail(f"{config}: {exc}")
        table = raw.get("autonomy", {})
        if not isinstance(table, dict):
            fail(f"{config}: autonomy is not a table")
        value = table.get("revert")
    if value is None:
        return "observe"
    if not isinstance(value, str) or value not in REVERT_LEVELS:
        fail(f"{config}: [autonomy] revert must be one of {list(REVERT_LEVELS)}, got {value!r}")
    return value


def sets_app_id(section: str) -> bool:
    """Whether the [agents] section sets app_id, read as agents_row reads it"""
    return re.search(r"^[ \t]*app_id\s*=", section, re.MULTILINE) is not None  # TOML allows an indented key


def queued_label(repo_dir: Path, ws: ModuleType | None = None) -> str | None:
    """[land.window] queued_label, its default without the key, or None without the section,
    read as watch_state.py reads the config: with tomllib on Python 3.11+, a plain
    [land.window] table on 3.10. shipmill validates the rest of the section"""
    config = repo_dir / CONFIG
    text = config.read_text(encoding="utf-8")
    ws = ws or watch_module()
    if ws.tomllib is None:
        return queued_label_310(text, config, ws)
    try:
        raw = ws.tomllib.loads(text)
    except ws.tomllib.TOMLDecodeError as exc:
        fail(f"{config}: {exc}")
    land = raw.get("land")
    if land is None:
        return None
    window = land.get("window") if isinstance(land, dict) else None
    if not isinstance(land, dict) or (window is not None and not isinstance(window, dict)):
        fail(f"{config}: [land.window] must be a table")
    if window is None:
        return None
    label = window.get("queued_label", QUEUED_DEFAULT)
    if not isinstance(label, str) or not label.strip():
        fail(f"{config}: [land.window] queued_label must be a non-empty string, got {label!r}")
    return label


def queued_label_310(text: str, config: Path, ws: ModuleType) -> str | None:
    """queued_label on Python 3.10, without tomllib: a plain [land.window] table whose
    queued_label, when set, is a one-line string; any other form is refused rather than misread"""
    tables = ws.toml_tables(text)
    unreadable = f"{config}: can't read [land.window] on Python 3.10: use 3.11+ or a plain [land.window] table"
    if re.search(r"^\s*[\"']?land[\"']?\s*[.=]", tables.get("", ""), re.MULTILINE):
        fail(unreadable)
    if re.search(r"^\s*[\"']?window[\"']?\s*[.=]", tables.get("land", ""), re.MULTILINE):
        fail(unreadable)
    if "land.window" not in tables:
        return None
    body = tables["land.window"]
    label = ws.toml_string(body, "queued_label")
    if label is None and re.search(r"^\s*[\"']?queued_label[\"']?\s*=", body, re.MULTILINE):
        fail(unreadable)
    if label is not None and not label.strip():
        fail(f"{config}: [land.window] queued_label must be a non-empty string, got {label!r}")
    return QUEUED_DEFAULT if label is None else label


def role_labels(repo_dir: Path, ws: ModuleType) -> dict[str, tuple[str, str]]:
    """role:maintainer, then role:<name> for each other role [agents.roles] defines, in its
    order (spec 036)"""
    names = dict.fromkeys([MAINTAINER, *role_names(repo_dir, ws)])
    return {f"{ROLE}{name}": ("0e8a16", f"A step for the {name} role: its people do it") for name in names}


def role_names(repo_dir: Path, ws: ModuleType) -> list[str]:
    """The names [agents.roles] defines, in order, read as watch_state.py reads the config:
    with tomllib on Python 3.11+, with plain tables on 3.10. Only the names: shipmill
    validates the fillers. A roles that isn't a table, or a name outside shipmill's pattern,
    exits 2"""
    config = repo_dir / CONFIG
    text = config.read_text(encoding="utf-8")
    if ws.tomllib is None:
        names = role_names_310(text, config, ws)
    else:
        try:
            raw = ws.tomllib.loads(text)
        except ws.tomllib.TOMLDecodeError as exc:
            fail(f"{config}: {exc}")
        agents = raw.get("agents")
        roles = agents.get("roles") if isinstance(agents, dict) else None
        if roles is not None and not isinstance(roles, dict):
            fail(f"{config}: [agents.roles] must be a table of role names, got {type(roles).__name__}")
        names = list(roles or {})
    for name in names:
        if ROLE_NAME.fullmatch(name) is None:
            fail(
                f"{config}: [agents.roles] {name!r} isn't a role name: lowercase letters, digits, and '-',"
                " starting with a letter or digit, at most 45 characters"
            )
    return names


def role_names_310(text: str, config: Path, ws: ModuleType) -> list[str]:
    """role_names on Python 3.10, without tomllib: a plain [agents.roles] table whose keys
    start their lines; roles set any other way (a roles key under [agents], dotted or inline,
    an [agents.roles.<name>] table, or an array of tables) is refused rather than misread"""
    tables = ws.toml_tables(text)
    dotted = re.search(r"^\s*[\"']?roles[\"']?\s*[.=]", tables.get("agents", ""), re.MULTILINE)
    # toml_tables skips an array of tables, [[agents.roles]], which tomllib reads as a list: refused
    arrays = [m.group(1) for m in re.finditer(r"^\s*\[\[\s*([^\[\]]+?)\s*\]\]", text, re.MULTILINE)]
    in_roles = [[p.strip().strip("\"'") for p in name.split(".")][:2] == ["agents", "roles"] for name in arrays]
    if dotted or any(in_roles) or any(name.startswith("agents.roles.") for name in tables):
        fail(f"{config}: can't read [agents.roles] on Python 3.10: use 3.11+ or a plain [agents.roles] table")
    names = []
    for line in tables.get("agents.roles", "").splitlines():
        key = re.match(r"^\s*([\"']?)([^\"'=\s#]+)\1\s*=", line)
        if key is not None:
            names.append(key.group(2))
    return names


def labels_row(missing: list[str], wanted: dict[str, tuple[str, str]]) -> Row:
    if missing:
        return Row("LABELS_MISSING", ", ".join(missing))
    extra = "".join(
        f" {label},"
        for label in (
            NEEDS_DECISION,
            HUMAN,
            UPGRADE_LATER,
            UPSTREAM,
            DECIDED,
            DIRECTION,
            OPPORTUNITY,
            PLANNED,
            EXPEDITE,
            FIXED_DATE,
            PERMISSION,
            REVERT,
        )
        if label in wanted
    )
    extra += "".join(f" {label}," for label, value in wanted.items() if value == QUEUED_STYLE)
    return Row("LABELS_OK", f"postponed, blocked, shipmill-hold, text-wait,{extra} and the blocker label exist")


def create_labels(
    repo: str,
    wanted: dict[str, tuple[str, str]],
    missing: list[str],
    write: list[str],
    gh: Callable[[list[str]], str] = run,
) -> None:
    """--fix: create each missing label with its color and description, through write (the
    writing gh, `shipmill gh` with an [agents] section); a failure stops, never retried"""
    for name in missing:
        color, description = wanted[name]
        gh([*write, "label", "create", name, "-R", repo, "--color", color, "--description", description])


def gh_writer(repo_dir: Path, ws: ModuleType) -> list[str]:
    """watch_state.py's writing gh for the checkout (spec 012, #290); a config it refuses fails"""
    try:
        found: list[str] = ws.gh_writer(repo_dir)
    except ws.Refused as refused:
        fail(str(refused).removeprefix("error: "))
    return found


def existing_labels(repo: str, gh: Callable[[list[str]], str] = run) -> model.Labels:
    """The repo's labels as GitHub spells them, compared case-blind as GitHub compares them (spec 151)"""
    out = gh(["gh", "label", "list", "-R", repo, "--limit", "500", "--json", "name"])
    return model.Labels.of(str(label["name"]) for label in json.loads(out))


def missing_labels(wanted: Mapping[str, tuple[str, str]], have: model.Labels) -> list[str]:
    """The wanted labels the repo lacks, in wanted's order: one the repo holds in another case
    (`Needs-Decision` for `needs-decision`) is there, since GitHub creates no second (S-151-13)"""
    return [name for name in wanted if name not in have]


# -- branches ------------------------------------------------------------------------------


def read_flag(out: str, what: str) -> bool:
    """gh's -q output for a boolean: anything but true or false fails, never reads as off"""
    value = out.strip()
    if value not in ("true", "false"):
        fail(f"{what}: expected true or false, got {value!r}")
    return value == "true"


def branch_delete_row(repo: str, fix: bool, gh: Callable[[list[str]], str] = run) -> Row:
    """Whether GitHub deletes a PR's branch on merge; with fix, turns it on when it's off"""
    query = ["-q", ".delete_branch_on_merge"]
    on = read_flag(gh(["gh", "api", f"repos/{repo}", *query]), f"{repo}'s delete_branch_on_merge")
    if not on and fix:
        patch = ["gh", "api", "-X", "PATCH", f"repos/{repo}", "-F", "delete_branch_on_merge=true", *query]
        on = read_flag(gh(patch), f"{repo}'s delete_branch_on_merge after --fix")
        if not on:
            fail(f"{repo}: turning delete_branch_on_merge on didn't take")
    if on:
        return Row("BRANCH_DELETE_ON", "GitHub deletes a pull request's branch when it merges")
    return Row("BRANCH_DELETE_OFF", "merged branches stay on GitHub and stacked PRs aren't retargeted")


# -- runner --------------------------------------------------------------------------------
# A workflow is read without a YAML library: the block mappings a workflow is written in, by
# indentation, which is all runs-on and the jobs around it need


def indent(line: str) -> int:
    return len(line) - len(line.lstrip(" "))


def content(line: str) -> bool:
    """Neither blank nor a comment"""
    return bool(line.strip()) and not line.lstrip().startswith("#")


def children(lines: list[str]) -> dict[str, tuple[str, list[str]]]:
    """The keys of a block mapping at its own indent, each with the value on its line and the
    lines under it; a sequence item at the key's own indent belongs to the key, as YAML reads it"""
    rows = [line for line in lines if content(line)]
    if not rows:
        return {}
    depth = indent(rows[0])
    found: dict[str, tuple[str, list[str]]] = {}
    key: str | None = None
    for line in lines:
        if not content(line):
            continue
        if indent(line) > depth or (indent(line) == depth and line.lstrip().startswith("- ")):
            if key is not None:
                found[key][1].append(line)
            continue
        if indent(line) < depth:
            break
        pair = re.match(r"^\s*(\"[^\"]*\"|'[^']*'|[^\s#'\"-][^:#]*?)\s*:(?:\s+(.*))?$", line)
        key = None if pair is None else pair.group(1).strip("\"'")
        if key is not None and pair is not None:  # a key comes from a pair alone
            found[key] = ((pair.group(2) or "").strip(), [])
    return found


def scalar(text: str) -> str:
    """A one-line YAML scalar: a quoted one unquoted, a plain one without its comment"""
    single = re.match(r"^'((?:[^']|'')*)'\s*(?:#.*)?$", text)
    if single:
        return single.group(1).replace("''", "'")
    double = re.match(r'^("(?:[^"\\]|\\.)*")\s*(?:#.*)?$', text)
    if double:
        value: str = json.loads(double.group(1))
        return value
    return re.split(r"\s+#", text, maxsplit=1)[0].strip()


def jobs(text: str) -> dict[str, dict[str, tuple[str, list[str]]]]:
    """Each job of a workflow, as its keys"""
    top = children(text.splitlines())
    if "jobs" not in top:
        return {}
    return {name: children(body) for name, (_, body) in children(top["jobs"][1]).items()}


def job_labels(value: str, under: list[str]) -> frozenset[str] | None:
    """A job's runs-on labels: a label, an inline list, or a block list; None for an
    expression, which only the run resolves, or a runner group's mapping (spec 015 leaves
    groups out), so neither is compared"""
    items: list[str]
    flow = re.match(r"^\[(.*)\]\s*(?:#.*)?$", value)
    if flow:
        items = [scalar(item.strip()) for item in flow.group(1).split(",") if item.strip()]
    elif value and not value.startswith("#"):
        items = [scalar(value)]
    else:
        listed = [re.match(r"^\s*-\s+(.*)$", line) for line in under]
        if not listed or any(item is None for item in listed):
            return None
        items = [scalar(item.group(1).strip()) for item in listed if item is not None]
    if not items or any(not item or "${{" in item for item in items):
        return None
    return frozenset(item.casefold() for item in items)


def shipmill_runners(text: str, where: Path) -> list[frozenset[str]]:
    """The runs-on each job calling shipmill's prepare.yml or land.yml passes, other than the
    default: a label, or a JSON list of labels in a quoted string, as the input takes it. An
    expression is left out, since only the run resolves it"""
    found: list[frozenset[str]] = []
    for name, keys in jobs(text).items():
        if not SHIPMILL_JOB.search(scalar(keys.get("uses", ("", []))[0])) or "with" not in keys:
            continue
        given = children(keys["with"][1]).get("runs-on")
        if given is None:
            continue
        raw, under = given
        if raw.startswith("[") or not raw or under:
            fail(f"{where}: job {name} passes runs-on as a YAML list; the input takes a label or a quoted JSON list")
        value = scalar(raw)
        if "${{" in value:
            continue
        labels: object = [value]
        if value.startswith("["):
            try:
                labels = json.loads(value)
            except json.JSONDecodeError as exc:
                fail(f"{where}: job {name}'s runs-on {value!r} starts with '[' but isn't JSON: {exc.msg}")
        if not (isinstance(labels, list) and labels and all(isinstance(v, str) and v for v in labels)):
            fail(f"{where}: job {name}'s runs-on {value!r} is not a label or a non-empty JSON list of labels")
        runner = frozenset(label.casefold() for label in labels)
        if runner != {DEFAULT_RUNNER} and runner not in found:
            found.append(runner)
    return found


def lane_runner_config(raw: dict[str, Any], where: Path) -> tuple[int, list[str]]:
    """The longest quiet_minutes across the lanes and the workflows the environments' workflow
    and the lanes' dispatch name, from the parsed config"""
    lanes, environments = raw.get("lanes", {}), raw.get("environments", {})
    if not isinstance(lanes, dict) or not isinstance(environments, dict):
        fail(f"{where}: lanes and environments must be tables")
    quiet, workflows = 0, []
    for name, table in lanes.items():
        if not isinstance(table, dict):
            fail(f"{where}: lanes.{name} is not a table")
        minutes, dispatch = table.get("quiet_minutes", 0), table.get("dispatch", [])
        if isinstance(minutes, bool) or not isinstance(minutes, int):
            fail(f"{where}: lanes.{name} quiet_minutes must be an integer, got {minutes!r}")
        if not (isinstance(dispatch, list) and all(isinstance(w, str) for w in dispatch)):
            fail(f"{where}: lanes.{name} dispatch must be a list of workflow files, got {dispatch!r}")
        quiet = max(quiet, minutes)
        workflows += dispatch
    for name, table in environments.items():
        workflow = table.get("workflow") if isinstance(table, dict) else None
        if not isinstance(workflow, str):
            fail(f"{where}: environments.{name} needs a workflow file")
        workflows.append(workflow)
    return quiet, list(dict.fromkeys(workflows))


def lane_runner_config_310(text: str, where: Path, ws: ModuleType) -> tuple[int, list[str]]:
    """lane_runner_config on Python 3.10, without tomllib: plain [lanes.<name>] and
    [environments.<name>] tables of one-line keys and a dispatch list; any other form is
    refused rather than misread"""
    unreadable = (
        f"{where}: can't read [lanes] or [environments] on Python 3.10: use 3.11+ or plain"
        " [lanes.<name>] and [environments.<name>] tables"
    )
    tables = ws.toml_tables(text)
    nested = re.search(r"^\s*[\"']?(?:lanes|environments)[\"']?\s*[.=]", tables.get("", ""), re.MULTILINE)
    if nested or not ws.blank(tables.get("lanes", "")) or not ws.blank(tables.get("environments", "")):
        fail(unreadable)
    quiet, workflows, deploys = 0, [], []  # the lanes' dispatch first, as tomllib's reading lists them
    for name, body in tables.items():
        parts = name.split(".")
        if parts[0] not in ("lanes", "environments") or len(parts) == 1:
            continue
        if len(parts) != 2:
            fail(unreadable)
        if parts[0] == "environments":
            workflow = ws.toml_string(body, "workflow")
            if workflow is None:
                fail(f"{where}: environments.{parts[1]} needs a workflow file (or can't be read on Python 3.10)")
            deploys.append(workflow)
            continue
        minutes = re.search(r"^\s*[\"']?quiet_minutes[\"']?\s*=\s*(\d+)\s*(?:#.*)?$", body, re.MULTILINE)
        if minutes is None and re.search(r"^\s*[\"']?quiet_minutes[\"']?\s*=", body, re.MULTILINE):
            fail(unreadable)
        quiet = max(quiet, int(minutes.group(1)) if minutes else 0)
        dispatch = re.search(r"^\s*[\"']?dispatch[\"']?\s*=\s*\[(.*?)\]", body, re.MULTILINE | re.DOTALL)
        if dispatch is None:
            if re.search(r"^\s*[\"']?dispatch[\"']?\s*=", body, re.MULTILINE):
                fail(unreadable)
            continue
        strings = r"\"([^\"]*)\"|'([^']*)'"
        rest = re.sub(r"#[^\n]*", "", re.sub(strings, "", dispatch.group(1)))
        if rest.replace(",", "").strip():
            fail(unreadable)
        workflows += [double or single for double, single in re.findall(strings, dispatch.group(1))]
    return quiet, list(dict.fromkeys(workflows + deploys))


def runner_rows(repo_dir: Path, ws: ModuleType) -> list[Row]:
    """RUNNER_SHARED for each deploy workflow with a job on shipmill's runner, while a lane's
    settle wait holds that runner after a push (spec 015); the config is read only then"""
    caller, config = repo_dir / CALLER, config_file(repo_dir)
    if not caller.is_file() or config is None:
        return []
    runners = shipmill_runners(caller.read_text(encoding="utf-8"), caller)
    if not runners:
        return []
    text = config.read_text(encoding="utf-8")
    if ws.tomllib is None:
        quiet, workflows = lane_runner_config_310(text, config, ws)
    else:
        try:
            raw = ws.tomllib.loads(text)
        except ws.tomllib.TOMLDecodeError as exc:
            fail(f"{config}: {exc}")
        quiet, workflows = lane_runner_config(raw, config)
    if quiet <= 0:
        return []
    rows = []
    for workflow in workflows:
        path = repo_dir / ".github" / "workflows" / workflow
        if not path.is_file():  # doctor reports a missing deploy workflow
            continue
        for job, keys in jobs(path.read_text(encoding="utf-8")).items():
            labels = job_labels(*keys["runs-on"]) if "runs-on" in keys else None
            shared = next((r for r in runners if labels is not None and (labels <= r or r <= labels)), None)
            if shared is None:
                continue
            rows.append(
                Row(
                    "RUNNER_SHARED",
                    f"{workflow}'s job {job} runs on {', '.join(sorted(labels or ()))}, as shipmill's release jobs"
                    f" do ({', '.join(sorted(shared))}): a runner takes one job at a time, so the settle wait holds"
                    f" it for up to {quiet} minutes after each push and a deploy queues behind it; give shipmill a"
                    " runner of its own (another label or instance), or drop quiet_minutes for a schedule",
                )
            )
            break
    return rows


# -- contributor rules ---------------------------------------------------------------------


def changelog_rule_rows(repo_dir: Path, ws: ModuleType) -> list[Row]:
    """CHANGELOG_RULES for each line of the repo's contributor rules that mentions Unreleased,
    once the config's [changelog] sets fragments; read only, as the files are the maintainer's
    (D-42)"""
    config = config_file(repo_dir)
    if config is None:
        return []
    folder = ws.toml_string(ws.toml_tables(config.read_text(encoding="utf-8")).get("changelog", ""), "fragments")
    if not folder:
        return []
    rows = []
    for name in RULES_FILES:
        path = repo_dir / name
        if not path.is_file():
            continue
        try:
            lines = path.read_text(encoding="utf-8").splitlines()
        except UnicodeDecodeError as exc:
            fail(f"{path}: not UTF-8: {exc}")
        for number, line in enumerate(lines, start=1):
            if UNRELEASED.search(line):
                rows.append(
                    Row(
                        "CHANGELOG_RULES",
                        f"{name}:{number} mentions Unreleased: with fragments on, each pull request adds"
                        f" {folder}/<issue>-<slug>.md and leaves CHANGELOG.md alone; the change is yours (D-42)",
                    )
                )
    return rows


# -- main ----------------------------------------------------------------------------------


def check_checkout(repo: str, repo_dir: Path) -> None:
    owner, _, name = repo.partition("/")
    if not owner or not name or "/" in name:
        fail(f"repo must be owner/name, got {repo!r}")
    origin = run(["git", "remote", "get-url", "origin"], cwd=repo_dir).strip()
    if not re.search(rf"[:/]{re.escape(repo)}(\.git)?/?$", origin, re.IGNORECASE):
        fail(f"{repo_dir}'s origin is {origin}, not {repo}")


def main(argv: Sequence[str] | None = None) -> int:
    """argv: the words after the command, sys.argv's by default, as the script read them"""
    # prog: the script's name, as its usage read when the script held this code
    parser = argparse.ArgumentParser(prog="setup_state.py", description=(__doc__ or "").splitlines()[0])
    parser.add_argument("repo", help="owner/name")
    parser.add_argument("--repo-dir", type=Path, default=Path.cwd(), help="the repo's checkout (default: here)")
    parser.add_argument(
        "--fix",
        action="store_true",
        help=(
            'with [agents] plugin = "repo", enable the plugin in .claude/settings.json, else remove it from there;'
            " create the missing labels, and turn on deleting branches on merge"
        ),
    )
    parser.add_argument("--json", action="store_true", help="JSON lines instead of a table")
    args = parser.parse_args(argv)
    repo_dir: Path = args.repo_dir.resolve()
    check_checkout(args.repo, repo_dir)
    ws = watch_module()
    check_requires(repo_dir, ws)  # first, as shipmill checks it before the config's other keys
    # before any change, so a config that can't be read stops --fix with nothing made
    write = gh_writer(repo_dir, ws) if args.fix else ["gh"]

    mode = plugin_mode(repo_dir, ws)  # before any change, as the config's other keys
    chosen = identity_of(repo_dir, ws)  # before any change too: a bad identity stops --fix (S-082-1)
    settings_path = repo_dir / SETTINGS
    settings = load_settings(settings_path)
    if args.fix:
        settings = fix_plugin(settings_path, settings, mode)

    wanted = wanted_labels(repo_dir, ws)
    have = existing_labels(args.repo)
    missing = missing_labels(wanted, have)
    if args.fix:
        create_labels(args.repo, wanted, missing, write)
        missing = []

    def outdated() -> list[Row]:
        return outdated_installs(args.repo, repo_dir, ws)

    plugin = (
        plugin_rows(settings, outdated)
        if mode == REPO
        else host_plugin_rows(settings, lambda: listed_plugins(ws), main_folder(repo_dir, ws), outdated)
    )
    rows = [
        release_row(repo_dir),
        agents_row(repo_dir, chosen.identity),
        *prompt_rows(repo_dir, ws),
        *autonomy_rows(repo_dir, ws),
        identity_row(args.repo, chosen, Path.home(), ws),  # reads only: --fix leaves it
        *product_rows(args.repo, repo_dir, ws),  # reads only: --fix leaves it (S-043-6)
        *plugin,
        *skill_rows(Path.home(), ws),
        labels_row(missing, wanted),
        branch_delete_row(args.repo, args.fix),
        *runner_rows(repo_dir, ws),
        *changelog_rule_rows(repo_dir, ws),
        *gate_rows(args.repo, main_folder(repo_dir, ws), Path.home(), gate_job(args.repo, ws), ws),
    ]
    for row in rows:
        print(json.dumps({"state": row.state, "detail": row.detail}) if args.json else row.text())
    return exit_code(rows)


def exit_code(rows: list[Row]) -> int:
    """0 when every row but a warning is done, 1 otherwise"""
    return 0 if all(row.state in DONE for row in rows if row.state not in WARNINGS and not row.warning) else 1
