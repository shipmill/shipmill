"""shipmill: release lanes driven by a hand-written CHANGELOG.

  settle-minutes  how long to wait after a push for more merges
  plan            decide whether a lane releases now, the release plan; JSON on stdout (a goal's plan is
                  `goal-plan`, its rows `product plans`)
  propose         open or update the issue for each release a plan proposed
  prepare         stamp a planned release into the checkout, optionally commit and push it
  land            push, tag, sync main, and publish a release commit that passed CI
  close-proposal  close the lane's proposal issue once land released it
  close-milestone close the milestone titled a stable release once land released it, first moving
                  its open issues to the lowest stable milestone above it, on a lane with
                  close_milestone (spec 068); exits 1 naming the command of a write left undone
  cleanup         delete a release commit's work branch
  sync            bring a stable release made off main into main's CHANGELOG (recovery)
  notes           print a release's notes
  operate         check environment health, promote after the bake, roll back; approve a proposal
  doctor          check that the repository is ready for the bot
  review          REVIEW.md, the review rubric (spec 024): check exits 1 naming the file, line, and rule
                  a structured section breaks; show prints the rubric for the files given with --path,
                  the root's and their directories' merged, as Markdown or --json; add-rule, protect,
                  set-cap, and retire edit one line (--dir DIR: DIR/REVIEW.md) and print it
  milestones      read-only: with a lane that sets milestone = true, print MILESTONE_WAITING for a goal's
                  milestone waiting on its specs or holds, MILESTONE_OVERTAKEN for an open milestone a
                  stable tag took, with the version to rename it to and the `gh api` rename,
                  MILESTONE_RELEASED for one its release shipped, with the close, and MILESTONE_MISSING
                  when none is above the newest stable tag, with the create; each fix run through
                  shipmill gh; --json for one JSON object (specs 022 and 068)
  deprecations    read-only: which connected repos still rely on each deprecated key or reading
                  (spec 047, D-63), each with its migrating upgrade's state there, read from each
                  repo's config on its default branch and its shipmill-upgrade issues; the repos of
                  this host's gate jobs, or --repo owner/name (repeatable) and --fleet FILE, with
                  --host adding the gate jobs' back; <id> for one deprecation; --json for one object
  upgrade         list the config upgrades this repo hasn't decided or declined (spec 014); --apply <id>
                  makes one's edit in the checkout and commits nothing; --propose opens or updates
                  one shipmill-upgrade issue per pending upgrade, as land.yml runs it after a release
  init            write a starting policy, the calling workflow, and changelog.d/README.md for changelog
                  fragments (--no-fragments: no fragments; --operate: only the operate workflow,
                  adding rollback and each deploy.<env> to the existing policy's [autonomy];
                  --downstream: only the downstream tests workflow, for a policy with [downstream];
                  --caller: only the calling workflow, from the existing policy; --runs-on: the
                  release jobs' runner, or with --operate the operate job's, a label or a JSON
                  list of labels); the calling workflow's
                  schedule is the one the policy's triggers need
  gate            start a Claude Code session for the repo only when its state needs one; each tick,
                  held or not, prunes the worktrees that landed, as `worktrees --prune` does
  worktrees       list the repository's worktrees, each REMOVABLE once its work landed, or KEPT and why;
                  --prune removes the REMOVABLE ones and their local branches, keeping a branch
                  whose commits aren't proven landed
  app-token       print a GitHub App installation token limited to one repo, cached while it has
                  10 minutes left (in the checkout, else under $XDG_CACHE_HOME/shipmill);
                  --git-credential answers as git's credential helper; --permission NAME=ACCESS,
                  repeatable, asks for those permissions alone, cached apart (D-90); --product, in
                  the product's home repo, prints the coordinator's token over the listed repos
                  of the repo's owner (spec 038)
  gh              run gh with the arguments that follow, as the repo's GitHub App when
                  [agents] app_id is set (the token limited to gh's -R/--repo, else origin's
                  repo); exits with gh's code. Without app_id a read runs as the host's gh
                  login and a write exits 2 unless [agents] identity = "host" or a leading
                  --as-host allows it (spec 037). Every gh call that writes in an agent
                  session goes through it. A leading --product OWNER/NAME runs it with the
                  coordinator's token, refusing commands that write code or pull requests (D-47);
                  in a component, with a read-only token over its product's other repos (D-84).
                  `issue|pr comment <n> --status` writes the item's one status comment, creating
                  it once and editing it after (spec 090)
  state           run a skill's state reader with its arguments, untouched: `state triage|upstream|watch|
                  intake|setup ...` prints what triage_state.py and the others print and exits with its
                  code; --help is the script's usage (spec 148)
  script          run any other skill script the same way, by its stem with - for _: `script pr-gate ...`,
                  `script specs check` (spec 148)
  app-create      create the gate's GitHub App in one click: owner and visibility planned from the
                  repos holding .github/shipmill.toml, the key saved with mode 0600
  app-install     guide installing the App on more repos: the App's Install App page and what to pick
  app-login       let the App write as you (spec 051): GitHub's device flow for [agents] app_id's App,
                  your user access token and refresh token stored in
                  ~/.config/shipmill/user-<app_id>-<login>.json with mode 0600; prints the login
  app-logout      delete a login's stored user token and revoke it (with SHIPMILL_APP_CLIENT_SECRET
                  set), else say where to revoke the App in GitHub's settings; exit 1 unrevoked
  product         read the product's direction, docs/product.md (spec 024): check its grammar; add,
                  edit, and retire an item, printing its line, an added one with an id its history
                  never held; write, replace, or clear a goal's measure line (measure, spec 027);
                  plans prints the goals' plan rows (spec 112)
  goal-plan       relay the maintainer's answer to a goal's plan issue (spec 107); not a release's plan
                  (`plan`) nor the plan rows (`product plans`)
  spec            open a spec's pull request (spec 053): `spec open docs/specs/NNN-<slug>.md --issue N`
                  checks first (the path, specs.py check, status approved, #N an open issue, no
                  spec/NNN-<slug> on origin but an earlier run's) and writes nothing on a failure;
                  then pushes spec/NNN-<slug> from origin's default branch with one commit of the
                  spec and each --with PATH, opens the pull request whose body starts "Spec for #N"
                  (then --body-file's text), comments the feature verdict holding #N on it, and
                  prints its URL; run again, it finishes what a failed run left; it never files the
                  feature issue
  downstream      the downstream repositories' tests on a pull request (spec 032): start writes a
                  check per [downstream] repository on the head and dispatches each one's workflow
                  as the App; a fork's pull request waits for a person's workflow_dispatch,
                  pinned with --sha to the head they read; collect finds each run by its
                  shipmill-id and concludes its check

Exit codes: 0 done (a plan may skip); 1 doctor found a failure, status found a row that needs
action, factory found a problem or a check that failed to run, app-create or app-install left
a repo without the App, app-logout deleted a token it couldn't revoke, deprecations found a
repo relying on a deprecation, product check found a
broken rule, review check found a malformed REVIEW.md, or downstream start's --sha is no longer
the pull request's head; 2 bad input or a refused state, such as an edit of a file its check
refuses, or a repo deprecations can't read.
"""

import argparse
import dataclasses
import datetime as dt
import functools
import importlib
import importlib.metadata
import json
import os
import re
import shutil
import sqlite3
import sys
import time
import webbrowser
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from functools import partial
from pathlib import Path
from typing import TextIO

from shipmill import (
    agent_as_person,
    cli_command,
    deprecations,
    deprecations_report,
    fragments,
    item_cache,
    merge_checks,
    model,
    operations,
    plugin_clean,
    product,
    refused,
    requires,
    review,
    roles,
    script_commands,
    status,
)
from shipmill import verify as verifying
from shipmill.agents import (
    AgentsConfig,
    ProductConfig,
    WriteAs,
    app_id_of,
    gh_identity_of,
    identity_choices,
)
from shipmill.app import (
    APP_KEY,
    BOT_IDS,
    CACHE,
    HELPERS,
    Api,
    BotIds,
    Identity,
    Narrowing,
    Openssl,
    Signer,
    UrllibApi,
    app_check,
    app_login,
    app_token,
    availability,
    cache_outside,
    check_key,
    credential,
    default_key,
    prepare_session,
    product_cache,
    product_token,
    session_key,
)
from shipmill.app_create import (
    FLOW_SECONDS,
    accounts,
    check_key_dir,
    config_lines,
    convert,
    create,
    free_name,
    gated_repos,
    given_repos,
    host_token,
    owner_menu,
    pick_owner,
    plan,
)
from shipmill.app_install import WAIT_SECONDS, guide
from shipmill.app_install import check as app_install_check
from shipmill.app_login import UrllibWeb, UserLogin, Web, remove_login, store_login
from shipmill.autonomy import Autonomy, AutonomyPolicy, Stage, StageKind
from shipmill.commands import entry
from shipmill.commands.frame import status_comment
from shipmill.config import CONFIG_PATH, Table, config_path
from shipmill.config import read as read_config
from shipmill.doctor import (
    CALLER,
    DOWNSTREAM_CALLER,
    OPERATE_CALLER,
    LeakProbe,
    doctor,
    gitleaks_version,
    identity_on_host,
    job_every,
    product_on_host,
    read_plugin_rows,
    repo_visibility,
    session_app_on_host,
    trust_on_host,
)
from shipmill.domain.gate.claim_hub import ClaimsHub
from shipmill.domain.gate.credential import KEY_FLAG, TOKEN_FLAG, ClaudeAuth, Credential, Token, TokenSource
from shipmill.domain.grammar import RepoName
from shipmill.downstream import (
    AppDispatcher,
    AppRuns,
    GhLibrary,
    GhReader,
    HeadMoved,
    Library,
    Reader,
    app_on_host,
    collect,
    dispatched_sha,
    key_problem,
    start,
)
from shipmill.errors import ReleaseError
from shipmill.forge.claim_refs import ClaimRefs
from shipmill.forge.gh_product import coordinator
from shipmill.forge.host_rate import rate_probe
from shipmill.forge.repo_gh import RepoGh
from shipmill.forge.writer import (
    AppReach,
    Folder,
    as_app,
    as_host,
    owners_choice,
)
from shipmill.forge.writer import Writer as ForgeWriter
from shipmill.gate import (
    NEEDS_SANDBOX,
    STATE_FILES,
    ClaudeCli,
    Decision,
    Every,
    StateRunner,
    StatusWriter,
    Upgrader,
    check_checkout,
    failing,
    gate,
    gate_precheck,
    head_config,
    host_login,
    job_credential,
    pr_gate_verdicts,
    pruner,
    refresh,
    run_command,
    run_state,
    state_dir,
    stop_group,
    tick_hold,
    tick_lines,
    tick_record,
    tick_state,
    unsandboxed,
)
from shipmill.github import (
    UPGRADE_LABEL,
    GhCli,
    GitHub,
    WriteThrough,
)
from shipmill.github_auth import github_auth
from shipmill.github_budget import (
    HOST,
    Bucket,
    Ledger,
    Priority,
    ledger_dir,
    write_shim,
)
from shipmill.github_budget import SHIMS as BUDGET_SHIMS
from shipmill.hooks import HookTest, run_hook, self_test
from shipmill.host.claude import HOST as TOKEN_FS
from shipmill.host.claude import (
    TokenFs,
    absolute,
    inspect,
    key_source,
    preflight_auth,
    read_key,
    read_token,
    token_source,
    usage_probe,
)
from shipmill.host.disk import free_space
from shipmill.host.git import Git
from shipmill.host.origin_head import state_folder
from shipmill.host.sandbox import EXPERIMENTAL as SANDBOX_EXPERIMENTAL
from shipmill.host.sandbox_grant import Deferred
from shipmill.host.session_sandbox import Sandboxer, sandbox_for
from shipmill.init import RunsOn, init, init_caller, init_downstream, init_operate
from shipmill.item_rules import RulesFailed
from shipmill.land import (
    ActionsRun,
    AppPush,
    Prepared,
    Stop,
    Waiting,
    cleanup,
    close_milestone,
    land,
    mint_land,
    prepare,
    work_branch,
)
from shipmill.land_job import LOCAL_LAND
from shipmill.land_job import REFRESH as LOCAL_LAND_REFRESH
from shipmill.landing import ENVIRONMENT as LAND_ENVIRONMENT
from shipmill.landing import GhRules, RulesReader
from shipmill.launchd import (
    CHECK_EVERY_FLAG,
    DEFAULT_CHECK_EVERY,
    DEFAULT_TOOL,
    EVERY_MAX,
    EVERY_MIN,
    INTERVAL_FLAG,
    INTERVAL_MAX,
    SANDBOX_FLAG,
    build,
    gate_cli,
    gate_repos,
    install,
    job_arguments,
    read_job,
    remove,
)
from shipmill.leaks import (
    LeakRefused,
    account_home,
)
from shipmill.lineedit import LineText
from shipmill.operate import (
    Http,
    RollbackNotStarted,
    Unreachable,
    UrllibHttp,
    approve,
    approve_rollback,
    operate,
    summary,
)
from shipmill.permission_notice import Seams, api_reads
from shipmill.planner import Actor, Event, Hotfix, Planner, Proposal
from shipmill.plugin import (
    SWITCHED,
    Exec,
    PluginHost,
    Runner,
    Switch,
    plugin_version,
    session_project,
    switch,
)
from shipmill.policy import Lane, Policy
from shipmill.product import DIRECTION, GitRef, GoalEnd, Horizon, Inherited, ItemId, Measure, Section, Serves
from shipmill.product import check as check_product
from shipmill.product import read as read_product
from shipmill.product_home import HomeReach, inherited
from shipmill.propose import close_released, propose, run_url
from shipmill.roles import LoginReader
from shipmill.ruleset import ruleset as branch_ruleset
from shipmill.stamp import notes, sync
from shipmill.store.credential_pauses import pauses_dir
from shipmill.store.gate_job import gate_cli_of
from shipmill.store.host_pause import HostSeams
from shipmill.store.host_pauses import host_folder
from shipmill.tick_read import Reader as ReadIdentity
from shipmill.tick_read import ReadsAs, TickReads
from shipmill.tick_read import settle as tick_settle
from shipmill.upgrades import UpgradeId, apply, find, offers, pending
from shipmill.upgrades import propose as propose_upgrades
from shipmill.version import Version
from shipmill.walk import VIEWS
from shipmill.worktrees import ClaudeSessions, Sessions, judge, prune, table
from shipmill.worktrees import report as worktrees_report


def _outputs(path: Path | None, values: Mapping[str, str]) -> None:
    """Append key=value lines for $GITHUB_OUTPUT; newlines are flattened so a value (which
    may quote an issue title) can't set another output"""
    if path is None:
        return
    with path.open("a", encoding="utf-8") as out:
        out.writelines(f"{k}={' '.join(v.splitlines())}\n" for k, v in values.items())


def _ints(text: str) -> tuple[int, ...]:
    parts = [p for p in text.replace(",", " ").split() if p]
    try:
        return tuple(int(p.lstrip("#")) for p in parts)
    except ValueError:
        raise ReleaseError(f"pull request numbers are integers, such as 12,15; got {text!r}") from None


def _proposals(text: str) -> tuple[Proposal, ...]:
    try:
        raw = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ReleaseError(f"--proposals is the plan's proposals output, a JSON list: {exc}") from None
    if not isinstance(raw, list) or not raw:
        raise ReleaseError(f"--proposals is a non-empty JSON list; got {text!r}")
    return tuple(Proposal.from_dict(item) for item in raw)


def _now(text: str | None) -> dt.datetime:
    if text is None:
        return dt.datetime.now(dt.UTC)
    now = dt.datetime.fromisoformat(text)
    if now.tzinfo is None:
        raise ReleaseError(f"--now needs a UTC offset, such as 2026-10-05T07:10:00+00:00; got {text!r}")
    return now


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="shipmill", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--repo", type=Path, default=Path.cwd(), help="the repository checkout (default: .)")
    parser.add_argument(  # S-031-25: what watch_state.py asks a shipmill on PATH (#583)
        "--version", action="version", version=f"shipmill {importlib.metadata.version('shipmill')}"
    )
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("settle-minutes", help="print the longest quiet_minutes in the policy, 0 when its mode is off")

    sub.add_parser(
        "ruleset",
        help="print a branch ruleset that protects the default branch and lets the App land, for"
        " `gh api -X POST repos/<repo>/rulesets --input -`",
    )

    p = sub.add_parser(
        "plan",
        help="decide whether a lane releases now, the release plan; not a goal's (`goal-plan`, `product plans`)",
    )
    p.add_argument("--event", choices=[e.value for e in Event], help="default: $GITHUB_EVENT_NAME, else manual")
    p.add_argument("--lane", choices=[ln.value for ln in Lane], help="release this lane by hand")
    p.add_argument("--dry-run", action="store_true", help="plan as dry-run whatever the policy's mode")
    p.add_argument("--hotfix-prs", default="", help="hotfix: merged pull requests, such as 12,15")
    p.add_argument("--hotfix-from", default="", help="hotfix: the stable tag to fix (default: the latest)")
    p.add_argument("--now", help="ISO time with offset (default: now)")
    p.add_argument(
        "--actor",
        default=os.environ.get("GITHUB_TRIGGERING_ACTOR", ""),
        help="who started the run; a breaking stable release started by hand needs a person"
        " (default: $GITHUB_TRIGGERING_ACTOR)",
    )
    p.add_argument("--github-output", type=Path)

    p = sub.add_parser("propose", help="open or update the issue for each release a plan proposed")
    p.add_argument("--proposals", required=True, help="the plan's proposals output, a JSON list")

    p = sub.add_parser("prepare", help="stamp a planned release into the checkout")
    _release_args(p)
    p.add_argument("--base", required=True)
    p.add_argument("--merges", default="", help="hotfix: merge commits, space-separated")
    p.add_argument("--prs", default="", help="hotfix: pull request numbers, for the commit message")
    p.add_argument("--date", type=dt.date.fromisoformat, help="YYYY-MM-DD (default: today, UTC)")
    p.add_argument("--commit", action="store_true", help="commit the stamp as the release commit")
    p.add_argument("--push", action="store_true", help="also push the commit to its work branch")
    p.add_argument("--github-output", type=Path)
    p.add_argument(
        "--workflow-ref",
        default=os.environ.get("GITHUB_WORKFLOW_REF", ""),
        help="the release workflow, whose other active runs may own a work branch (default: $GITHUB_WORKFLOW_REF)",
    )
    p.add_argument(
        "--run-id",
        default=os.environ.get("GITHUB_RUN_ID", ""),
        help="this run, never an owner of a work branch (default: $GITHUB_RUN_ID)",
    )
    p.add_argument(
        "--step-summary",
        type=Path,
        default=os.environ.get("GITHUB_STEP_SUMMARY") or None,
        help="also report a stop or a recovery here (default: $GITHUB_STEP_SUMMARY)",
    )

    p = sub.add_parser("land", help="push, tag, sync, and publish a release commit that passed CI")
    _release_args(p)
    p.add_argument("--sha", required=True)
    p.add_argument("--base", required=True)
    p.add_argument("--date", type=dt.date.fromisoformat, help="YYYY-MM-DD (default: today, UTC)")
    p.add_argument(
        "--app-key",
        type=Path,
        help="the private key of the App in [release] app_id, else [agents] app_id: push the release and"
        " sync commits to their branches as the App, for a protected default branch (spec 054)",
    )

    p = sub.add_parser("close-proposal", help="close the lane's proposal issue once land released it")
    _release_args(p)

    p = sub.add_parser(
        "close-milestone",
        help="close the milestone titled a stable release once land released it, moving its open issues"
        " to the next milestone, on a lane with close_milestone (spec 068)",
    )
    _release_args(p)

    p = sub.add_parser("cleanup", help="delete a release commit's work branch")
    p.add_argument("--version", required=True, type=Version.parse)

    p = sub.add_parser("sync", help="bring a stable release made off main into the checkout of main")
    p.add_argument("--version", required=True, type=Version.parse)
    p.add_argument("--date", type=dt.date.fromisoformat, help="YYYY-MM-DD (default: today, UTC)")

    p = sub.add_parser("notes", help="print a release's notes, from its tag")
    p.add_argument("--version", required=True, type=Version.parse)

    p = sub.add_parser("operate", help="check environment health, promote after the bake")
    p.add_argument("--dry-run", action="store_true", help="report what it would do; write and start nothing")
    approving = p.add_mutually_exclusive_group()
    approving.add_argument(
        "--approve", metavar="ENVIRONMENT", help="deploy the tag proposed for this environment, once"
    )
    approving.add_argument(
        "--approve-rollback", metavar="ENVIRONMENT", help="start the rollback an incident proposes for it, once"
    )
    p.add_argument("--now", help="ISO time with offset (default: now)")
    p.add_argument(
        "--step-summary",
        type=Path,
        default=os.environ.get("GITHUB_STEP_SUMMARY") or None,
        help="also append the report here (default: $GITHUB_STEP_SUMMARY)",
    )

    p = sub.add_parser("doctor", help="check that the repository is ready for the bot")
    p.add_argument(
        "--app-key",
        type=Path,
        help="with [downstream]: the App's private key, to check its installation on each downstream"
        " (default: ~/.config/shipmill/app-<app_id>.pem when it exists)",
    )
    p.add_argument(
        "--sandbox",
        action="store_true",
        help=f"check the sandbox as `{cli_command()} gate --sandbox` runs it, for a gate that isn't this host's"
        " launchd job (a launchd job's --sandbox is read from the job; spec 087)",
    )

    p = sub.add_parser(
        "merge-checks",
        help="print the checks a merge to the default branch waits for and what each proves: tests, a type check,"
        " a lint, or only a build (spec 080)",
    )
    p.add_argument("--repo", type=Path, default=argparse.SUPPRESS, help="the repository checkout (default: .)")
    p.add_argument(
        "--land",
        metavar="LEVEL",
        help="judge the checks as if [autonomy] land were LEVEL: observe, propose, or act (default: the configured"
        " level, never the one a hold lowers it to)",
    )
    p.add_argument("--json", action="store_true", help="print the reading as one JSON object")

    p = sub.add_parser("review", help="check, show, or edit REVIEW.md, the review rubric (spec 024)")
    reviews = p.add_subparsers(dest="review_command", required=True)
    for name, about in (
        ("check", "exit 1 naming the file, line, and rule when a REVIEW.md's structured sections break"),
        ("show", "print the rubric that applies to the changed files: the root's and their directories' merged"),
        ("add-rule", "append `- I-n: <text>` to Important, n one above any id the file's history held"),
        ("protect", "append a Protected areas item, ``- `<glob>`: <why>``; refuses a glob already listed"),
        ("set-cap", "set Nits' `cap: N` line, the most nits a review raises"),
        ("retire", "remove an Important rule by its id (I-n) or a Protected areas item by its glob"),
    ):
        q = reviews.add_parser(name, help=about)
        q.add_argument("--repo", type=Path, default=argparse.SUPPRESS, help="the repository checkout (default: .)")
        if name == "show":
            q.add_argument("--path", action="append", default=[], metavar="FILE", help="a changed file (repeatable)")
            q.add_argument("--json", action="store_true", help="print the rubric as JSON")
        if name in ("check", "show"):
            continue
        q.add_argument(
            "--dir",
            metavar="DIR",
            help="edit DIR/REVIEW.md instead of the root's, creating it with only the touched section",
        )
        if name == "add-rule":
            q.add_argument("text", help="the rule, one line")
        elif name == "protect":
            q.add_argument("glob", help="the path pattern, such as src/shipmill/land.py or skills/**")
            q.add_argument("--why", required=True, help="why a change to it needs the maintainer, one line")
        elif name == "set-cap":
            q.add_argument("cap", type=int, metavar="N", help="the cap, a whole number from 0")
        else:
            q.add_argument("target", metavar="I-n|GLOB", help="the rule's id or the protected glob")

    p = sub.add_parser(
        "milestones",
        help=(
            "print the milestones a lane with milestone = true waits on, a stable tag overtook or shipped,"
            " or is missing (specs 022 and 068)"
        ),
    )
    p.add_argument("--json", action="store_true", help="print the rows and the read's error as one JSON object")
    p.add_argument("--now", help="ISO time with offset (default: now)")

    p = sub.add_parser(
        "deprecations",
        help="print which connected repos still rely on each deprecated key, with its upgrade's state (spec 047)",
    )
    p.add_argument("id", nargs="?", help="one deprecation's id, such as agents-prs (default: every one)")
    p.add_argument(
        "--repo",
        dest="repos",
        action="append",
        default=[],
        metavar="owner/name",
        help="a repo to read, repeatable; with --fleet, instead of this host's gate jobs' repos",
    )
    p.add_argument("--fleet", type=Path, metavar="FILE", help="github-ship-watch's fleet file: the repos to read")
    p.add_argument("--host", action="store_true", help="read this host's gate jobs' repos too, with --repo or --fleet")
    p.add_argument("--json", action="store_true", help="print the report as one JSON object")

    p = sub.add_parser("upgrade", help=f"list the config upgrades {CONFIG_PATH} hasn't decided (spec 014)")
    acts = p.add_mutually_exclusive_group()
    acts.add_argument(
        "--apply",
        metavar="ID",
        help="make the upgrade's edit in the checkout: the config line and its files; no commit",
    )
    acts.add_argument(
        "--propose",
        action="store_true",
        help="open or update one shipmill-upgrade issue per pending upgrade (none under observe), taking"
        " shipmill-upgrade-later off one whose upgrade is newer than its marker's version, and close the issue"
        " of each upgrade the config decided",
    )
    p.add_argument("--json", action="store_true", help="print the result as JSON")

    p = sub.add_parser("init", help=f"write {CONFIG_PATH} and {CALLER}")
    p.add_argument("--ci", default="ci.yml", help="the CI workflow a release commit must pass (default: ci.yml)")
    p.add_argument("--force", action="store_true", help="overwrite existing files")
    p.add_argument(
        "--no-fragments",
        action="store_true",
        help="leave [changelog] fragments unset and write no changelog.d/README.md: each PR edits the CHANGELOG",
    )
    p.add_argument(
        "--operate",
        action="store_true",
        help=f"write {OPERATE_CALLER}, which runs shipmill operate every 10 minutes, and add to the policy's"
        " [autonomy] rollback and each deploy.<env> it doesn't set, at their defaults",
    )
    p.add_argument(
        "--downstream",
        action="store_true",
        help=f"write only {DOWNSTREAM_CALLER}, which runs the [downstream] repositories' tests on each pull request",
    )
    p.add_argument(
        "--caller",
        action="store_true",
        help=f"write only {CALLER}, from the existing {CONFIG_PATH}: its schedule follows the policy's triggers",
    )
    p.add_argument(
        "--land-as-app",
        action="store_true",
        help=f"set land-environment on {CALLER}'s land job, the name it has already or {LAND_ENVIRONMENT}, so land"
        " pushes the protected branches as the App in [release] app_id, else [agents] app_id, with the"
        " environment's SHIPMILL_LAND_KEY; needs one of the two. A"
        f" repository whose owner isn't shipmill gets the local land job, {LOCAL_LAND}, which its land job calls",
    )
    p.add_argument(
        "--runs-on",
        metavar="RUNNER",
        help=f"the runner shipmill's release jobs run on, written into {CALLER} (with --operate, the operate"
        f" job's, written into {OPERATE_CALLER}): a label, such as self-hosted, or a JSON list of labels,"
        ' such as \'["self-hosted", "linux"]\' (default: ubuntu-latest)',
    )

    p = sub.add_parser(
        "gate",
        help=(
            f"start a Claude Code session only when the repo's state needs one ([agents] in {CONFIG_PATH}); "
            "every tick prunes the worktrees that landed"
        ),
    )
    p.add_argument("slug", metavar="owner/name", help="the GitHub repo; --repo is its checkout")
    p.add_argument("--claude-arg", action="append", default=[], help="extra flag for the session (repeatable)")
    p.add_argument(
        "--refresh",
        action="store_true",
        help="move this detached, clean gate checkout to origin's default branch before reading it",
    )
    p.add_argument(
        "--dry-run",
        action="store_true",
        help="decide and print; start, stop, move, or prune nothing (lists what it would prune when due)",
    )
    p.add_argument("--json", action="store_true", help="print the decision, with the pruned worktrees, as JSON")
    p.add_argument(
        "--sandbox",
        action="store_true",
        help=(
            '[agents] mode = "headless": run each session in Claude Code\'s sandbox, which keeps it from the'
            f" host's keys and from hosts [agents.sandbox] doesn't declare (spec 087); {SANDBOX_EXPERIMENTAL}"
        ),
    )
    p.add_argument(
        "--walk",
        action="store_true",
        help="run the change check and walk the work tiers whether or not anything changed (specs 046, 103)",
    )
    p.add_argument(
        "--sweep",
        action="store_true",
        help="run the change check and read the timed sections whether or not a sweep is due",
    )
    p.add_argument(
        "--view",
        choices=VIEWS,
        help=(
            "with --dry-run --walk: list the open items by holder (the default) or in the walk's tier"
            " and row order (spec 141)"
        ),
    )
    p.add_argument(
        "--every",
        type=_every,
        help=(
            f"accepted and ignored, {EVERY_MIN}..{EVERY_MAX}, so a launchd job written before spec 138 keeps"
            " running: every tick runs a cheap pre-check, and the change check on the tick that sees a move"
        ),
    )
    p.add_argument(
        "--app-key",
        type=Path,
        help="the private key of the App in [agents] app_id (default: ~/.config/shipmill/app-<app_id>.pem)",
    )
    credentials = p.add_mutually_exclusive_group()  # S-100-7: one credential per gate
    credentials.add_argument(
        TOKEN_FLAG,
        type=Path,
        help=(
            "the file holding the long-lived token `claude setup-token` printed, mode 600, for the sessions"
            " (default: ~/.config/shipmill/claude-token; without it, the interactive login)"
        ),
    )
    credentials.add_argument(
        KEY_FLAG,
        type=Path,
        help=(
            "the file holding a Console API key, mode 600, that headless sessions bill to (no default;"
            " with it, the token file and the login are never used)"
        ),
    )

    p = sub.add_parser(
        "worktrees", help="list every worktree of the repository as REMOVABLE once its work landed, or KEPT and why"
    )
    p.add_argument(
        "--prune",
        action="store_true",
        help=(
            "remove each REMOVABLE worktree (never forced) and the local branch it held, keeping the branch "
            "when its commits aren't proven landed (its note says so); print them REMOVED"
        ),
    )
    p.add_argument(
        "--dry-run", action="store_true", help="with --prune: print the REMOVABLE ones as WOULD_REMOVE, remove nothing"
    )
    p.add_argument("--json", action="store_true", help="print the worktrees as one JSON object")

    p = sub.add_parser(
        "app-token",
        help=(
            "print an installation token of a GitHub App, limited to one repo; cached in the checkout, "
            "else in $XDG_CACHE_HOME/shipmill/<owner>/<repo>/ (default ~/.cache)"
        ),
    )
    p.add_argument(
        "slug", metavar="owner/name", nargs="?", help="the GitHub repo the token is limited to; --repo is its checkout"
    )
    p.add_argument("--app-id", type=int, help="the App's id, as [agents] app_id names it; needed but with --check")
    p.add_argument(
        "--app-key",
        type=Path,
        help="the App's private key (default: $SHIPMILL_APP_KEY when set, else ~/.config/shipmill/app-<app_id>.pem)",
    )
    p.add_argument(
        "--check",
        action="store_true",
        help=(
            "say whether the App is available to this session, as the delivery hook tests it, and nothing more: "
            "exit 0 with [agents] app_id set and a non-empty SHIPMILL_APP_KEY or a key file at "
            "~/.config/shipmill/app-<app_id>.pem, else exit 2 naming why; mints, prints, and reads no token or "
            "key (spec 033)"
        ),
    )
    p.add_argument(
        "--git-credential",
        metavar="OPERATION",
        help=(
            "answer git's credential protocol on stdin: get prints username=x-access-token and the token "
            "as password for https://github.com; store, erase, and other operations print nothing"
        ),
    )
    p.add_argument(
        "--permission",
        action="append",
        metavar="NAME=ACCESS",
        help=(
            "repeatable: ask for this permission alone instead of a session's whole table, such as "
            "contents=write; each NAME is one the App's table has, at read or write but no more than the table's "
            "access (metadata read comes with every token); the token is cached apart in "
            "app-token-<permissions>.json; with --git-credential too, never with --check or --product (D-90)"
        ),
    )
    p.add_argument(
        "--product",
        action="store_true",
        help=(
            "in the product's home repo: the coordinator's token over every repo [product] repos lists under "
            "owner (owner/name must be listed), with contents read, issues write, pull requests read, and "
            "metadata read, cached in app-token-product-<owner>.json (spec 038, D-47)"
        ),
    )

    for group in script_commands.COMMANDS:  # spec 148: main hands both to script_commands before parsing
        p = sub.add_parser(group, add_help=False, help=script_commands.HELP[group])
        p.add_argument("words", nargs=argparse.REMAINDER)

    p = sub.add_parser(
        "plugin-clean",
        help=(
            "list the project- and local-scope installs of shipmill@shipmill that shadow the user install;"
            " with --apply, remove them (spec 039)"
        ),
    )
    p.add_argument(
        "--apply",
        action="store_true",
        help=(
            "uninstall each in its folder, restoring the folder's .claude/settings.json and settings.local.json;"
            " only from a terminal, and only with a user-scope install on the host"
        ),
    )

    p = sub.add_parser("app-create", help="create the gate's GitHub App in one click (spec 006)")
    p.add_argument(
        "--owner", help="the personal account or org that owns the App (default: asked, else your personal account)"
    )
    visibility = p.add_mutually_exclusive_group()
    visibility.add_argument(
        "--public", dest="public", action="store_const", const=True, help="installable on any account"
    )
    visibility.add_argument(
        "--private", dest="public", action="store_const", const=False, help="installable on the owner only"
    )
    p.add_argument("--name", help="the App's name, unique on GitHub (default: shipmill-<owner>, then shipmill-<login>)")
    p.add_argument("--repos", help="the gated repos as owner/name,...; skips looking for them")
    p.add_argument("--dry-run", action="store_true", help="print the plan; create nothing")
    p.add_argument("--json", action="store_true", help="print the plan and the result as one JSON object")
    p.add_argument("--no-browser", action="store_true", help="print the URLs instead of opening them")

    p = sub.add_parser("app-install", help="guide installing the gate's GitHub App on more repos (spec 007)")
    p.add_argument("repos", nargs="*", metavar="owner/name", help="the repos the App should cover (default: origin's)")
    p.add_argument("--app-id", type=int, help="the App's id (default: [agents] app_id)")
    p.add_argument("--app-key", type=Path, help="the App's private key (default: ~/.config/shipmill/app-<app_id>.pem)")
    p.add_argument("--no-browser", action="store_true", help="print the page instead of opening it")
    p.add_argument(
        "--check",
        action="store_true",
        help=(
            "open no page and wait for nothing: exit 0 when a token the App mints for the one repo reads it, "
            "1 when it can't (spec 082)"
        ),
    )
    p.add_argument("--json", action="store_true", help="print the result as one JSON object")

    p = sub.add_parser(
        "app-login",
        help=(
            "let [agents] app_id's GitHub App write as you: GitHub's device flow, your user access token stored "
            "in ~/.config/shipmill/user-<app_id>-<login>.json with mode 0600 (spec 051)"
        ),
    )
    p.add_argument(
        "--app-key",
        type=Path,
        help="the App's private key (default: $SHIPMILL_APP_KEY when set, else ~/.config/shipmill/app-<app_id>.pem)",
    )

    p = sub.add_parser(
        "app-logout",
        help=(
            "delete a login's stored user token and revoke it when SHIPMILL_APP_CLIENT_SECRET is set; else say "
            "where to revoke the App in GitHub's settings (spec 051)"
        ),
    )
    p.add_argument("login", help="the GitHub login app-login stored, such as octocat")

    p = sub.add_parser("product", help=f"read or edit the product's direction, {DIRECTION} (spec 024)")
    acting = p.add_subparsers(dest="product", required=True)
    checking = acting.add_parser("check", help=f"exit 1 naming the file, line, and rule {DIRECTION} breaks")
    checking.add_argument(
        "--ref",
        help=f"read {DIRECTION} and its moved sections' files as committed at this git ref, not the working tree "
        "(spec 034); exit 2 when git can't resolve it",
    )
    adding = acting.add_parser(
        "add", help="append an item with the next id, one above any the direction's history held; print it"
    )
    adding.add_argument("section", choices=[s.option for s in Section if s.prefix is not None])
    adding.add_argument("text", help="the item's text, one line")
    editing = acting.add_parser("edit", help="rewrite one item's text; its id stays")
    editing.add_argument("id", help="the item's id, such as G-3")
    editing.add_argument("text", help="the item's new text, one line")
    retiring = acting.add_parser("retire", help="remove one item; its id is never handed out again")
    retiring.add_argument("id", help="the item's id, such as G-3")
    measuring = acting.add_parser(
        "measure", help="write or replace a goal's measure line, or remove it with --clear (spec 027); print it"
    )
    measuring.add_argument("id", help="the goal's id, such as G-3")
    measured = measuring.add_mutually_exclusive_group(required=True)
    measured.add_argument("measure", nargs="?", help='"<metric> <comparison> <target>", such as "human_touch <= 20%%"')
    measured.add_argument("--clear", action="store_true", help="remove the goal's measure line")
    goaling = acting.add_parser(
        "goal",
        help="rewrite a goal as `<outcome>. Check: <check>. By: <horizon>`, keeping its outcome (spec 105); print it",
    )
    goaling.add_argument("id", help="the goal's id, such as G-3")
    goaling.add_argument("--check", required=True, help="what shows the goal is met, one line")
    goaling.add_argument("--by", required=True, help="the horizon: a date, YYYY-MM-DD, or a release, X.Y.Z")
    holding = acting.add_parser(
        "held",
        help="rewrite a goal as a standing measure, `Held: <statement>. Threshold: <threshold>. Source: <source>`, "
        "keeping its statement and measure line (spec 105); print it",
    )
    holding.add_argument("id", help="the goal's id, such as G-3")
    holding.add_argument("--threshold", required=True, help="the level it is held at, one line")
    holding.add_argument("--source", required=True, help="where its value is read, one line")
    serving = acting.add_parser(
        "serves",
        help="in a component, write or replace the line naming the product goals a goal serves, or remove it with "
        "--clear (spec 071); print it",
    )
    serving.add_argument("id", help="the component goal's id, such as G-3")
    served = serving.add_mutually_exclusive_group(required=True)
    served.add_argument(
        "goals", nargs="*", default=[], help="the ids of the product home's goals it serves, such as G-2"
    )
    served.add_argument("--clear", action="store_true", help="remove the goal's serves line")
    meeting = acting.add_parser(
        "met", help="record a goal of kind goal as met: append `. Met: <date>` to its text (spec 106); print it"
    )
    meeting.add_argument("id", help="the goal's id, such as G-3")
    meeting.add_argument("--on", metavar="YYYY-MM-DD", help="the date it was met (default: today in UTC)")
    dropping = acting.add_parser(
        "drop",
        help="record a goal of kind goal as dropped: append `. Dropped: <today>: <reason>` to its text (spec 106); "
        "print it",
    )
    dropping.add_argument("id", help="the goal's id, such as G-3")
    dropping.add_argument("--reason", required=True, help="why it was dropped, one line")
    checking.add_argument(
        "--local",
        action="store_true",
        help=f"read only this checkout's {DIRECTION}, never the product home's (spec 071)",
    )
    for each in (
        checking,
        adding,
        editing,
        retiring,
        measuring,
        goaling,
        holding,
        serving,
        meeting,
        dropping,
    ):  # also after it: `product check --repo DIR`
        each.add_argument("--repo", type=Path, default=argparse.SUPPRESS, help="the repository checkout (default: .)")

    p = sub.add_parser("downstream", help="run the downstream repositories' tests on a pull request (spec 032)")
    acting = p.add_subparsers(dest="downstream", required=True)
    q = acting.add_parser(
        "start", help="write a check per downstream on the pull request's head and dispatch each one's workflow"
    )
    q.add_argument("--repo", type=Path, default=argparse.SUPPRESS, help="the repository checkout (default: .)")
    q.add_argument("--pr", required=True, type=int, help="the library's pull request")
    q.add_argument("--app-key", required=True, type=Path, help="the private key of the App in [downstream] app_id")
    q.add_argument(
        "--actor",
        help="who started a workflow_dispatch run ($GITHUB_TRIGGERING_ACTOR); omitted on pull_request_target",
    )
    q.add_argument(
        "--sha",
        help="with --actor: the full head SHA the person read; start refuses any other head with exit 1",
    )
    q = acting.add_parser(
        "collect", help="read each downstream run start dispatched back into its check, once it ends or times out"
    )
    q.add_argument("--repo", type=Path, default=argparse.SUPPRESS, help="the repository checkout (default: .)")
    q.add_argument("--pr", required=True, type=int, help="the library's pull request")
    q.add_argument("--head", required=True, help="the full head SHA start wrote the checks on")
    q.add_argument("--app-key", required=True, type=Path, help="the private key of the App in [downstream] app_id")

    p = sub.add_parser("launchd", help="run the gate for a dedicated checkout every few minutes (macOS)")
    p.add_argument("slug", metavar="owner/name", help="the GitHub repo; --repo is its gate checkout")
    p.add_argument(
        "--every",
        type=int,
        help="accepted and ignored: the job's gate runs the change check on the tick that sees a move (spec 138)",
    )
    p.add_argument(
        INTERVAL_FLAG,
        CHECK_EVERY_FLAG,  # #2571: the old name, still accepted
        dest="interval",
        type=int,
        default=DEFAULT_CHECK_EVERY,
        help=(
            f"minutes between runs, the job's StartInterval, each run a cheap pre-check and the change check"
            f" on a move, 1..{INTERVAL_MAX} (default: {DEFAULT_CHECK_EVERY}); {CHECK_EVERY_FLAG} is the same option"
        ),
    )
    p.add_argument("--tool", default=DEFAULT_TOOL, help=f"where uvx gets shipmill (default: {DEFAULT_TOOL})")
    p.add_argument("--claude-arg", action="append", default=[], help="extra flag for the session (repeatable)")
    p.add_argument(
        "--sandbox",
        action="store_true",
        help=(
            "pass --sandbox to the job's gate: its headless sessions run in Claude Code's sandbox (spec 087);"
            f" {SANDBOX_EXPERIMENTAL}"
        ),
    )
    p.add_argument(
        "--app-key",
        type=Path,
        help="pass the private key of the App in [agents] app_id to the job's gate (made absolute)",
    )
    credentials = p.add_mutually_exclusive_group()  # S-100-7: one credential per gate
    credentials.add_argument(
        TOKEN_FLAG,
        type=Path,
        help="pass the Claude token file's path (never the token) to the job's gate (made absolute)",
    )
    credentials.add_argument(
        KEY_FLAG,
        type=Path,
        help="pass the Console API key file's path (never the key) to the job's gate (made absolute)",
    )
    p.add_argument("--print", action="store_true", help="print the job's plist; install nothing")
    p.add_argument("--remove", action="store_true", help="unload and delete the repo's job")
    return parser


def _release_args(p: argparse.ArgumentParser) -> None:
    p.add_argument("--lane", required=True, choices=[ln.value for ln in Lane])
    p.add_argument("--version", required=True, type=Version.parse)


def main(
    argv: list[str],
    github: GitHub | None = None,
    http: Http | None = None,
    sessions: Sessions | None = None,
    api: Api | None = None,
    signer: Signer | None = None,
    stdin: TextIO | None = None,
    state: StateRunner | None = None,
    environ: Mapping[str, str] | None = None,
    home: Path | None = None,
    library: Library | None = None,
    downstream_reader: Reader | None = None,
    login: LoginReader | None = None,
    claude: Runner | None = None,
    web: Web | None = None,
    deprecation_reads: deprecations_report.Reads | None = None,
    today: dt.date | None = None,
    now: dt.datetime | None = None,
    rules_reader: RulesReader | None = None,
    execute: Exec | None = None,
    git_env: Mapping[str, str] | None = None,
    gh_writer: Callable[..., ForgeWriter] = ForgeWriter,
) -> int:
    """execute stands in for the exec that replaces a gate tick with the plugin's version, and
    claude also for the plugin read and the uvx probe before it (D-164); github stands in for
    gh, http for the health checks, sessions for `claude agents`, api for GitHub's REST API,
    signer for openssl, stdin for git's credential request, state for watch_state.py (and
    doctor's AGENT_AS_PERSON read), environ for this process's env, home for the user's home,
    library for the library's repository
    `downstream start` and `collect` write checks on, downstream_reader for
    what doctor reads of the secrets and the downstream workflows, login for the
    host's gh login, claude for the `claude plugin` and `gh api` commands
    plugin-clean runs, web for github.com's device flow and the token revoke app-login and
    app-logout send (spec 051), deprecation_reads for what `deprecations` reads of each repo and
    today for the date its report names (spec 047), now for the moment a command reads
    the clock at, rules_reader for the branch rules doctor's landing row reads (spec 054), git_env
    for the variables `queue`'s refusal runs its checkout's git with over this process's
    environment, apart from environ (D-208), and gh_writer for what a gate's tick writes a status
    comment through, as tests pass fakes"""
    refused.begin()  # each refused key is said once per command, however often it loads the config
    direct = script_commands.split(argv)
    if direct is not None:  # spec 148: every word after `state` or `script` is the script's, unparsed
        return script_commands.run(*direct)
    queue = _queue_dropped(argv, git_env)
    if queue is not None:  # S-161-17: a dropped command, before parsing and any read
        print(f"shipmill: {queue}", file=sys.stderr)
        return 2
    args = _parser().parse_args(argv)
    if args.command in script_commands.COMMANDS:  # after an option, such as `--repo PATH state ...`
        raise ReleaseError(f"{args.command} comes first, as in `shipmill {args.command} <name> <its arguments>`")
    root: Path = args.repo.resolve()
    env = environ if environ is not None else os.environ
    user_home = home if home is not None else Path.home()
    # S-081-16: the private file's home is the account's, never $HOME, which a session can set
    private_home = home if home is not None else account_home()

    if args.command == "plugin-clean":  # needs no --repo and no config (spec 039)
        where = stdin or sys.stdin
        return plugin_clean.clean(claude or run_command, user_home, args.apply, where.isatty(), print)
    if args.command == "app-token":
        return _app_token(root, args, api or UrllibApi(), signer or Openssl(), stdin or sys.stdin, env, user_home)
    if args.command == "app-install":
        return _app_install(root, args, api or UrllibApi(), signer or Openssl())
    if args.command == "app-login":
        return _user_login(root, args, api or UrllibApi(), web or UrllibWeb(), signer or Openssl(), env, user_home)
    if args.command == "app-logout":
        return _user_logout(root, args, web or UrllibWeb(), env, user_home)
    if args.command == "app-create":
        ask = input if sys.stdin.isatty() and not args.owner else None
        return _app_create(root, args, api or UrllibApi(), signer or Openssl(), ask=ask)
    if args.command == "milestones":
        return _milestones(root, args, github)
    if args.command == "deprecations":  # reads GitHub only, never the checkout's config (spec 047)
        reads = deprecation_reads or deprecations_report.GhReads(state or run_state)
        return _deprecations(args, reads, user_home, today or dt.datetime.now(dt.UTC).date())
    if args.command == "upgrade":
        written = _write_through(root, _settle_login(env, user_home, signer or Openssl(), api or UrllibApi()))
        return _upgrade(root, args, github or GhCli(root, through=written))
    if args.command == "product":
        return _product(root, args, HomeReach(api or UrllibApi(), signer or Openssl(), env, user_home))
    if args.command == "review":
        return _review(root, args)
    if args.command == "merge-checks":
        return _merge_checks(root, args, rules_reader or (GhRules(root) if shutil.which("gh") is not None else None))
    if args.command == "downstream":
        if args.downstream == "collect":
            return _downstream_collect(root, args, library or GhLibrary(root), api or UrllibApi(), signer or Openssl())
        return _downstream_start(root, args, library or GhLibrary(root), api or UrllibApi(), signer or Openssl())
    if args.command == "init":
        # checked before any write, on every path (spec 015)
        runs_on = None if args.runs_on is None else RunsOn.parse(args.runs_on)
        if args.downstream:
            others = (
                ("--caller", args.caller),
                ("--operate", args.operate),
                ("--no-fragments", args.no_fragments),
                ("--runs-on", runs_on is not None),
                ("--land-as-app", args.land_as_app),
            )
            for flag, given in others:
                if given:
                    raise ReleaseError(f"--downstream writes only {DOWNSTREAM_CALLER}; drop {flag}")
            print(f"wrote {init_downstream(root, args.force).relative_to(root)}")
            print(f"next: add the App's key as the SHIPMILL_DOWNSTREAM_KEY secret, then run `{cli_command()} doctor`")
            return 0
        if args.caller:
            for flag, given in (("--operate", args.operate), ("--no-fragments", args.no_fragments)):
                if given:
                    raise ReleaseError(f"--caller writes only {CALLER}, from the existing policy; drop {flag}")
            origin = _known_origin(root) if args.land_as_app else None  # the owner the opt-in needs (#1967)
            caller = init_caller(root, args.ci, args.force, runs_on, land_as_app=args.land_as_app, repo=origin)
            for path in caller.written:
                print(f"wrote {path.relative_to(root)}")
            if caller.unused_local_land:  # S-121-6
                print(f"left {LOCAL_LAND} as it is: {CALLER} no longer calls it, so it can be deleted")
            if args.land_as_app:
                print(
                    f"next: create the {caller.environment} environment, limited to the default branch, with the App's"
                    f" private key as its SHIPMILL_LAND_KEY secret, then run `{cli_command()} doctor`"
                )
                if LOCAL_LAND in (p.relative_to(root) for p in caller.written):
                    print(
                        f"a later shipmill release may ask to refresh {LOCAL_LAND.name} with"
                        f" `{cli_command()} {LOCAL_LAND_REFRESH}`"
                    )
            else:
                print(f"next: run `{cli_command()} doctor`")
            return 0
        if args.operate:
            if args.land_as_app:
                raise ReleaseError(
                    f"--land-as-app sets {CALLER}'s land job; --operate leaves {CALLER} alone; drop --land-as-app"
                )
            for path in init_operate(root, args.force, runs_on):
                print(f"wrote {path.relative_to(root)}")
            print(f"next: run `{cli_command()} doctor`")
            return 0
        initialized = init(
            root,
            args.ci,
            args.force,
            fragments=not args.no_fragments,
            runs_on=runs_on,
            land_as_app=args.land_as_app,
        )
        for path in initialized.written:
            print(f"wrote {path.relative_to(root)}")
        print(f"next: review the policy, then run `{cli_command()} doctor`")
        return 0
    if args.command == "doctor":
        slug = _doctor_repo(root)
        plugins = None if slug is None else (lambda: read_plugin_rows(slug, root))
        people = (
            None
            if slug is None
            else (lambda app_id: agent_as_person.read(slug, state or run_state, dt.datetime.now(dt.UTC), app_id))
        )
        hooks = _hook_test(root, env, user_home)
        has_gh = shutil.which("gh") is not None
        key: Path | None = None if args.app_key is None else args.app_key.expanduser()
        hub_api, hub_signer = api or UrllibApi(), signer or Openssl()
        job = None if slug is None or sys.platform != "darwin" else read_job(slug, user_home)
        job_args = None if job is None else job_arguments(job)
        checks = doctor(
            root,
            github or (GhCli(root) if has_gh else None),
            plugins,
            people,
            slug,
            hooks=hooks,
            auth=_claude_auth(env),
            # S-100-18, S-100-23: the job's credential, its key refused unopened without --sandbox;
            # without a slug there is no job, so the repo is never named
            credential=lambda: job_credential(job_args, user_home, slug or "<owner/repo>", inspect),
            launchd_job=job is not None,
            launchd_every=None if job is None else job_every(job),  # S-102-15
            downstream=downstream_reader or (GhReader(root) if has_gh else None),
            app=app_on_host(key, user_home, hub_signer, hub_api, lambda: dt.datetime.now(dt.UTC)),
            gate_cli=None if slug is None else (lambda: gate_cli_of(slug, state_folder(root), user_home)),
            pypi=lambda url: _pypi_status(url, http),
            product=product_on_host(
                key,
                user_home,
                lambda owner: state_dir(Git(root)) / product_cache(owner),
                hub_signer,
                hub_api,
                lambda: dt.datetime.now(dt.UTC),
            ),
            home_reader=GhReader(root) if has_gh else None,
            home=user_home,
            session_app=session_app_on_host(key, user_home, hub_signer, hub_api, lambda: dt.datetime.now(dt.UTC)),
            rules=lambda: rules_reader or (GhRules(root) if has_gh else None),
            leaks=LeakProbe(private_home, gitleaks_version, lambda: repo_visibility(root, slug)),
            identity=identity_on_host(key, user_home, hub_signer, hub_api, lambda: dt.datetime.now(dt.UTC)),
            sandboxed=args.sandbox or (job is not None and SANDBOX_FLAG in job_arguments(job)),  # spec 087
            # D-223: whether the gate's token reads a person's permission, the host's gh login's
            trust=trust_on_host(
                key, user_home, hub_signer, hub_api, lambda: dt.datetime.now(dt.UTC), lambda: _login_or_none(root)
            ),
        )
        for check in checks:
            print(f"{check.status} {check.name}: {check.detail}")
        return 1 if any(c.status == "FAIL" for c in checks) else 0
    if args.command == "gate":
        # spec 117: the tick's state labels are written as `shipmill gh` writes
        through = _GhPath(
            AppReach(api or UrllibApi(), signer or Openssl(), web or UrllibWeb()), env, user_home, gh_writer
        )
        # D-164: the tick runs on the plugin's version, re-executing before it reads GitHub
        switched = _gate_switch(root, list(argv), env, execute or _execute, claude or _switch_run)
        if environ is None:  # read once: the sessions this tick starts don't inherit the marker
            os.environ.pop(SWITCHED, None)
        return _gate(root, args, github or GhCli(root), sessions or ClaudeSessions(root), through, switched)
    if args.command == "launchd":
        return _launchd(root, args)
    if args.command == "worktrees":
        if args.dry_run and not args.prune:
            raise ReleaseError("--dry-run goes with --prune")
        git = Git(root)
        judged = judge(git, github or GhCli(root), sessions or ClaudeSessions(root), dt.datetime.now(dt.UTC))
        if args.prune:
            judged = prune(git, judged, args.dry_run)
        sys.stdout.write(json.dumps(worktrees_report(judged), indent=2) + "\n" if args.json else table(judged))
        return 0

    policy = Policy.load(config_path(root))

    def hub() -> GitHub:
        """gh, built only by the commands that read GitHub, so settle-minutes, sync, notes, and
        cleanup run on a host without it (#1000)"""
        if github is not None:
            return github
        # a body cut to fit links the policy's changelog (#499), the default one without [changelog]
        through = _write_through(root, _settle_login(env, user_home, signer or Openssl(), api or UrllibApi()))
        if policy.changelog_config is None:
            return GhCli(root, through=through)
        return GhCli(root, changelog=policy.changelog, through=through)

    git = Git(root, policy.bot_name, policy.bot_email)
    today = dt.datetime.now(dt.UTC).date()
    if args.command == "settle-minutes":
        print(policy.settle_minutes)
    elif args.command == "ruleset":
        print(json.dumps(branch_ruleset(policy, root), indent=2))
    elif args.command == "plan":
        event = Event(args.event or env.get("GITHUB_EVENT_NAME") or Event.MANUAL.value)
        lane = Lane(args.lane) if args.lane else None
        hotfix = Hotfix(_ints(args.hotfix_prs), args.hotfix_from or None) if lane is Lane.HOTFIX else None
        if hotfix is None and (args.hotfix_prs or args.hotfix_from):
            raise ReleaseError("--hotfix-prs and --hotfix-from go with --lane hotfix")
        actor = Actor(args.actor) if args.actor else None
        decision = Planner(git, policy, hub(), _now(args.now)).plan(event, lane, args.dry_run, hotfix, actor)
        outputs = decision.outputs()
        print(json.dumps(outputs, indent=2))
        _outputs(args.github_output, outputs)
    elif args.command == "propose":
        for done in propose(git, policy, hub(), _proposals(args.proposals)):
            print(f"{done.outcome} #{done.issue}: {done.proposal.lane} {done.proposal.version}, {done.proposal.cause}")
    elif args.command == "prepare":
        prepared = prepare(
            git,
            policy,
            Lane(args.lane),
            args.version,
            args.base,
            args.date or today,
            tuple(args.merges.split()),
            _ints(args.prs),
            commit=args.commit or args.push,
            push=args.push,
            github=hub(),
            run=ActionsRun.parse(args.workflow_ref, args.run_id) if args.push else None,
        )
        for changed in prepared.changed:
            print(f"stamped {changed}")
        if args.push:
            _report_work_branch(prepared, work_branch(args.version), args.workflow_ref, args.step_summary)
        sha = prepared.sha if (prepared.pushed or not args.push) else ""
        _outputs(args.github_output, {"sha": sha})
    elif args.command == "land":
        # minted before land reads or pushes anything: a failure pushes nothing (S-054-5)
        pusher = None if args.app_key is None else _land_app(root, policy, args.app_key, env, api, signer)
        landed = land(
            git,
            policy,
            hub(),
            Lane(args.lane),
            args.version,
            args.sha,
            args.base,
            args.date or today,
            waiting=Waiting(pypi=_pypi_status),
            app=pusher,
        )
        print(
            json.dumps(
                {
                    "tag": landed.tag,
                    "placed": landed.placed,
                    "synced": landed.synced,
                    "published": list(landed.published),
                },
                indent=2,
            )
        )
    elif args.command == "close-proposal":
        print(close_released(policy, hub(), Lane(args.lane), args.version, run_url(os.environ)))
    elif args.command == "close-milestone":
        # land.yml's milestone job, after the land job; a pre-release or a lane without
        # close_milestone calls GitHub for nothing, so it needs no `issues` grant (S-068-5)
        rolled = close_milestone(policy, hub(), Lane(args.lane), args.version)
        if rolled.said:
            print(rolled.said)  # stdout is the Release run's summary (land.yml)
        if rolled.failed:
            # S-068-6: the land job pushed the tag and published the release; this job fails after them
            problem = f"{args.version.tag} is released; {rolled.failed}"
            print(problem)
            print(f"shipmill: {problem}", file=sys.stderr)
            return 1
    elif args.command == "cleanup":
        print("deleted the work branch" if cleanup(git, args.version) else "no work branch to delete")
    elif args.command == "sync":
        released = git.show(args.version.tag, policy.changelog)
        if released is None:
            raise ReleaseError(f"no {policy.changelog} at {args.version.tag}")
        newest = all(t.version <= args.version for t in git.tags() if t.version.is_stable)
        for changed in sync(git, policy, args.version, released, args.date or today, newest):
            print(f"synced {changed}")
    elif args.command == "operate":
        operated = hub()  # before git reads the tags: no gh fails first, with the fix
        dispatcher = _app_gh(root, env, policy.changelog, DISPATCH_TOKEN, user_home)
        not_started: RollbackNotStarted | None = None
        if args.approve:
            report = approve(policy, operated, args.approve, args.dry_run, dispatcher) + "\n"
        elif args.approve_rollback:
            report = approve_rollback(policy, operated, args.approve_rollback, args.dry_run, dispatcher) + "\n"
        else:
            proposer = _app_gh(root, env, policy.changelog, PROPOSAL_TOKEN, user_home)
            try:
                reports = operate(
                    policy, git, operated, http or UrllibHttp(), _now(args.now), args.dry_run, proposer, dispatcher
                )
            except RollbackNotStarted as exc:  # S-125-9: every environment is reported, then exit 2
                reports, not_started = list(exc.reports), exc
            report = summary(reports, args.dry_run)
        sys.stdout.write(report)
        if args.step_summary is not None:
            with args.step_summary.open("a", encoding="utf-8") as out:
                out.write(report)
        if not_started is not None:
            raise not_started
    elif args.command == "notes":
        text = git.show(args.version.tag, policy.changelog)
        if text is None:
            raise ReleaseError(f"no {policy.changelog} at {args.version.tag}")
        stable = [t.version for t in git.tags() if t.version.is_stable and t.version < args.version]
        pending = [] if args.version.is_stable else fragments.at_revision(git, policy, args.version.tag)
        since = max(stable) if stable else None
        sys.stdout.write(notes(policy, text, args.version, since, fragments.entries(pending)))
    return 0


def _annotation(text: str) -> str:
    """text as a workflow command's message: GitHub reads %, CR, and LF as escapes"""
    return text.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")


def _report_work_branch(prepared: Prepared, work: str, workflow_ref: str, step_summary: Path | None) -> None:
    """Make a stop at a work branch on origin, or its recovery, visible: an annotation, a
    step-summary line, and stderr; the run stays green either way (D-18)"""
    if not prepared.found:
        return
    workflow = workflow_ref.partition("@")[0].rsplit("/", 1)[-1] or "the release workflow"
    at = f"{work} is on origin at {prepared.found[:12]}"
    if prepared.stop is None:
        level, title = "notice", "Orphaned work branch replaced"
        text = f"{at}, and no other run of {workflow} is queued or in progress: deleted it and pushed this run's own"
    else:
        level, title = "warning", "Work branch held"
        why = {
            Stop.OWNED: f"another queued or in-progress run of {workflow} may own it",
            Stop.FORBIDDEN: (
                f"this run can't list the runs of {workflow} to tell whether one owns it: grant `actions: read`"
                f" to the prepare job in {CALLER}, so a run deletes a work branch no run owns"
            ),
            Stop.OUTSIDE: "outside a GitHub Actions run nothing tells whether a run owns it",
        }[prepared.stop]
        text = f"{at}; {why}. This run releases nothing; delete the branch if no run uses it"
    print(text, file=sys.stderr)
    print(f"::{level} title={title}::{_annotation(text)}")
    if step_summary is not None:
        with step_summary.open("a", encoding="utf-8") as out:
            out.write(f"{title}: {text}\n\n")


def _hook_test(root: Path, environ: Mapping[str, str], home: Path) -> Callable[[], HookTest]:
    """Spec 026's self-test for a session in root, looking programs up on environ's PATH; its
    `claude plugin list --json` read runs with SWITCH_TIMEOUT, so a hung one is an unread test
    and never holds the tick (#2594)"""
    path = environ.get("PATH", "")

    def which(name: str) -> str | None:
        return shutil.which(name, path=path)

    return partial(self_test, root, _switch_run, run_hook, which, home, environ)


def _session_plugin(root: Path, home: Path) -> Callable[[], tuple[Path, str]]:
    """Spec 064: the install a session in root loads, for the check of [agents] verify; its
    `claude plugin list --json` read runs with SWITCH_TIMEOUT (#2594)"""
    return partial(verifying.plugin_root, root, _switch_run, home)


def _verify(
    root: Path,
    git: Git,
    claude_args: Sequence[str],
    environ: Mapping[str, str],
    home: Path,
    sandbox: Sandboxer | None = None,
) -> verifying.Planner:
    """Spec 064's check of [agents] verify as a headless session in root meets it: the gate's
    --claude-arg flags and environment, origin's default branch, and the plugin a session loads;
    with sandbox (`--sandbox`, S-087-16), in the sandbox a session gets"""
    session = verifying.Headless.of(claude_args, environ, home)
    plugin = _session_plugin(root, home)
    confine = None if sandbox is None else partial(sandbox, None)

    def planned(commands: tuple[str, ...]) -> verifying.Planned:
        return verifying.plan(commands, root, session, git.default_branch, git.show, plugin, run_command, confine)

    return planned


def _claude_auth(environ: Mapping[str, str]) -> Callable[[Token | None], ClaudeAuth]:
    """#500's preflight, with claude looked up on environ's PATH; with a token, spec 035's"""
    program = shutil.which("claude", path=environ.get("PATH", ""))
    return preflight_auth(environ, program)


PYPI_TIMEOUT = 15.0  # seconds the gate waits for PyPI's answer (S-031-24)


def _pypi_status(url: str, http: Http | None = None) -> int:
    """PyPI's HTTP status for url; ReleaseError when no answer comes back"""
    try:
        return (http or UrllibHttp()).get(url, PYPI_TIMEOUT).status
    except Unreachable as exc:
        raise ReleaseError(f"{url}: {exc}") from None


def _execute(argv: list[str], env: dict[str, str]) -> None:
    """D-164: replace this process with argv under env, its output flushed first"""
    sys.stdout.flush()
    sys.stderr.flush()
    os.execvpe(argv[0], argv, env)


# seconds the switch's `claude plugin list --json` read and its `uvx shipmill==<v> --version`
# probe each get, uvx's first install of a release included; past it the tick runs on its own.
# The launch's plugin reads get it too (#2594)
SWITCH_TIMEOUT = 120.0


def _switch_run(cmd: list[str], cwd: Path) -> str:
    """run_command with SWITCH_TIMEOUT: a hung read or probe fails like any other (#2497)"""
    return run_command(cmd, cwd, timeout=SWITCH_TIMEOUT)


def _plugin_host(root: Path, slug: str, home: Path) -> PluginHost:
    """Spec 031: what the launch reads the plugin with. Its `claude plugin list --json` and
    marketplace reads run with SWITCH_TIMEOUT, so a hung one is the launch's failed plugin read,
    reported with what timed out, and never holds the tick (#2594)"""
    return PluginHost(
        _switch_run,
        gate_cli(requires.running(), read_job(slug, home), slug),
        lambda: requires.check(read_config(config_path(root))),
    )


def _gate_switch(root: Path, argv: list[str], env: Mapping[str, str], execute: Exec, run: Runner) -> Switch | None:
    """D-164 (#2497): before the tick reads GitHub, re-execute as `uvx shipmill==<plugin
    version>` with the same arguments when the install a session in the checkout loads is
    another version than this one; plugin.switch says when it doesn't. run runs `claude plugin
    list --json` and the `uvx shipmill==<version> --version` probe, in the checkout"""
    git = Git(root)

    def target() -> Version | None:
        common = git.run("rev-parse", "--path-format=absolute", "--git-common-dir")
        return plugin_version(root, session_project(root, common), run)

    return switch(argv, dict(env), requires.running(), target, lambda cmd: run(cmd, root), execute)


def _gate(
    root: Path,
    args: argparse.Namespace,
    github: GitHub,
    sessions: Sessions,
    through: _GhPath,
    switched: Switch | None = None,
) -> int:
    if args.view is not None and not (args.dry_run and args.walk):  # S-141-6: before any read
        raise ReleaseError(f"--view orders the listing of `gate --dry-run --walk` alone; drop --view {args.view}")
    if args.sandbox:  # #2082: once per invocation, which is one tick
        print(SANDBOX_EXPERIMENTAL, file=sys.stderr)
    git = Git(root)
    path = os.environ.get("PATH", "")

    def session_env(identity: Identity) -> dict[str, str]:
        """The helpers go in the checkout's state folder and run this very shipmill"""
        return prepare_session(identity, state_dir(git) / HELPERS, Path(sys.executable), root, args.slug, path)

    def upgrades_as_app(identity: Identity) -> GhCli:
        """Spec 047: gh as the App, its token limited to the gate's repo and cached where
        `shipmill gh` in this checkout caches it; minted only when a sweep proposes"""
        when = dt.datetime.now(dt.UTC)
        token = app_token(
            state_dir(git) / CACHE, args.slug, identity.app_id, identity.key, when, Openssl(), UrllibApi()
        )
        # spec 158 section 11: the issues an upgrade or a permission notice files follow in the item cache
        bucket = Bucket.app(identity.app_id, args.slug.partition("/")[0]).name  # S-155-3
        return GhCli(root, env=as_app(os.environ, token, bucket), through=_write_through(root, through.settle_login()))

    now = dt.datetime.now(dt.UTC)
    # spec 114: the real gh, past any budget shim on PATH, so a shim never runs itself
    real_gh = shutil.which(
        "gh", path=os.pathsep.join(p for p in path.split(os.pathsep) if BUDGET_SHIMS not in Path(p).parts)
    )

    def tick_bucket(found: ReadsAs) -> Bucket:
        """Spec 114: the App's bucket on the repo's owner when the tick reads as the App, else the host's"""
        app_id = AgentsConfig.load(root, args.slug).app_id if found.identity is ReadIdentity.APP else None
        return Bucket.of_gate(app_id, args.slug)

    def tick_shim(found: ReadsAs) -> Path | None:
        """Spec 114 (S-114-3): the tick's `gh` shim, in the checkout's state folder, its reads at
        the tick's priority on their bucket; none without gh, or on a dry run, which writes nothing"""
        if real_gh is None or args.dry_run:
            return None
        bucket = tick_bucket(found)
        folder = state_dir(git) / BUDGET_SHIMS / bucket.name
        return write_shim(folder, Path(sys.executable), Path(real_gh), bucket, Priority.TICK)

    # spec 093: the tick's own reads go as the App with a read-only token, settled at its first read
    reads = TickReads(
        tick_settle(
            root,
            args.slug,
            state_dir(git),
            args.app_key,
            Path.home(),
            lambda: dt.datetime.now(dt.UTC),
            Openssl(),
            UrllibApi(),
            write=not args.dry_run,
        ),
        shim=tick_shim,
        bucket=lambda found: tick_bucket(found).name,  # S-155-3
    )

    def bucket_env(bucket: Bucket) -> Mapping[str, str] | None:
        """Spec 114 (S-114-8): the environment that reads bucket with its own token: the host's
        login as it is, an App's bucket with the tick's read token when the reads go as that App"""
        if bucket == HOST:
            return as_host(os.environ)
        env = reads.env()
        found = reads.reads_as
        if env is None or found is None or found.identity is not ReadIdentity.APP or tick_bucket(found) != bucket:
            return None
        return env

    # spec 087, with spec 114's ledger writable; the launch and the check of [agents] verify share it
    ledger = ledger_dir(os.environ, Path.home())
    confine = sandbox_for(git, args.slug, Path.home(), STATE_FILES, ledger=ledger) if args.sandbox else None
    decision, launched, waiting, pruned = gate(
        git,
        args.slug,
        lambda: AgentsConfig.load(root, args.slug),
        ClaudeCli(args.claude_arg, home=Path.home()),
        tick_state(args.slug, root, state_dir(git), now, reads, dry_run=args.dry_run),  # S-141-8
        now,
        tick_hold(root, reads),
        pruner(git, github, sessions),
        args.refresh,
        args.dry_run,
        app_check(
            args.slug,
            args.app_key,
            Path.home(),
            Openssl(),
            UrllibApi(),
            lambda: _product_repos(root),
            bots=BotIds(state_dir(git) / BOT_IDS, write=not args.dry_run),  # #1034: a dry run only reads
        ),
        args.app_key is not None,
        session_env,
        lambda: host_login(root),
        plugin=_plugin_host(root, args.slug, Path.home()),
        hooks=_hook_test(root, os.environ, Path.home()),
        auth=_claude_auth(os.environ),
        roles=roles.resolve,
        credential=lambda: _gate_credential(args, Path.home()),
        prune_hours=lambda: AgentsConfig.load(root, args.slug).prune_hours,
        walk_now=args.walk,
        sweep_now=args.sweep,
        github=github_auth(args.slug, root, Openssl(), UrllibApi()),
        stop=stop_group,
        catch_up=lambda: AgentsConfig.load(root, args.slug).catch_up,
        upgrades=Upgrader(lambda: head_config(git), upgrades_as_app, lambda: github),
        verify=_verify(root, git, args.claude_arg, os.environ, Path.home(), confine),
        # spec 060: the installation read with the notice's own token, written with the gate's
        permissions=Seams(api_reads(args.slug, Openssl(), UrllibApi()), upgrades_as_app),
        pauses=pauses_dir(os.environ, Path.home()),  # spec 089: shared by every gate on the host
        usage=usage_probe(os.environ, shutil.which("claude", path=os.environ.get("PATH", ""))),
        sandbox=confine,
        # spec 095: a GitHub limit or a full disk pauses every gate on the host
        host_seams=HostSeams(
            host_folder(os.environ, Path.home()),
            rate_probe(bucket_env, real_gh, None if args.dry_run else Ledger(ledger_dir(os.environ, Path.home()))),
            free_space,
        ),
        reads=reads,
        precheck=gate_precheck(git, args.slug, state_dir(git), reads),  # spec 103; --every is read by nothing
        # spec 087, Per item: a sandboxed launch's item's labels, read as the tick reads (spec 093)
        grants=Deferred(lambda: GhCli(root, env=reads.env())) if args.sandbox else None,
        # spec 102: the claim refs, read as the tick reads (#2201) and written as `shipmill claim`
        # writes them, with --app-key's key
        claims=_gate_claims(root, args.slug, _gate_writes(through, args.app_key), reads.env),
        # spec 157: a limit end's status comments, written as the claims are, with --app-key's key (S-157-6)
        progress=_gate_progress(root, args.slug, _gate_writes(through, args.app_key)),
        switched=switched,  # D-164
        # S-141-5: a dry run with --walk runs pr_gate.py once on every open pull request, as the tick reads
        verdicts=pr_gate_verdicts(args.slug, reads.env) if args.dry_run and args.walk else None,
        cache=item_cache.read_listing,  # S-158-38: a real tick's list read goes through the item cache
    )
    if args.json:
        refusals = refused.records(_refused_or_none(root))  # S-052-11
        print(
            json.dumps(tick_record(decision, launched, waiting, pruned, args.dry_run) | {"refused": refusals}, indent=2)
        )
    else:  # spec 113 (S-113-7): each line starts with its UTC time, so a log line has its place in the day
        print(
            "\n".join(
                stamped(
                    tick_lines(decision, launched, waiting, pruned, args.dry_run, args.view or VIEWS[0]),
                    dt.datetime.now(dt.UTC),
                )
            )
        )
    if args.dry_run and args.walk and decision.listing is None:  # spec 141: the listing is the walk's
        print(
            f"shipmill: no listing: the tick stopped at {decision.action.value} before its walk, so it read no item",
            file=sys.stderr,
        )
    return _gate_exit(decision)


def stamped(lines: Sequence[str], when: dt.datetime) -> list[str]:
    """Spec 113 (S-113-7): each of a tick's text lines starts with the UTC time it was printed"""
    stamp = when.astimezone(dt.UTC).isoformat(timespec="seconds")
    return [f"{stamp} {line}" for line in lines]


def _credential(given: Path | None, home: Path, key: Path | None = None, fs: TokenFs = TOKEN_FS) -> Credential:
    """Spec 100: the key file --anthropic-api-key names, the token file then never opened;
    else spec 035's: the token file --claude-token names, else the default one. The parser
    refuses both flags together (S-100-7)"""
    if key is not None:
        return inspect(key_source(key), fs)
    return inspect(token_source(given, home), fs)


def _gate_credential(args: argparse.Namespace, home: Path, fs: TokenFs = TOKEN_FS) -> Credential:
    """The tick's credential: S-100-21, a key file without --sandbox refused before it is
    looked at (D-144); else _credential's"""
    if args.anthropic_api_key is not None and not args.sandbox:
        return unsandboxed(key_source(args.anthropic_api_key), args.slug)
    return _credential(args.claude_token, home, args.anthropic_api_key, fs)


def _gate_exit(decision: Decision) -> int:
    """Spec 048, Q-1: a failing tick exits 2 after printing its decision: CLAUDE_AUTH, the
    login's (#500) as well as a token file's (spec 035), GITHUB_AUTH, as the App check's
    failure did before it (D-14), and HOOKS_FAILED; every other tick, STALLED included, exits 0.
    A tick a ReleaseError ends exits 2 in run"""
    return 2 if failing(decision) else 0


def _product_repos(root: Path) -> tuple[str, ...]:
    """S-038-7: the repos the gate's App check covers with the product permissions: the config's
    [product] repos in the home repo, none elsewhere"""
    found = ProductConfig.load(root)
    return () if found is None else found.repos


def _cache(root: Path, repo: str, environ: Mapping[str, str], home: Path) -> Path:
    """Spec 004's cache in a checkout's state folder; spec 012's under XDG_CACHE_HOME with none"""
    if not root.is_dir():
        raise ReleaseError(f"--repo {root} is not a folder")
    git = Git(root)
    if git.ok("rev-parse", "--git-common-dir"):
        return state_dir(git) / CACHE
    return cache_outside(repo, environ, home)


def _app_token(
    root: Path,
    args: argparse.Namespace,
    api: Api,
    signer: Signer,
    stdin: TextIO,
    environ: Mapping[str, str],
    home: Path,
) -> int:
    """Specs 004 and 012, Tokens. Never falls back to the host's gh login (D-14): any failure exits 2"""
    if args.check:
        return _app_check(root, args, environ, home)
    if args.slug is None or args.app_id is None:
        raise ReleaseError("app-token needs owner/name and --app-id, or --check alone")
    app_id: int = args.app_id
    if app_id < 1:
        raise ReleaseError(f"--app-id must be 1 or more, got {app_id}")
    key: Path = args.app_key if args.app_key is not None else session_key(app_id, environ, home)
    if args.product:
        if args.permission is not None:
            raise ReleaseError(
                "--permission narrows a token limited to one repo, never --product's, "
                "whose permissions are fixed (D-90)"
            )
        if args.git_credential is not None:
            raise ReleaseError(
                "--product's token never goes to git: the coordinator's pushes reach only the home repo, "
                "through the session's own token (D-47)"
            )
        top, _, repos = coordinator(root, args.slug, f"app-token {args.slug} --product")
        configured = app_id_of(top)
        if configured != app_id:
            raise ReleaseError(
                f"--app-id {app_id} isn't the App the product's token comes from, [agents] app_id {configured}"
            )
        cache = state_dir(Git(top)) / product_cache(args.slug.partition("/")[0])
        print(product_token(cache, repos, app_id, key, dt.datetime.now(dt.UTC), signer, api))
        return 0
    narrowing = None if args.permission is None else Narrowing.parse(tuple(args.permission))
    cache = _cache(root, args.slug, environ, home)
    _component_token(root, args.slug)

    def token() -> str:
        return app_token(cache, args.slug, app_id, key, dt.datetime.now(dt.UTC), signer, api, narrowing)

    if args.git_credential is None:
        print(token())
        return 0
    sys.stdout.write(credential(args.git_credential, stdin.read(), token))
    return 0


def _app_check(root: Path, args: argparse.Namespace, environ: Mapping[str, str], home: Path) -> int:
    """S-033-16: whether the App is available to the session, by the delivery hook's test: the
    checkout's [agents] app_id, then a non-empty SHIPMILL_APP_KEY or a key file at the default
    path. One line either way; exit 2 (ReleaseError) when it isn't. Without app_id (S-082-6):
    exit 0 for [agents] identity = "host", the owner's choice for "none", and the three choices
    when nothing is chosen. It reads the config and git's origin and stats one path: no token,
    no network, no key's bytes"""
    passed = {
        "owner/name": args.slug,
        "--app-id": args.app_id,
        "--app-key": args.app_key,
        "--git-credential": args.git_credential,
        "--permission": args.permission,
        "--product": args.product or None,
    }
    given = [flag for flag, value in passed.items() if value is not None]
    if given:
        raise ReleaseError(f"app-token --check takes no {', '.join(given)}: it reads [agents] app_id from the checkout")
    if not root.is_dir():
        raise ReleaseError(f"--repo {root} is not a folder")
    git = Git(root)
    top = Path(git.run("rev-parse", "--show-toplevel").strip()) if git.ok("rev-parse", "--show-toplevel") else None
    top = top or Folder.of(root).top or root
    identity = gh_identity_of(top)
    app_id = identity.app_id
    if app_id is None:  # S-082-6: the repo's recorded choice, else the three choices
        if identity.identity is WriteAs.HOST:
            print(f'writes here go as the host\'s gh login: {top / CONFIG_PATH} sets [agents] identity = "host"')
            return 0
        repo = Folder(root, top, git.ok("rev-parse", "--show-toplevel")).named()
        if identity.identity is WriteAs.NONE:
            raise owners_choice(repo)
        lines = [f"the App isn't available here: no [agents] app_id in {top / CONFIG_PATH}", *identity_choices(repo)]
        raise ReleaseError("\n".join(lines))
    found = availability(app_id, environ, home)
    if not found.available:
        raise ReleaseError(found.reason)
    print(found.reason)
    return 0


def _component_token(root: Path, repo: str) -> None:
    """S-065-7: a checkout whose config sets [product] home gets a token only for its origin
    repo (D-84). Outside a checkout there is no config, so nothing to refuse; a checkout git
    can't read still has its config, as `shipmill gh` reads it"""
    git = Git(root)
    readable = git.ok("rev-parse", "--show-toplevel")
    top = Path(git.run("rev-parse", "--show-toplevel").strip()) if readable else Folder.of(root).top
    product = None if top is None else ProductConfig.load(top)
    if top is None or product is None or not product.component:
        return
    if not readable:
        raise ReleaseError(
            f"git can't read the checkout at {top}, a component of {product.home}, so its origin repo "
            f"can't be told; `git -C {top} status` names why"
        )
    product.refuse_outside(repo, _origin_repo(top), f"app-token {repo}")


@dataclass(frozen=True, slots=True)
class _GhPath:
    """What a command of shipmill's own writes to GitHub with (spec 053): the App's reach, the environment
    and home its key is found by, and the writer"""

    reach: AppReach
    environ: Mapping[str, str]
    home: Path
    writer: Callable[..., ForgeWriter] = ForgeWriter

    def settle_login(self) -> _SettleLogin:
        """The App bot login the item cache follows this path's writes with (spec 158 section 11)"""
        return _settle_login(self.environ, self.home, self.reach.signer, self.reach.api)


type _SettleLogin = Callable[[Path, item_cache.Cache], str | None]


def _app_bot_login(
    root: Path,
    environ: Mapping[str, str] = os.environ,
    home: Path | None = None,
    login: Callable[[int, Path], str] | None = None,
) -> str | None:
    """#3110: the checkout's App bot login, `<slug>[bot]`, read with the key the session's `shipmill gh`
    uses (GET /app, app_login); None without [agents] app_id, and when that key isn't on this host"""
    app_id = app_id_of(root)
    if app_id is None:
        return None
    key = session_key(app_id, environ, Path.home() if home is None else home)
    if not key.is_file():
        return None
    return (login or app_login(Openssl(), UrllibApi()))(app_id, key)


def _settle_login(environ: Mapping[str, str], home: Path, signer: Signer, api: Api) -> _SettleLogin:
    """Spec 158 section 11 (S-158-34): the --bot-login the cache `_follow` opens is read with: the
    checkout's App bot login (#3110, _app_bot_login), read with the command's own environment,
    home, openssl and REST API (D-208), the App's answer served from the cache's answers as items
    show serves it (`app-login <id>`), so a warm cache asks GitHub nothing; None without the App,
    or when its login can't be read, and the cache's rows of the App's login are then dropped"""

    def login(root: Path, cache: item_cache.Cache) -> str | None:
        stored = item_cache.StoredReads(cache, model.AS_IS)

        def app(app_id: int, key: Path) -> str:
            return stored.kept(f"app-login {app_id}", lambda: app_login(signer, api)(app_id, key))

        try:
            return _app_bot_login(root, environ, home, app)
        except ReleaseError as error:
            print(f"shipmill: the App's bot login is unknown, so the writes drop their rows: {error}", file=sys.stderr)
            return None

    return login


def _write_through(root: Path, login: _SettleLogin) -> WriteThrough | None:
    """Spec 158 section 11: where a `GhCli`'s writes (operate's holds, propose, upgrades, the
    permission notice) name their changes: the checkout's origin repo, each change followed in
    its item cache as an operation's `Done` is (`_follow`); None outside a GitHub checkout"""
    repo = _origin_repo(root) if Git(root).ok("remote", "get-url", "origin") else None
    if repo is None:
        return None

    def apply(changes: Sequence[model.Change], unnamed: Sequence[model.ItemRef]) -> None:
        refs = tuple(dict.fromkeys((*(ref for change in changes for ref in model.changed(change)), *unnamed)))
        _follow(root, "a GitHub write", operations.Done(None, False, False, touched=refs, wrote=tuple(changes)), login)

    return WriteThrough(repo, apply)


def _follow(
    root: Path,
    operation: str,
    done: operations.Done,
    login: _SettleLogin,
    *,
    unlisted: tuple[str, ...] = (),
    texts: tuple[model.ItemRef, ...] = (),
) -> operations.Done:
    """`operations.settle` on the item cache of the clone root is in; then
    S-158-37's listing drops of a hand-run route, unlisted and texts (`item_cache.Cache.unlist`)"""
    folder = item_cache.state_folder(root) if done.touched or done.wrote or unlisted or texts else None
    if folder is None:
        return done
    try:  # #2934: the writes went through, so a cache that fails here is said, never their result
        found: list[str | None] = []

        def bot() -> str | None:
            if not found:
                found.append(login(root, cache))
            return found[0]

        cache = item_cache.Cache(folder, item_cache.NoReads(), login=bot)
        try:
            if cache.mode is not item_cache.Mode.WRITE:
                return done
            settled = operations.settle(done, cache)
            if unlisted or texts:
                cache.unlist(unlisted, texts=texts)
            return settled
        finally:
            cache.close()
    except (ReleaseError, sqlite3.Error, OSError) as error:
        written = ", ".join(str(ref) for ref in done.touched) or ", ".join(unlisted)
        print(
            f"shipmill: {operation} wrote on {written}, but the item cache in {folder} couldn't follow the writes "
            f"({error}); their rows age out by a reader's max_age (S-158-12)",
            file=sys.stderr,
        )
        return done


# S-160-3 (D2): the kinds no session writes that each operation's own route composes, which
# WRITER_BY_OPERATION passes on that route alone; the status comment's is `--status`'s own


def _login_or_none(root: Path) -> str | None:
    """The host's gh login, None when gh can't tell it (D-223's doctor row then checks nothing)"""
    try:
        return host_login(root)
    except ReleaseError:
        return None


def _app_create(
    root: Path,
    args: argparse.Namespace,
    api: Api,
    signer: Signer,
    token: str | None = None,
    browser: Callable[[str], None] | None = None,
    key_dir: Path | None = None,
    install_seconds: float = FLOW_SECONDS,
    out: TextIO | None = None,
    ask: Callable[[str], str] | None = None,
) -> int:
    """Spec 006: discover, plan, create, install. Exit 1 when an installation is still missing"""
    host = token if token is not None else host_token()
    keys = key_dir if key_dir is not None else Path.home() / ".config" / "shipmill"
    stream = out if out is not None else (sys.stderr if args.json else sys.stdout)

    def say(line: str) -> None:
        print(line, file=stream, flush=True)  # S-006-19: each line as it happens, piped or not

    say("looking for the accounts you administer and their repos with .github/shipmill.toml...")
    found = accounts(api, host)
    repos = given_repos(args.repos.split(","), found) if args.repos else gated_repos(api, host, found)
    owner = args.owner
    if owner is None and ask is not None and not args.dry_run and not args.json:
        for line in owner_menu(found, repos):
            say(line)
        owner = pick_owner(found, ask(f"Owner [1-{len(found)}, Enter for {found[0].login}]: "))
    planned = plan(found, repos, owner, args.public, args.name)
    name, note = free_name(api, host, planned, found[0].login, args.name is not None)
    planned = dataclasses.replace(planned, name=name)
    if note is not None:
        say(f"note: {note}")
    record: dict[str, object] = planned.record()
    for line in planned.lines():
        say(line)
    if args.dry_run:
        if args.json:
            print(json.dumps(record, indent=2))
        return 0
    check_key_dir(keys)

    def open_url(url: str) -> None:
        say(f"open {url}")
        if browser is not None:
            browser(url)
        elif not args.no_browser:
            webbrowser.open(url)

    created = convert(create(planned, open_url), api, host, keys)
    say(f"created {created.slug} (App ID {created.app_id}), key in {created.key}")
    targets = planned.installable
    guided = guide(created.app_id, created.key, targets, api, signer, say, open_url, seconds=install_seconds)
    installed = guided.installed
    for line in config_lines(created):
        say(line)
    missing = [r for r in targets if r not in installed]
    for repo in missing:
        say(f"not installed on {repo}; install it at {guided.page}")
    record |= {"app_id": created.app_id, "slug": created.slug, "key": str(created.key), "installed": list(installed)}
    if args.json:
        print(json.dumps(record, indent=2))
    return 1 if missing else 0


def _gate_writes(path: _GhPath, app_key: Path | None) -> _GhPath:
    """`shipmill gh`'s path for a gate's own writes: the key `--app-key` names is the one it
    writes with, as a session of that gate does"""
    if app_key is None:
        return path
    return dataclasses.replace(path, environ={**path.environ, APP_KEY: str(app_key.expanduser())})


def _gate_claims(
    top: Path, repo: str, path: _GhPath, reads_env: Callable[[], Mapping[str, str] | None]
) -> Callable[[], ClaimsHub | None]:
    """The claims of a gate's tick, made at its first use: read as the tick's reads go, and written as
    `shipmill claim` writes them, by a writer made at the first write, so a tick that writes no claim,
    a dry run's included, mints no write token (#2201). None for a repo no identity writes to (D-54)"""

    def made() -> ClaimsHub | None:
        identity = gh_identity_of(top)
        if identity.app_id is None and identity.identity is not WriteAs.HOST:
            return None
        reads = reads_env()
        reader = RepoGh(top, environ=os.environ if reads is None else reads)
        write = functools.partial(
            ForgeWriter, top, repo, "gate", environ=path.environ, home=path.home, reach=path.reach
        )
        return ClaimRefs(repo, reader, write)

    return made


def _gate_progress(top: Path, repo: str, path: _GhPath) -> Callable[[], StatusWriter | None]:
    """Spec 157 (S-157-6): what a gate tick writes a limit end's status comments through, as the App
    where [agents] app_id is set, else the host's login where [agents] identity = "host" (D-14, D-54).
    A repo with neither gives None, and the tick writes no comment. Made at the tick's first status
    write, from the config as its refresh left it"""

    def made() -> StatusWriter | None:
        identity = gh_identity_of(top)
        if identity.app_id is None and identity.identity is not WriteAs.HOST:
            return None
        out = path.writer(top, repo, "gate", environ=path.environ, home=path.home, reach=path.reach)
        return functools.partial(status_comment, top, out)

    return made


def _deprecations(args: argparse.Namespace, reads: deprecations_report.Reads, home: Path, today: dt.date) -> int:
    """Spec 047: which repos rely on each deprecation, or on <id>'s alone. The repos are --repo's
    and --fleet's, with this host's gate jobs' under --host, else the gate jobs' alone. Exit 0
    when none relies, 1 when one does; a repo that can't be read, or none to read, raises (exit 2)"""
    asked = deprecations_report.asked_about(
        None if args.id is None else deprecations.find(deprecations.DeprecationId(args.id))
    )
    named = [RepoName(r) for r in args.repos]
    if args.fleet is not None:
        named += deprecations_report.fleet_repos(args.fleet)
    if args.host or not named:
        named += [RepoName(r) for r in gate_repos(home)]
    found = deprecations_report.report(named, asked, reads)
    sys.stdout.write(found.json() if args.json else found.text(today))
    return found.code


def _refused_or_none(root: Path) -> tuple[refused.Refusal, ...]:
    """S-052-11: the checkout config's refused keys, for the --json of a command that reports a
    config it can't read in its own record (the gate's tick): none then,
    rather than exit 2 before that record prints"""
    try:
        return refused.in_checkout(root)
    except status.CHECK_FAILURES:
        return ()


def _milestones(root: Path, args: argparse.Namespace, github: GitHub | None) -> int:
    """#475, spec 022: the milestone rows of the lanes with milestone = true, read with the
    release's planner at the branch releases land on (the branch the config at origin's
    default branch names, else that default branch), fetched first; without such a lane nothing
    is fetched or read. It never writes GitHub: an overtaken milestone's rename is its row's
    fix. A read the planner fails (a goal, a policy, or GitHub) is printed as the error, and
    exits 0 as a report does; a checkout without a GitHub origin exits 2"""
    git = Git(root)
    if not git.ok("rev-parse", "--show-toplevel"):
        raise ReleaseError(
            f"{root} is not a git checkout; run milestones in a checkout of the repo, or pass --repo PATH"
        )
    top = Path(git.run("rev-parse", "--show-toplevel").strip())
    slug = _origin_repo(top)
    if slug is None:
        raise ReleaseError(f"{top}'s origin isn't a GitHub repo")
    rows: list[status.MilestoneRow] = []
    error = None
    if status.wants_milestones(top):
        checkout = Git(top)
        branch = checkout.landing_branch()  # the branch origin's default config names, else that default (#694, #697)
        # --force, as watch_state.py fetches: a moving major tag (v0) would refuse the fetch otherwise
        checkout.run("fetch", "-q", "--force", "--tags", "origin", f"+refs/heads/{branch}:refs/remotes/origin/{branch}")
        head = checkout.sha(f"refs/remotes/origin/{branch}")
        hub = github or GhCli(top)
        rows, error = status.read_milestones(slug, top, head, hub, _now(args.now), cli_command())
    if args.json:
        record = {
            "milestones": [r.record() for r in rows],
            "error": error,
            "refused": refused.records(refused.in_checkout(top)),  # S-052-11
        }
        print(json.dumps(record, indent=2))
        return 0
    for row in rows:
        print(row.text())
    if error is not None:
        print(f"not read: {error}")
    elif not rows:
        print("no milestone waits or was overtaken")
    return 0


def _downstream_start(root: Path, args: argparse.Namespace, library: Library, api: Api, signer: Signer) -> int:
    """Spec 032: `downstream start`, run by the reusable downstream.yml on the default branch's
    checkout, never the pull request's"""
    if args.pr < 1:
        raise ReleaseError(f"--pr is a pull request's number, got {args.pr}")
    actor: str | None = args.actor
    if actor is not None and not actor.strip():
        raise ReleaseError("--actor names who started the run; omit it on pull_request_target")
    # a person's start is pinned to the head they read (S-032-19); pull_request_target needs none
    pinned = dispatched_sha(args.sha) if actor is not None or args.sha is not None else None
    config = Policy.load(config_path(root)).downstream
    if config is None:
        raise ReleaseError(f"{CONFIG_PATH} has no [downstream] section, so no downstream repository to test")

    def clock() -> dt.datetime:
        return dt.datetime.now(dt.UTC)

    dispatcher = AppDispatcher(config.app_id, args.app_key, signer, api, clock)
    key = key_problem(config.app_id, args.app_key, signer, api, clock)
    try:
        lines = start(config, library, dispatcher, key, args.pr, actor, _doctor_repo(root), clock, pinned)
    except HeadMoved as exc:
        print(f"shipmill: {exc}", file=sys.stderr)
        return 1
    for line in lines:
        print(line)
    return 0


def _downstream_collect(root: Path, args: argparse.Namespace, library: Library, api: Api, signer: Signer) -> int:
    """Spec 032: `downstream collect`, run by the reusable downstream.yml on the default
    branch's checkout once start has dispatched the downstream runs"""
    if args.pr < 1:
        raise ReleaseError(f"--pr is a pull request's number, got {args.pr}")
    config = Policy.load(config_path(root)).downstream
    if config is None:
        raise ReleaseError(f"{CONFIG_PATH} has no [downstream] section, so no downstream run to collect")

    def clock() -> dt.datetime:
        return dt.datetime.now(dt.UTC)

    runs = AppRuns(config.app_id, args.app_key, signer, api, clock)
    for line in collect(config, library, runs, args.pr, args.head, clock, time.sleep):
        print(line, flush=True)
    return 0


def _doctor_repo(root: Path) -> str | None:
    """The repo doctor reads the plugin's installs for: the origin's, or None without a GitHub
    origin, which doctor's remote check reports"""
    return _known_origin(root)


def _known_origin(root: Path) -> str | None:
    """The checkout's GitHub origin as owner/name, or None without an origin remote or one on
    GitHub"""
    try:
        return _origin_repo(root)
    except ReleaseError:  # no origin remote
        return None


def _land_app(
    root: Path, policy: Policy, key: Path, environ: Mapping[str, str], api: Api | None, signer: Signer | None
) -> AppPush:
    """`land --app-key`: the App's token for the protected branches' pushes (spec 054). The App
    is [release] app_id, else [agents] app_id (spec 172), and the repository the one the Actions
    job runs for, else origin's"""
    app_id = policy.land_app_id
    if app_id is None:  # S-054-4
        raise ReleaseError(
            f"--app-key names an App's key, but {CONFIG_PATH} sets no [release] app_id and no [agents] app_id;"
            f" set one there, or drop --app-key; nothing was pushed"
        )
    repo = environ.get("GITHUB_REPOSITORY") or _origin_repo(root)
    if not repo:
        raise ReleaseError(
            f"land --app-key can't tell the repository: no GITHUB_REPOSITORY and {root} has no GitHub origin;"
            " nothing was pushed"
        )
    return mint_land(app_id, repo, key.expanduser(), dt.datetime.now(dt.UTC), signer or Openssl(), api or UrllibApi())


PROPOSAL_TOKEN = "SHIPMILL_PROPOSAL_TOKEN"  # opens the deploy proposals (#1371)
# starts every deploy and rollback (#2276); its own name, so an operate.yml that mints the
# token without actions: write never hands operate one it can't dispatch with
DISPATCH_TOKEN = "SHIPMILL_DISPATCH_TOKEN"


def _app_gh(root: Path, environ: Mapping[str, str], changelog: str, name: str, home: Path) -> GitHub | None:
    """operate's writes as the App: gh with operate.yml's App token, from the env var name
    (PROPOSAL_TOKEN or DISPATCH_TOKEN), in GH_TOKEN; None when it is unset or empty, so the
    workflow token makes them"""
    token = environ.get(name, "")
    if not token:
        return None
    through = _write_through(root, _settle_login(environ, home, Openssl(), UrllibApi()))
    return GhCli(root, changelog=changelog, env=as_app(environ, token), through=through)


def _origin_repo(root: Path, git_env: Mapping[str, str] | None = None) -> str | None:
    """The checkout's GitHub origin as owner/name, or None outside a GitHub checkout; git_env
    is the environment git runs with over this process's (D-208)"""
    if not (root / ".git").exists():
        return None
    url = _git(root, git_env).run("remote", "get-url", "origin").strip()
    found = re.search(r"github\.com[:/]([^/]+/[^/]+?)(?:\.git)?/?$", url)
    return found.group(1) if found else None


def _git(root: Path, env: Mapping[str, str] | None = None) -> Git:
    """Git at root, running with env over this process's environment; None or empty adds none,
    so git runs as Git(root) does (D-208)"""
    git = Git(root)
    git.env.update(env or {})
    return git


def _app_install(
    root: Path,
    args: argparse.Namespace,
    api: Api,
    signer: Signer,
    browser: Callable[[str], None] | None = None,
    out: TextIO | None = None,
    clock: Callable[[], dt.datetime] = lambda: dt.datetime.now(dt.UTC),
    sleep: Callable[[float], None] = time.sleep,
    seconds: float = WAIT_SECONDS,
) -> int:
    """Spec 007: guide installing the App on the repos; exit 1 when one is still missing"""
    stream = out if out is not None else (sys.stderr if args.json else sys.stdout)

    def say(line: str) -> None:
        print(line, file=stream, flush=True)  # S-007-7

    repos: list[str] = list(args.repos)
    if not repos:
        origin = _origin_repo(root)
        if origin is None:
            raise ReleaseError(f"{root} is not a GitHub checkout; name the repos, such as owner/name")
        repos = [origin]
    app_id: int | None = args.app_id
    if app_id is None:
        app_id = AgentsConfig.load(root).app_id if (root / CONFIG_PATH).is_file() else None
    if app_id is None:
        raise ReleaseError("no [agents] app_id in this checkout's config; pass --app-id")
    key = check_key(args.app_key if args.app_key is not None else default_key(app_id, Path.home()))
    if args.check:
        return _app_install_check(root, args, app_id, key, repos, api, signer, clock)

    def browse(url: str) -> None:
        if browser is not None:
            browser(url)
        elif not args.no_browser:
            webbrowser.open(url)

    guided = guide(app_id, key, repos, api, signer, say, browse, clock, sleep, seconds)
    missing = [r for r in repos if r not in guided.installed]
    for repo in missing:
        say(f"not installed on {repo}; install it at {guided.page}")
    if args.json:  # S-052-11
        record = guided.record(app_id, repos) | {"refused": refused.records(refused.in_checkout(root))}
        print(json.dumps(record, indent=2))
    return 1 if missing else 0


def _app_install_check(
    root: Path,
    args: argparse.Namespace,
    app_id: int,
    key: Path,
    repos: Sequence[str],
    api: Api,
    signer: Signer,
    clock: Callable[[], dt.datetime],
) -> int:
    """S-082-8: whether the App's token, minted for the one repo, reads it; no page, no wait.
    Its line goes where app-install's lines go (S-007-7): stdout, or stderr under --json, whose
    object is then stdout's. Exit 1 when it can't"""
    if len(repos) != 1:
        raise ReleaseError(f"app-install --check checks one repo, got {len(repos)}: {' '.join(repos)}")
    checked = app_install_check(app_id, key, repos[0], api, signer, clock)
    print(checked.line(), file=sys.stderr if args.json else sys.stdout, flush=True)
    if args.json:
        print(json.dumps(checked.record() | {"refused": refused.records(refused.in_checkout(root))}, indent=2))
    return 0 if checked.reads else 1


def _login_app_id(root: Path, command: str) -> int:
    """The App app-login and app-logout act for, `[agents] app_id`; exit 2 without it"""
    app_id = app_id_of(root)
    if app_id is None:
        raise ReleaseError(f"{command} needs [agents] app_id in {root / CONFIG_PATH}: it names the App you authorize")
    return app_id


def _user_login(
    root: Path,
    args: argparse.Namespace,
    api: Api,
    web: Web,
    signer: Signer,
    environ: Mapping[str, str],
    home: Path,
    clock: Callable[[], dt.datetime] = lambda: dt.datetime.now(dt.UTC),
    sleep: Callable[[float], None] = time.sleep,
) -> int:
    """S-051-5: the device flow's code on stderr, the stored login on stdout; no token reaches either"""
    app_id = _login_app_id(root, "app-login")
    key = args.app_key if args.app_key is not None else session_key(app_id, environ, home)

    def say(line: str) -> None:
        print(line, file=sys.stderr, flush=True)

    login, path = store_login(app_id, key, home, api, web, signer, say, clock, sleep)
    print(f"stored the user access token of `@{login}` for the App {app_id} in {path}")
    return 0


def _user_logout(root: Path, args: argparse.Namespace, web: Web, environ: Mapping[str, str], home: Path) -> int:
    """S-051-6: exit 0 once the token is deleted and revoked, 1 when deleted but not revoked"""
    app_id = _login_app_id(root, "app-logout")
    login = UserLogin.given(args.login)

    def say(line: str) -> None:
        print(line, file=sys.stderr, flush=True)

    if not remove_login(app_id, login, home, web, environ, say):
        return 1
    print(f"deleted and revoked the user access token of `@{login}` for the App {app_id}")
    return 0


def _merge_checks(root: Path, args: argparse.Namespace, reader: RulesReader | None) -> int:
    """Spec 080: the required checks on the default branch and what each proves, judged at
    --land or the configured [autonomy] land, never the hold's; exit 0 whatever the reading says,
    2 for a --land that isn't a level or a config that doesn't load. Reads no [agents] key"""
    level = None if args.land is None else merge_checks.land_level(args.land)
    policy = Policy.load(config_path(root))
    land = level or policy.autonomy.configured(Stage(StageKind.LAND))
    found = merge_checks.report(root, _known_origin(root), policy.branch, land, reader)
    if args.json:
        print(json.dumps(found.record(), indent=2))
        return 0
    for verdict, detail in found.lines():
        print(f"{verdict} {merge_checks.ROW}: {detail}")
    return 0


def _review(root: Path, args: argparse.Namespace) -> int:
    if args.review_command == "check":
        problems = review.check(root)
        for problem in problems:
            print(problem)
        return 1 if problems else 0
    if args.review_command != "show":
        file = review.review_file(root, args.dir)
        if args.review_command == "add-rule":
            edited = review.add_rule(root, file, LineText(args.text))
        elif args.review_command == "protect":
            edited = review.protect(root, file, review.Glob(args.glob), LineText(args.why))
        elif args.review_command == "set-cap":
            edited = review.set_cap(root, file, args.cap)
        else:
            edited = review.retire(root, file, args.target)
        print(edited.text)  # the line written, or removed
        return 0
    rubric = review.show(root, args.path)
    sys.stdout.write(json.dumps(rubric.to_json(), indent=2) + "\n" if args.json else rubric.render())
    return 0


def _every(text: str) -> Every:
    """S-103-9: `shipmill gate --every`, whole minutes within 5..1440"""
    if not re.fullmatch(r"[0-9]+", text):
        raise argparse.ArgumentTypeError(f"whole minutes, {EVERY_MIN}..{EVERY_MAX}; got {text!r}")
    try:
        return Every(int(text))
    except ValueError as exc:
        raise argparse.ArgumentTypeError(str(exc)) from None


PLAIN_SLUG = re.compile(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+")


def _queue_dropped(argv: Sequence[str], git_env: Mapping[str, str] | None = None) -> str | None:
    """S-161-17, D-205: `queue`'s refusal, naming the gate's own listing; None when the command
    is another. Read from argv, as `queue` is no command the parser lists. The repo is the slug
    given after `queue`, else the --repo checkout's GitHub origin (#3086 N-2, one local git
    read, no GitHub read), else `owner/name`"""
    rest, checkout = list(argv), "."
    while rest and rest[0].startswith("--repo"):  # the one option before a command
        _, joined, value = rest[0].partition("=")
        if joined:  # --repo=PATH
            checkout, rest = value, rest[1:]
        else:  # --repo PATH
            checkout, rest = (rest[1] if len(rest) > 1 else checkout), rest[2:]
    if not rest or rest[0] != "queue":
        return None
    repo = next((word for word in rest[1:] if PLAIN_SLUG.fullmatch(word)), None)
    if repo is None:
        try:
            repo = _origin_repo(Path(checkout).resolve(), git_env)
        except ReleaseError:  # no origin remote: the placeholder names what to give
            repo = None
    if repo is None or not PLAIN_SLUG.fullmatch(repo):  # an origin URL's text reaches no message as is
        repo = "owner/name"
    return f"queue is dropped (spec 161): run `{cli_command()} gate {repo} --dry-run --walk`, the gate's own listing"


def _upgrade(root: Path, args: argparse.Namespace, github: GitHub) -> int:
    """List the pending upgrades, apply one (its edit in the checkout, nothing committed), or
    propose them as issues; the list and the proposals leave out a declined upgrade"""
    if args.apply is not None:
        applied = apply(root, find(UpgradeId(args.apply)))
        upgrade = applied.upgrade
        if args.json:
            record = {
                "id": str(upgrade.id),
                "config": CONFIG_PATH.as_posix(),
                "line": "\n".join(applied.lines) if applied.added else None,
                "lines": list(applied.lines) if applied.added else [],
                "into": upgrade.target,  # the table the lines went in
                "removed": upgrade.removes,
                "dropped": upgrade.table if upgrade.drops else None,
                "removed_lines": list(applied.removed),  # as the file wrote them
                "created": [p.as_posix() for p in applied.created],
                "kept": [p.as_posix() for p in applied.kept],
                "refused": refused.records(refused.in_checkout(root)),  # S-052-11: as the edit leaves the config
            }
            print(json.dumps(record, indent=2))
            return 0
        if upgrade.drops:
            print(f"removed [{upgrade.table}] from {CONFIG_PATH}, these lines:")
            for line in applied.removed:
                print(f"  {line}")
        elif upgrade.removes is not None:
            print(f"removed {upgrade.removes} from [{upgrade.table}] in {CONFIG_PATH}")
        if applied.added:
            for line in applied.lines:
                print(f"added {line} to [{upgrade.target}] in {CONFIG_PATH}")
        elif upgrade.key is None or upgrade.drops:  # a delete-only edit says so
            print(f"added no line to {CONFIG_PATH}")
        for path in applied.created:
            print(f"wrote {path.as_posix()}")
        for path in applied.kept:
            print(f"kept {path.as_posix()}: it already exists")
        print("next: review the diff, commit it on a branch, and open a pull request")
        return 0
    raw = read_config(config_path(root))
    if args.propose:
        autonomy = Table(raw, str(CONFIG_PATH)).table("autonomy", optional=True)
        level = AutonomyPolicy.parse(autonomy).upgrade
        fix = f"grant `issues: write` to the job in {CALLER} that calls shipmill's land.yml"
        done = propose_upgrades(raw, level, github, fix)
        if args.json:
            records = [{"id": str(d.id), "issue": d.issue, "outcome": str(d.outcome)} for d in done]
            print(json.dumps(records, indent=2))
            return 0
        for d in done:
            print(f"{d.outcome} #{d.issue}: {d.id}")
        if level is Autonomy.OBSERVE:
            print("upgrade autonomy is observe: no upgrade issue opened or updated")
        elif not done:
            print("no pending upgrades")
        return 0
    # GitHub is read only when an upgrade is pending, to leave out the declined ones
    found = offers(raw, github.labelled_issues(UPGRADE_LABEL)) if pending(raw) else ()
    if args.json:
        print(json.dumps([o.upgrade.record(raw) | {"issue": o.issue} for o in found], indent=2))
        return 0
    if not found:
        print("no pending upgrades")
    for offer in found:
        upgrade = offer.upgrade
        print(f"{upgrade.id} (shipmill {upgrade.version}): {upgrade.changes}")
        if upgrade.drops:
            print(f"  removes: [{upgrade.table}], the whole table")
        elif upgrade.removes is not None:
            print(f"  removes: [{upgrade.table}] {upgrade.removes}")
        if upgrade.adds(raw):
            for line in upgrade.lines(raw):
                print(f"  adds: [{upgrade.target}] {line}")
        elif upgrade.key is None or upgrade.drops:
            print("  adds: nothing")
        print(f"  off: {upgrade.off}")
        if offer.issue is not None:
            print(f"  proposed: #{offer.issue}")
        print(f"  apply: `{cli_command()} upgrade --apply {upgrade.id}`")
    return 0


def _home_of(root: Path, args: argparse.Namespace, reach: HomeReach) -> Callable[[], Inherited] | None:
    """Spec 071: in a component ([product] home), without --local, what reads its product's
    direction when called; None elsewhere, so a repo in no product, and the home itself, read
    only their own direction, as before (S-071-8)"""
    if args.local:
        return None
    config = ProductConfig.load(root)
    home = None if config is None else config.home
    if home is None:
        return None

    def read() -> Inherited:
        git = Git(root)
        top = Path(git.run("rev-parse", "--show-toplevel").strip()) if git.ok("rev-parse", "--show-toplevel") else root
        return inherited(root, home, _known_origin(top), reach, dt.datetime.now(dt.UTC))

    return read


def _product(root: Path, args: argparse.Namespace, reach: HomeReach) -> int:
    """Spec 024: check exits 1 naming each broken rule, and the edits refuse a broken direction.
    Spec 071: in a component, check reads its product's direction for its serves lines' ids, and
    exits 2, printing nothing, when it can't be read"""
    if args.product == "check":
        at = None if args.ref is None else GitRef.resolve(root, args.ref)  # S-034-1: an unknown ref exits 2
        problems = check_product(root, at, _home_of(root, args, reach))
        for problem in problems:
            print(problem)
        if problems:
            return 1
        direction = read_product(root, at)
        where = "" if at is None else f" at {at}"
        print(f"{DIRECTION}{where}: well formed, {len(direction.all_items())} items")
        return 0
    if args.product in ("add", "edit", "retire"):
        if args.product == "add":
            edited = product.add(root, Section.named(args.section), LineText(args.text))
        elif args.product == "edit":
            edited = product.edit(root, ItemId.parse(args.id), LineText(args.text))
        else:
            edited = product.retire(root, ItemId.parse(args.id))
        print(edited.text)  # the line written, or removed
        return 0
    if args.product == "measure":
        goal = ItemId.parse(args.id)
        written = None if args.clear else Measure.parse(str(LineText(args.measure)))
        measured = product.measure(root, goal, written)
        print(f"{goal} has no measure line; nothing written" if measured is None else measured.text)
        return 0
    if args.product == "goal":  # S-105-6
        horizon = Horizon.parse(str(LineText(args.by)))
        print(product.goal(root, ItemId.parse(args.id), LineText(args.check), horizon).text)
        return 0
    if args.product == "held":  # S-105-7
        threshold, source = LineText(args.threshold), LineText(args.source)
        print(product.held(root, ItemId.parse(args.id), threshold, source).text)
        return 0
    if args.product in ("met", "drop"):  # S-106-2: the maintainer's record that a goal ended
        today = dt.datetime.now(dt.UTC).date()
        on = today if getattr(args, "on", None) is None else product.end_day(args.on)
        reason = str(LineText(args.reason)) if args.product == "drop" else None
        print(product.end(root, ItemId.parse(args.id), GoalEnd(on, reason)).text)
        return 0
    goal = ItemId.parse(args.id)  # serves, the last of them
    serving = None if args.clear else Serves.of(args.goals)
    served = product.serves(root, goal, serving)
    print(f"{goal} has no serves line; nothing written" if served is None else served.text)
    return 0


def _job_key(given: Path | None) -> Path | None:
    """S-100-9: the key file --anthropic-api-key names, made absolute, for the job's arguments,
    once the gate's own read_key passes it: a file the gate would refuse is TokenRefused, exit 2,
    before anything is written. The key read stays here; only the path goes into the job"""
    if given is None:
        return None
    source = key_source(given)
    read_key(source)
    return source.path


def _job_app_key(given: Path | None) -> Path | None:
    """The App key --app-key names, made absolute for the job's arguments, a symlink kept (#2560)"""
    return None if given is None else absolute(given)


def _launchd(root: Path, args: argparse.Namespace) -> int:
    home = Path.home()
    if args.remove:
        removed = remove(args.slug, home)
        print(f"removed {removed}" if removed else f"no launchd job for {args.slug}")
        return 0
    if args.anthropic_api_key is not None and not args.sandbox:  # S-100-22, D-144: before the key is read
        named = key_source(args.anthropic_api_key).path
        fix = f"run shipmill launchd {args.slug} {SANDBOX_FLAG} {KEY_FLAG} {named}"
        raise ReleaseError(f"{KEY_FLAG} needs {SANDBOX_FLAG}: {NEEDS_SANDBOX}; fix: {fix}", fix)
    api_key = _job_key(args.anthropic_api_key)  # the parser refused it with --claude-token (S-100-7)
    if args.sandbox:  # #2082: stderr only, never written into the job or --print's plist
        print(SANDBOX_EXPERIMENTAL, file=sys.stderr)
    git = Git(root)
    check_checkout(git, args.slug)
    key = _job_app_key(args.app_key)
    token: Path | None = None if args.claude_token is None else token_source(args.claude_token, home).path
    path = os.environ.get("PATH", "")
    job = build(  # S-138-15: args.every is accepted and ignored
        args.slug,
        root,
        args.tool,
        args.claude_arg,
        home,
        path,
        app_key=key,
        claude_token=token,
        sandbox=args.sandbox,
        check_minutes=args.interval,
        anthropic_api_key=api_key,
    )
    if args.print:
        sys.stdout.write(job.document.decode())
        return 0
    refresh(git)  # a dedicated checkout, at the default branch's head; strict: one on a branch is refused
    agents = AgentsConfig.load(root)  # the job would fail on every run without it
    if key is not None:  # as would a key for no App, or one the gate refuses
        if agents.app_id is None:
            raise ReleaseError(f"--app-key names an App's key, but [agents] in {CONFIG_PATH} sets no app_id")
        check_key(key)
    if token is not None:  # S-035-9: a token file the gate would refuse fails every tick
        read_token(TokenSource(token, named=True))
    install(job)
    print(
        f"installed {job.plist}: a pre-check every {args.interval} min, the change check on the tick that"
        f" sees a move, log {job.log}"
    )
    print(f"prompt: {agents.prompt}")
    return 0


def knows(words: Sequence[str]) -> bool:
    """Whether the old parser has the command or the group words name (spec 169 section 2), or a script's
    module still holds some of its commands, as `script chains` its writes (spec 171)"""
    if len(words) == 2 and words[1] in script_commands.MOVED.get(words[0], {}):
        return True
    node = _parser()
    for word in words:
        named = [action.choices for action in node._actions if isinstance(action, argparse._SubParsersAction)]
        if not named or word not in named[0]:
            return False
        node = named[0][word]
    return True


def run(argv: Sequence[str] | None = None) -> None:
    """argv, else the process's arguments: a moved command run by `commands.entry`, any other by
    `main` (S-166-2, S-169-1). The console script comes here for a command that hasn't moved, and
    `python -m shipmill` for every one"""
    try:
        code = entry.route(sys.argv[1:] if argv is None else argv, main, knows)
    except LeakRefused as exc:  # spec 081: the refusal block names its own command
        print(exc, file=sys.stderr)
        code = 2
    except operations.Refused as exc:  # spec 143: each refusal's line starts with its code
        for line in exc.lines():
            print(f"shipmill: {line}", file=sys.stderr)
        code = 2
    except RulesFailed as exc:  # #3114: as the triage read's fail wrote it when the rules lived there
        print(f"error: {exc}", file=sys.stderr)
        code = 2
    except ReleaseError as exc:
        print(f"shipmill: {exc}", file=sys.stderr)
        code = 2
    sys.exit(code)
