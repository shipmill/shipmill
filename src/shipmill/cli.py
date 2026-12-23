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
  decide          the decision policy (spec 030): levels prints every zone with its level, its floor,
                  and where the level comes from (default, config, autonomy, or fixed), from the working
                  tree's config or --ref's; classify prints the zones code detects for --pr N or --files
                  PATH..., each with its level and reason, the strictest level, and the D-n candidates,
                  the levels read at --ref (default origin/HEAD), never from the change; record prints
                  each area a failed release touched, RAISED or CLEARED, with the clean releases since
                  (spec 083); --json for each
  autonomy        every stage's [autonomy] level (spec 040): triage, fix, land, release, each deploy
                  environment, rollback, intake, and upgrade, each configured, under the shipmill-hold
                  stop switch, and its source (default, config, prompt, or hold), from the config at --ref
                  (default origin/HEAD); --json for one JSON object with the open hold issues
  window          read-only: the land window, [land.window] (spec 056), from the config at --ref (default
                  origin/HEAD): open or closed now, opens or closes next, the held, bypass, and queued
                  labels, the spacing, last_held_merge (the newest merge into the default branch of a
                  held pull request, read from GitHub) and next_merge; configured: false without the
                  section; --json for one JSON object
  review          REVIEW.md, the review rubric (spec 024): check exits 1 naming the file, line, and rule
                  a structured section breaks; show prints the rubric for the files given with --path,
                  the root's and their directories' merged, as Markdown or --json; add-rule, protect,
                  set-cap, and retire edit one line (--dir DIR: DIR/REVIEW.md) and print it
  status          say whether the factory works or is stuck: a verdict, then a short summary with
                  a line per reason and a direct link per item, this host's machinery summed up
                  on one factory line; --rows for github-ship-watch's table, --json for its JSON
                  lines and an AUTONOMY line with every stage's level
  history         read-only: what the gate did, one line per tick from its journal, with the
                  end of each session it launched, and each host pause that holds it, from the
                  host's pause journal; --since today|<N>h|<N>d|DATE|TIME (default today), --json
                  for one object, --fleet for every gate job on this host (spec 113);
                  --chart FILE writes the same journals as an SVG of the gate's load: lanes up to
                  2 days, a row per gate with --fleet, a heatmap beyond (spec 115); --until WHEN
                  ends the window (default now), and --waits prints each ready item's wait for
                  its session (count, p50, p90, max, by source, one line each) and the sessions
                  running at once (peak, time at each count) instead (spec 136); --follow then
                  prints each tick and session end the journals gain, each once, until SIGINT or
                  SIGTERM; every time is UTC, the chart's alone the host's local zone (spec 138)
  factory         read-only: this host's machinery for the repo, one line per check (gate,
                  sessions, github app, shipmill, checkout, worktrees), each run on its own;
                  --json for one JSON object (spec 044)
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
  states          read-only: how often each triage state was handed and read over --since <N>d|<N>h
                  (default 30d, the journals' retention), one row per triage state and tier 6 kind,
                  from each gate's ticks.jsonl and sessions.jsonl on this host (spec 129); the repos
                  as deprecations reaches them, one with no gate state directory here listed under
                  "no records on this host"
  upgrade         list the config upgrades this repo hasn't decided or declined (spec 014); --apply <id>
                  makes one's edit in the checkout and commits nothing; --propose opens or updates
                  one shipmill-upgrade issue per pending upgrade, as land.yml runs it after a release
  roles           print who receives each step an agent can't do (spec 036): [agents.roles] resolved,
                  maintainer first (its listed users and teams, else in a gate session its
                  SHIPMILL_MAINTAINER, else the host's gh login), a role
                  nobody fills marked fallback with the maintainer's; --json for one JSON object,
                  --flags for triage_state.py's --role arguments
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
                  `script specs check`, `script chains link ...` (spec 148)
  claim           claim an issue or pull request for a session, as a ref on GitHub whose lease lapses by
                  itself (spec 102): `claim <N>` takes, takes over, or renews it for [agents] claim_minutes
                  (or --minutes) as --holder, else $SHIPMILL_CLAIM_HOLDER, else a new id, and exits 1
                  naming the holder of another live claim; --release ends the holder's claim; --list
                  prints the live and unreadable claims (--json for a list); writes as gh does
  usage           read-only: each Claude usage window's percent used, from `claude -p "/usage"`, and
                  whether a session may dispatch several agents at once: fanout no once a window
                  is at [agents] fanout_usage or above, yes without the key or with no window read
                  (spec 157); --json for one JSON object; exits 2 when claude isn't on PATH
  app-create      create the gate's GitHub App in one click: owner and visibility planned from the
                  repos holding .github/shipmill.toml, the key saved with mode 0600
  app-install     guide installing the App on more repos: the App's Install App page and what to pick
  app-login       let the App write as you (spec 051): GitHub's device flow for [agents] app_id's App,
                  your user access token and refresh token stored in
                  ~/.config/shipmill/user-<app_id>-<login>.json with mode 0600; prints the login
  app-logout      delete a login's stored user token and revoke it (with SHIPMILL_APP_CLIENT_SECRET
                  set), else say where to revoke the App in GitHub's settings; exit 1 unrevoked
  product         read the product's direction, docs/product.md (spec 024): check its grammar, show it
                  or one section (--section, --json), list its ids; add, edit, and retire an item,
                  printing its line, an added one with an id its history never held; write,
                  replace, or clear a goal's measure line (measure, spec 027); plans prints the goals'
                  plan rows (spec 112)
  goals           read the goals' report (spec 112); the list of goals, the product's included for a
                  component, is `product show --section goals`
  goal-plan       relay the maintainer's answer to a goal's plan issue (spec 107); not a release's plan
                  (`plan`) nor the plan rows (`product plans`)
  spec            open a spec's pull request (spec 053): `spec open docs/specs/NNN-<slug>.md --issue N`
                  checks first (the path, specs.py check, status approved, #N an open issue, no
                  spec/NNN-<slug> on origin, the App as gh reads it) and writes nothing on a failure;
                  then pushes spec/NNN-<slug> from origin's default branch with one commit of the
                  spec and each --with PATH, opens the pull request whose body starts "Spec for #N"
                  (then --body-file's text), comments the feature verdict holding #N on it, and
                  prints its URL; it never files the feature issue
  revert          back out the merges that turned the default branch red (spec 079): `revert open
                  <PR>... --run <URL>` checks first ([autonomy] revert propose or act, the App, --run
                  a failed check of the default head, each pull request merged by the App's bot and in
                  no tag, no open Repairs: line naming the run, the reverts apply) and writes nothing on
                  a failure; then pushes revert/<N>-<sha7>, opens its pull request labelled revert,
                  reopens each issue a reverted pull request closed, and prints the URL and each issue
  evals           the agents' eval suite, evals/ (spec 025): check exits 1 naming each case and the
                  rule it breaks, without a model; a repository with no case under evals/ passes;
                  check --gate also exits 1 while the suite is short of 8 verdict, 4 decision,
                  4 finding, and 4 fix cases, the counts the gate turns on at; compare judges
                  a pull request's run against the default branch's (D-37); explain prints a
                  Markdown section with one entry per case that did not pass, each failed run's
                  error, failed graders, turns, cost, last message, and a harness or agent
                  verdict, read from the run's own files with no model call (D-72)
  downstream      the downstream repositories' tests on a pull request (spec 032): start writes a
                  check per [downstream] repository on the head and dispatches each one's workflow
                  as the App; a fork's pull request waits for a person's workflow_dispatch,
                  pinned with --sha to the head they read; collect finds each run by its
                  shipmill-id and concludes its check

Exit codes: 0 done (a plan may skip); 1 doctor found a failure, status found a row that needs
action, factory found a problem or a check that failed to run, app-create or app-install left
a repo without the App, app-logout deleted a token it couldn't revoke, deprecations found a
repo relying on a deprecation, product check found a
broken rule, review check found a malformed REVIEW.md, evals check found a malformed case (or,
with --gate, a suite short of the gate's counts), evals compare found a regression or a run
stopped at its budget, or downstream start's --sha is no longer the pull request's head; 2 bad
input or a refused state, such as an edit of a file its check refuses, a malformed
evals/cases.toml, a missing or malformed aggregate-result.json (compare and explain), or a
repo deprecations can't
read.
"""

import argparse
import contextlib
import dataclasses
import datetime as dt
import functools
import hashlib
import importlib
import importlib.metadata
import json
import os
import re
import shlex
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
import uuid
import webbrowser
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from fractions import Fraction
from functools import partial
from pathlib import Path, PurePosixPath
from typing import Any, TextIO

from shipmill import (
    agent_as_person,
    answer,
    area_record,
    asking,
    cli_command,
    decide,
    decision_label,
    decision_note,
    decision_veto,
    deprecations,
    deprecations_report,
    earned,
    evals,
    factory,
    fragments,
    gh_call,
    history_chart,
    item_cache,
    item_list,
    items_show,
    land_window,
    link,
    marker_render,
    merge_checks,
    model,
    moves,
    operations,
    plugin_clean,
    present,
    product,
    refused,
    requires,
    revert,
    review,
    review_history,
    review_marks,
    review_record,
    roles,
    script_commands,
    spec_open,
    state_counts,
    status,
)
from shipmill import claims as claims_mod
from shipmill import history as history_mod
from shipmill import pool as pool_mod
from shipmill import pr_open as pr_open_mod
from shipmill import progress as progress_mod
from shipmill import readings as readings_mod
from shipmill import verify as verifying
from shipmill import wait as wait_mod
from shipmill.agents import (
    CACHE_DAYS,
    AgentsConfig,
    Author,
    GhIdentity,
    MergeMethod,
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
    NotInstalled,
    Openssl,
    Signer,
    UrllibApi,
    app_check,
    app_login,
    app_token,
    availability,
    bot_id,
    cache_outside,
    cached_read_token,
    check_key,
    contents,
    credential,
    default_key,
    is_plain_repo,
    mint_read,
    prepare_session,
    product_cache,
    product_token,
    read_cache,
    require_key,
    resolve_gh,
    save_product_token,
    session_key,
    with_home,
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
from shipmill.app_gh import (
    DECIDED_IN,
    ISSUE_CREATE,
    NO_PAIRS,
    PR_CREATE,
    STATUS_PAIRS,
    BodyRead,
    ComposedPairs,
    GhCapture,
    GhFeed,
    GhProbe,
    GhRunner,
    GhTee,
    Merge,
    MergeReader,
    MergeReads,
    StatusWrite,
    as_app,
    as_host,
    as_person,
    body_edit,
    body_reader,
    bundled_repo_flag,
    capture_gh,
    created_body,
    creates_issue,
    decided_in,
    edited_args,
    feed_gh,
    has_agents,
    hold_malformed_markers,
    hold_method,
    hold_record_by_operation,
    hold_relay_by_operation,
    hold_short_head,
    hold_wait_by_operation,
    hold_writer_by_operation,
    is_read,
    label_edit,
    marked_args,
    merge_flags,
    merge_of,
    named_method,
    named_repo,
    origin_args,
    person_args,
    probe_gh,
    probe_through,
    product_refusal,
    pull_url,
    read_refusal,
    repo_value,
    route_write,
    run_gh,
    run_routed,
    sent_texts,
    status_args,
    status_body,
    status_comments,
    status_login,
    status_write,
    stdin_bytes,
    tee_gh,
    with_body,
    without_author_email,
    write_command,
    write_repo,
)
from shipmill.app_install import WAIT_SECONDS, guide
from shipmill.app_install import check as app_install_check
from shipmill.app_login import AsApp, UrllibWeb, UserLogin, Web, Writer, decider_token, remove_login, store_login
from shipmill.autonomy import HOLD_LABEL, Autonomy, AutonomyPolicy, EnvironmentName, Hold, Stage, StageKind
from shipmill.bundle import skills_dir
from shipmill.claims import (
    CLAIM_MINUTES,
    HOLDER_ENV,
    MINUTES_MAX,
    MINUTES_MIN,
    Claim,
    ClaimNumber,
    ClaimsHub,
    Holder,
    SplitHub,
    Until,
)
from shipmill.classify import (
    DEFAULT_REF,
    Base,
    Classification,
    Pulls,
    RepoPath,
    classify_change,
    classify_paths,
    policy_at,
)
from shipmill.claude_auth import ClaudeAuth, EnvAuthRunner, preflight_auth, run_auth_in
from shipmill.claude_pause import Fanout, pauses_dir, usage_probe, usage_text, usage_windows
from shipmill.claude_token import FLAG as TOKEN_FLAG
from shipmill.claude_token import HOST as TOKEN_FS
from shipmill.claude_token import (
    KEY_FLAG,
    Credential,
    KeySource,
    Token,
    TokenFs,
    TokenSource,
    absolute,
    inspect,
    read_key,
    read_token,
)
from shipmill.commands import entry
from shipmill.config import CONFIG_PATH, Table, config_path
from shipmill.config import read as read_config
from shipmill.credit import (
    ORIGIN_METHODS,
    Account,
    CreditReader,
    CreditReads,
    Named,
    Provenance,
    Pull,
    closed_by,
    credited_body,
    deciders,
    default_body,
    issue_deciders,
    merge_origin,
    opened_by,
    with_origin,
    with_parents,
    without_origin,
)
from shipmill.decision_label import hold_label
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
from shipmill.domain import author as author_rules
from shipmill.domain import graph_filter
from shipmill.domain.grammar import RepoName
from shipmill.domain.graph_filter import ItemGraphFilter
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
from shipmill.forge import permission as forge_permission
from shipmill.gate import (
    NEEDS_SANDBOX,
    PRUNE,
    TICK,
    ClaudeCli,
    Decision,
    Every,
    Sandboxer,
    StateRead,
    StateRunner,
    Upgrader,
    check_checkout,
    failing,
    gate,
    gate_precheck,
    head_config,
    host_login,
    job_credential,
    load_prune,
    load_tick,
    pr_gate_verdicts,
    pruner,
    refresh,
    run_command,
    run_state,
    sandbox_for,
    state_dir,
    state_failed,
    stop_group,
    tick_hold,
    tick_lines,
    tick_record,
    tick_state,
    unsandboxed,
    watch_command,
)
from shipmill.github import (
    UPGRADE_LABEL,
    GhCli,
    GitHub,
    PullChange,
    WriteThrough,
    comment_edited,
    commented,
    find_gh,
    write_answer,
)
from shipmill.github_auth import github_auth
from shipmill.github_budget import (
    HOST,
    Bucket,
    Clock,
    Ledger,
    Priority,
    admit,
    ledger_dir,
    priority_of,
    write_shim,
)
from shipmill.github_budget import SHIMS as BUDGET_SHIMS
from shipmill.gitrepo import REMOTE, Git
from shipmill.handoff_close import hold_close, issue_close
from shipmill.hooks import HookTest, run_hook, self_test
from shipmill.host_pause import HostSeams, host_dir, rate_probe
from shipmill.init import RunsOn, init, init_caller, init_downstream, init_operate
from shipmill.item_list import GraphQL as ItemGraphQL
from shipmill.item_rules import RulesFailed
from shipmill.label_registry import DECIDED
from shipmill.label_registry import look as label_look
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
    loaded,
    read_job,
    remove,
)
from shipmill.leak_push import COMMAND as LEAK_PUSH
from shipmill.leak_push import PUSH_FIX, Push, outgoing
from shipmill.leaks import (
    FIX,
    Destination,
    Finding,
    Gitleaks,
    LeakRefused,
    Private,
    Text,
    Visibility,
    account_home,
    high_entropy,
    missing_private,
    private_repos,
    references,
    refusal,
    scan,
    secrets,
    warning_lines,
)
from shipmill.lineedit import LineText
from shipmill.merge_gate import GateRun, Queued, hold_gate, label_args, run_gate, unlabel_args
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
from shipmill.operations import Refused
from shipmill.permission_notice import Seams, api_reads
from shipmill.planner import Actor, Event, Hotfix, Planner, Proposal
from shipmill.plugin import (
    CLI_RECORD,
    SWITCHED,
    Exec,
    GateCli,
    PluginHost,
    Runner,
    Switch,
    load_cli,
    plugin_version,
    session_project,
    switch,
)
from shipmill.policy import Lane, Policy
from shipmill.pr_plan import _gate as _plan_gate
from shipmill.pr_plan import default_ref, hold_plan
from shipmill.product import DIRECTION, GitRef, GoalEnd, Horizon, Inherited, ItemId, Measure, Section, Serves
from shipmill.product import check as check_product
from shipmill.product import read as read_product
from shipmill.product_home import HomeReach, inherited
from shipmill.propose import close_released, propose, run_url
from shipmill.roles import LoginReader
from shipmill.ruleset import ruleset as branch_ruleset
from shipmill.sandbox import EXPERIMENTAL as SANDBOX_EXPERIMENTAL
from shipmill.sandbox_grant import Deferred
from shipmill.stamp import notes, sync
from shipmill.tick_read import Reader as ReadIdentity
from shipmill.tick_read import ReadsAs, TickReads, no_state, reads_line
from shipmill.tick_read import settle as tick_settle
from shipmill.upgrades import UpgradeId, apply, find, offers, pending
from shipmill.upgrades import propose as propose_upgrades
from shipmill.version import Version
from shipmill.views import items_show as graph_view
from shipmill.walk import DECISION_LABEL, SWEEP, VIEWS, Swept
from shipmill.worktrees import ClaudeSessions, Sessions, judge, prune, table
from shipmill.worktrees import report as worktrees_report

# spec 163 (D-214): each `items show --view`, the pure function of the graph that gives its graph
# (`domain.graph_filter`, P-4)
GRAPH_VIEWS: Mapping[ItemGraphFilter, Callable[[model.ItemGraph], model.ItemGraph]] = {
    ItemGraphFilter.TREE: graph_filter.view_tree,
    ItemGraphFilter.TAKE: graph_filter.view_take,
    ItemGraphFilter.WAITS: graph_filter.view_waits,
    ItemGraphFilter.WAITED_BY: graph_filter.view_waited_by,
    ItemGraphFilter.MEMBERS: graph_filter.view_members,
}
# #3177: the tree a view asks for, which its text prints as `<heading>: none` when empty
GRAPH_ASKED: Mapping[ItemGraphFilter, tuple[str, ...]] = {ItemGraphFilter.MEMBERS: ("members",)}


def _graph_filter(text: str) -> ItemGraphFilter:
    """`--view`'s value as its filter"""
    return ItemGraphFilter(text)


# argparse names its type in a refusal (`invalid GraphView value: 'x'`): the name it printed before
# P-1 renamed `views.GraphView` to `ItemGraphFilter`, so the refusal reads as before (S-166-2)
_graph_filter.__name__ = "GraphView"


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
        help="the private key of the App in [agents] app_id: push the release and sync commits to their"
        " branches as the App, for a protected default branch (spec 054)",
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

    p = sub.add_parser("decide", help="the decision policy's zones and levels, and the zones of a change (spec 030)")
    deciding = p.add_subparsers(dest="decide", required=True)
    q = deciding.add_parser("levels", help="print every zone with its level, its floor, and where the level comes from")
    q.add_argument("--repo", type=Path, default=argparse.SUPPRESS, help="the repository checkout (default: .)")
    q.add_argument("--ref", help="read the config at this git ref (default: the working tree's)")
    q.add_argument("--json", action="store_true", help="print the levels as one JSON object")
    q = deciding.add_parser(
        "classify", help="print the zones code detects for a change, their strictest level, and the D-n candidates"
    )
    q.add_argument("--repo", type=Path, default=argparse.SUPPRESS, help="the repository checkout (default: .)")
    q.add_argument(
        "--ref",
        default=DEFAULT_REF,
        help="read the levels, REVIEW.md, and the decisions log at this git ref, never from the change"
        f" (default: {DEFAULT_REF})",
    )
    changed = q.add_mutually_exclusive_group(required=True)
    changed.add_argument("--pr", type=int, metavar="N", help="the pull request, its files and diff read through gh")
    changed.add_argument(
        "--files", nargs="+", action="extend", metavar="PATH", help="changed paths; the diff rules don't apply"
    )
    q.add_argument("--json", action="store_true", help="print the classification as one JSON object")
    q = deciding.add_parser(
        "record",
        help="print each area a failed release touched, raised or cleared, with the clean releases since (spec 083)",
    )
    q.add_argument("--repo", type=Path, default=argparse.SUPPRESS, help="the repository checkout (default: .)")
    q.add_argument("--json", action="store_true", help="print the record as one JSON object")

    p = sub.add_parser(
        "autonomy",
        help="print every stage's [autonomy] level: configured, under the hold, and where it comes from (spec 040)",
    )
    p.add_argument("--repo", type=Path, default=argparse.SUPPRESS, help="the repository checkout (default: .)")
    p.add_argument(
        "--ref",
        default=DEFAULT_REF,
        help=f"read the config at this git ref, never from a change (default: {DEFAULT_REF}); exit 2 when the checkout"
        " lacks it",
    )
    p.add_argument("--json", action="store_true", help="print the hold and the stages as one JSON object")

    p = sub.add_parser(
        "window",
        help="print the land window, [land.window]: open or closed now, when that changes, and when the spacing"
        " allows the next held merge (spec 056)",
    )
    p.add_argument("--repo", type=Path, default=argparse.SUPPRESS, help="the repository checkout (default: .)")
    p.add_argument(
        "--ref",
        default=DEFAULT_REF,
        help=f"read the config at this git ref, never from a change (default: {DEFAULT_REF}); exit 2 when the checkout"
        " lacks it",
    )
    p.add_argument("--json", action="store_true", help="print the window as one JSON object")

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
    q = reviews.add_parser(
        "record",
        help="post, as the App, the review of a pull request's head that pr_gate.py reads as its record (spec 055)",
    )
    q.add_argument("--repo", type=Path, default=argparse.SUPPRESS, help="the repository checkout (default: .)")
    q.add_argument("number", type=int, metavar="N", help="the pull request")
    q.add_argument("--head", required=True, metavar="SHA", help="the head the review read, its full 40-character SHA")
    q.add_argument(
        "--verdict", required=True, choices=[v.value for v in review_record.Verdict], help="the reviewer's verdict"
    )
    q.add_argument(
        "--findings",
        metavar="confirmed=N,rejected=N,minor=N",
        help="the second look's marks over a refusal's findings, written on the line after the marker (spec 075)",
    )
    q.add_argument(
        "--body-file", required=True, type=Path, help="the reviewer's report, written after the verdict's marker line"
    )
    q.add_argument(
        "--writer",
        required=True,
        type=_session_id,
        metavar="SESSION",
        help="the recording session's id; a session that pushed a commit to the pull request can't record (spec 118)",
    )
    q = reviews.add_parser(
        "history",
        help="print the history of the files a pull request touches: reverts and open pull requests (spec 073)",
    )
    q.add_argument("--repo", type=Path, default=argparse.SUPPRESS, help="the repository checkout (default: .)")
    q.add_argument("number", type=int, metavar="N", help="the pull request")
    q.add_argument(
        "--days",
        type=int,
        default=review_history.DAYS,
        help=f"the days of history read (default {review_history.DAYS})",
    )
    q.add_argument(
        "--limit",
        type=int,
        default=review_history.LIMIT,
        help=f"the most items per kind (default {review_history.LIMIT})",
    )
    q.add_argument(
        "--before", metavar="SHA", help="read the history as it stood at this commit: only items dated before it count"
    )
    q.add_argument("--json", action="store_true", help="print the pack as one JSON object")

    p = sub.add_parser("status", help="say whether the factory works or is stuck (specs 008, 009)")
    p.add_argument(
        "slug", nargs="?", metavar="owner/name", help="the GitHub repo (default: origin's); --repo is its checkout"
    )
    shown = p.add_mutually_exclusive_group()
    shown.add_argument("--rows", action="store_true", help="print github-ship-watch's table instead")
    shown.add_argument(
        "--json",
        action="store_true",
        help=("print github-ship-watch's JSON lines instead, then an AUTONOMY line with every stage's level"),
    )
    # S-161-17: dropped (D-205), each exits 2 naming what to run instead
    p.add_argument("--item", metavar="REF", help=argparse.SUPPRESS)
    p.add_argument("--summary", action="store_true", help=argparse.SUPPRESS)
    p.add_argument("--full", action="store_true", help=argparse.SUPPRESS)

    p = sub.add_parser("items", help="read open items from the item cache, GitHub's facts kept on this host (spec 158)")
    items_sub = p.add_subparsers(dest="items_command", required=True, metavar="show")
    q = items_sub.add_parser(
        "show",
        help=(
            "say why an issue or pull request is not done and who moves it, from its cached facts and the"
            " items its links reach; no pull request verdict (spec 158)"
        ),
    )
    q.add_argument(
        "number", type=_item_or_goal, help="the issue or pull request number, or a goal of the direction, G-n"
    )
    q.add_argument("-R", dest="item_repo", metavar="OWNER/NAME", help="the item's repo (default: the checkout's)")
    q.add_argument(
        "--fresh",
        action="store_true",
        help="a debugging read that reads everything live: the repo's list, the item, its links, the open set,"
        " the holds and the rules' reads, no kept answer served, and every other repo its links reach listed;"
        " without it the answer is the item cache's as it is, the read a workflow uses (D-217)",
    )
    shown_as = q.add_mutually_exclusive_group()
    shown_as.add_argument(
        "--json",
        action="store_true",
        help="print the item graph as one JSON object, the whole answer (the default off a terminal)",
    )
    shown_as.add_argument(
        "--text", action="store_true", help="print the item graph as text (the default on a terminal)"
    )
    q.add_argument(
        "--view",
        type=_graph_filter,
        choices=tuple(ItemGraphFilter),
        default=ItemGraphFilter.TREE,
        help=(
            "print the part of the graph that answers one question: tree, the whole graph (the default); take,"
            " will the gate take it; waits, what it waits on; waited-by, what waits on it; members, what belongs"
            " to it (spec 163)"
        ),
    )
    q.add_argument("--repo", type=Path, default=argparse.SUPPRESS, help="the repository checkout (default: .)")

    p = sub.add_parser(
        "history",
        help="print what the gate did, one line per tick, with each session's end, its times in UTC (specs 113, 138)",
    )
    p.add_argument(
        "--since",
        default="today",
        metavar="WHEN",
        help=(
            "today (the default), <N>h, <N>d, YYYY-MM-DD, or an ISO time with its offset;"
            " today and a date are UTC midnight, the local one with --chart"
        ),
    )
    p.add_argument(
        "--follow",
        action="store_true",
        help=(
            "then keep printing each tick and session end as the journals gain them, until SIGINT or SIGTERM;"
            " --json prints one object per line (spec 138)"
        ),
    )
    p.add_argument(
        "--until",
        metavar="WHEN",
        help="end the window before this time, in --since's forms (default now; spec 136)",
    )
    p.add_argument(
        "--waits",
        action="store_true",
        help="print each ready item's wait for its session and the sessions running at once, per gate (spec 136)",
    )
    p.add_argument("--json", action="store_true", help="print one JSON object")
    p.add_argument("--fleet", action="store_true", help="read every gate job's journal on this host, by its checkout")
    p.add_argument(
        "--chart",
        metavar="FILE",
        type=Path,
        help=(
            "write the load as an SVG, in the host's local zone: lanes up to 2 days, a row per gate with --fleet,"
            " a heatmap beyond (spec 115)"
        ),
    )

    p = sub.add_parser("factory", help="print this host's machinery for the repo, one line per check (spec 044)")
    p.add_argument(
        "slug", nargs="?", metavar="owner/name", help="the GitHub repo (default: origin's); --repo is its checkout"
    )
    p.add_argument("--json", action="store_true", help="print the checks as one JSON object")
    p.add_argument(
        "--only",
        choices=[c.value for c in factory.CheckName],
        metavar="CHECK",
        help=(
            "run this check alone, reading only what it needs: gate reads the launchd job and tick.json,"
            " nothing of GitHub (#2592); one of %(choices)s"
        ),
    )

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

    p = sub.add_parser(
        "states",
        help="print how often each triage state was handed and read, from this host's gate journals (spec 129)",
    )
    p.add_argument(
        "--since",
        default=state_counts.DEFAULT_SINCE,
        metavar="SPAN",
        help=f"<N>d or <N>h back from now, 1h to 30d, the journals' retention (default {state_counts.DEFAULT_SINCE})",
    )
    p.add_argument(
        "--repo",
        dest="repos",
        action="append",
        default=[],
        metavar="owner/name",
        help="a repo to count, repeatable; with --fleet, instead of this host's gate jobs' repos",
    )
    p.add_argument("--fleet", type=Path, metavar="FILE", help="github-ship-watch's fleet file: the repos to count")
    p.add_argument("--host", action="store_true", help="count this host's gate jobs' repos too, with --repo or --fleet")
    p.add_argument(
        "--add",
        dest="added",
        action="append",
        default=[],
        type=Path,
        metavar="FILE",
        help="another host's states --json output to sum into the table, repeatable",
    )
    p.add_argument(
        "--json",
        action="store_true",
        help="print the counts as JSON, each host's apart: repo and host names, windows and counts alone",
    )

    p = sub.add_parser(
        "usage",
        help="print each Claude usage window's percent used and whether a session may fan out (spec 157)",
    )
    p.add_argument("--repo", type=Path, default=argparse.SUPPRESS, help="the repository checkout (default: .)")
    p.add_argument("--json", action="store_true", help="print windows, threshold, and fanout as one JSON object")

    for verb, about in (
        (
            "link",
            "record a hold between issues and pull requests: a native relation, and where the forge refuses it a"
            " record of the wait (spec 041, S-160-23)",
        ),
        ("unlink", "remove a hold link recorded, and its record (spec 041)"),
    ):
        p = sub.add_parser(verb, help=about)
        p.add_argument(
            "item", metavar="REF", help="#N or owner/repo#N: the issue or pull request that waits, or the parent"
        )
        how = p.add_mutually_exclusive_group(required=True)
        how.add_argument("--blocked-by", metavar="REF", help="the issue it waits on")
        how.add_argument("--child", metavar="REF", help="the issue under it as a sub-issue")
        p.add_argument("--json", action="store_true", help="print one JSON object: the link's state or its refusal")
        if verb == "link":
            p.add_argument(
                "--product",
                action="store_true",
                help="the coordinator's link across the product's repos, with --child (spec 038) or --blocked-by "
                "(spec 126)",
            )
            p.add_argument("--no-text", action="store_true", help="the native relation alone, no record of the wait")

    p = sub.add_parser("roles", help="print who receives each step an agent can't do, [agents.roles] (spec 036)")
    shown = p.add_mutually_exclusive_group()
    shown.add_argument("--json", action="store_true", help="print the roles as one JSON object")
    shown.add_argument("--flags", action="store_true", help="print the --role arguments triage_state.py takes")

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
        help=f"set land-environment: {LAND_ENVIRONMENT} on {CALLER}'s land job, so land pushes the protected"
        " branches as the App in [agents] app_id with the environment's SHIPMILL_LAND_KEY; needs app_id. A"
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

    sub.add_parser(
        "gh",
        add_help=False,  # `shipmill gh --help` is gh's help: every argument after gh goes to gh
        help=(
            "run gh with the arguments that follow, as [agents] app_id's GitHub App when set (spec 012); "
            "without it, a read runs as the host's gh login and a write exits 2 unless [agents] identity = "
            '"host" or the call passes --as-host (spec 037); use it for every gh call that writes from an agent '
            "session. Only a leading --app-key PATH (default: ~/.config/shipmill/app-<app_id>.pem), --product "
            "OWNER/NAME, and --as-host are shipmill's; --product runs gh with the coordinator's token for OWNER's "
            "listed repos and refuses the commands that write code or pull requests (spec 038, D-47); in a "
            "component ([product] home) it runs gh with a read-only token over the home and the repos the home "
            "lists, cached in app-token-read-<owner>.json, and refuses every command that writes (spec 065, D-84)"
        ),
    )

    p = sub.add_parser(
        "progress",
        help="write an item's one status comment, creating it once and editing it after (specs 090, 147)",
    )
    p.add_argument("number", type=_item_number, help="the issue or pull request number")
    p.add_argument("--body-file", metavar="FILE", help="the progress text, read from FILE")
    p.add_argument("--text", help="the progress text")
    p.add_argument("-R", dest="item_repo", metavar="OWNER/NAME", help="the item's repo (default: the checkout's)")
    p.add_argument("--product", action="store_true", help=argparse.SUPPRESS)  # refused: BAD_ARGUMENTS
    p.add_argument(
        "--holds",
        action="store_true",
        help=(
            "append what still holds the item, each open blocker and member with its state, holder and needs, "
            "read live from GitHub at the write (spec 161 section 10)"
        ),
    )
    p.add_argument("--dry-run", action="store_true", help="read the comments and print the body; write nothing")
    p.add_argument("--json", action="store_true", help="print one JSON object: the result or its refusals")
    p.add_argument("--repo", type=Path, default=argparse.SUPPRESS, help="the repository checkout (default: .)")

    p = sub.add_parser(
        "wait",
        help="record that an issue or pull request waits on another item: the link, then the hold (spec 147)",
    )
    p.add_argument("number", type=_item_number, help="the issue or pull request that waits")
    p.add_argument("--on", required=True, metavar="OWNER/REPO#M", help="the item it waits on")
    p.add_argument("--why", help="what it waits for, one line (needed without --turn)")
    p.add_argument(
        "--turn", action="store_true", help="a pull request waiting its turn behind #M in the merge order: no link"
    )
    p.add_argument("-R", dest="item_repo", metavar="OWNER/NAME", help="the subject's repo (default: the checkout's)")
    p.add_argument(
        "--linked",
        action="store_true",
        help="the link already ran (chains.py link's own call where the forge refused it): post the hold alone",
    )
    p.add_argument("--dry-run", action="store_true", help="print the link and the comment; write nothing")
    p.add_argument("--json", action="store_true", help="print one JSON object: the result or its refusals")
    p.add_argument("--repo", type=Path, default=argparse.SUPPRESS, help="the repository checkout (default: .)")

    p = sub.add_parser(
        "readings",
        help="record how a session read a person's comment or body, once, in the item's readings comment (spec 160)",
    )
    reading = p.add_subparsers(dest="readings_command", required=True)
    q = reading.add_parser(
        "record",
        help="write one reading of a text into the item's one readings comment, replacing the text's earlier one",
    )
    q.add_argument("number", type=_item_number, help="the issue or pull request number")
    q.add_argument("--of", required=True, metavar="ID", help="the comment's databaseId, or body for the item's body")
    q.add_argument(
        "--edited", required=True, metavar="TIME", help="the text's lastEditedAt, else createdAt: YYYY-MM-DDTHH:MM:SSZ"
    )
    q.add_argument(
        "keys", nargs="*", metavar="KEY=VALUE", help="what the text says that a reader acts on; none: nothing"
    )
    q.add_argument("-R", dest="item_repo", metavar="OWNER/NAME", help="the item's repo (default: the checkout's)")
    q.add_argument("--dry-run", action="store_true", help="read the item and print the comments; write nothing")
    q.add_argument("--json", action="store_true", help="print one JSON object: the result or its refusals")
    q.add_argument("--repo", type=Path, default=argparse.SUPPRESS, help="the repository checkout (default: .)")
    q = reading.add_parser("show", help="print each text of the item owed a reading, with its reading or unread")
    q.add_argument("number", type=_item_number, help="the issue or pull request number")
    q.add_argument("-R", dest="item_repo", metavar="OWNER/NAME", help="the item's repo (default: the checkout's)")
    q.add_argument("--json", action="store_true", help="print one JSON object")
    q.add_argument("--repo", type=Path, default=argparse.SUPPRESS, help="the repository checkout (default: .)")

    p = sub.add_parser(
        "marker",
        help="print a marker's pair, its visible line and its marker line, for a text a session posts (spec 160)",
    )
    marker = p.add_subparsers(dest="marker_command", required=True)
    q = marker.add_parser(
        "render",
        help="print the pair of a kind a session writes, refusing what the registry refuses (model.MARKS)",
    )
    q.add_argument("kind", help="the marker's kind, such as verdict")
    q.add_argument("keys", nargs="*", metavar="KEY=VALUE", help="its keys; a list's values joined by commas")
    q.add_argument("-R", dest="item_repo", metavar="OWNER/NAME", help="the item's repo (default: the checkout's)")
    q.add_argument("--repo", type=Path, default=argparse.SUPPRESS, help="the repository checkout (default: .)")

    p = sub.add_parser(
        "claim",
        help=(
            "claim an issue or pull request for a session, as a ref on GitHub that lapses by itself (spec 102); "
            "exit 1 naming the holder when another holder's claim is live"
        ),
    )
    p.add_argument("number", nargs="?", type=_claim_number, help="the issue or pull request number")
    p.add_argument(
        "--holder",
        help=f"who claims: renews this holder's live claim (default: ${HOLDER_ENV}, else a new id, printed)",
    )
    p.add_argument(
        "--minutes",
        type=_claim_minutes,
        help=f"the lease, {MINUTES_MIN}..{MINUTES_MAX} minutes (default: [agents] claim_minutes, {CLAIM_MINUTES})",
    )
    p.add_argument("--release", action="store_true", help="release the holder's claim; needs a holder")
    p.add_argument("--list", action="store_true", help="print the live claims, oldest until first, and unreadable ones")
    p.add_argument(
        "--build",
        action="store_true",
        help=(
            "a session the gate didn't start claiming an issue to build: read its start live from GitHub and "
            "claim it only when the start's take is yes with the action build; else exit 1 naming what holds it "
            "(spec 161 section 10)"
        ),
    )
    p.add_argument(
        "--json", action="store_true", help="with --list, print them as a JSON list; with --build, print the take"
    )
    p.add_argument("--repo", type=Path, default=argparse.SUPPRESS, help="the repository checkout (default: .)")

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
    showing = acting.add_parser("show", help="print the direction, or some sections, moved ones resolved")
    showing.add_argument(
        "--section",
        action="append",
        default=[],
        choices=[s.option for s in Section],
        help="print only this section (repeatable)",
    )
    showing.add_argument("--json", action="store_true", help="print it as one JSON object")
    listing = acting.add_parser("ids", help="list every item's id with its text, one per line")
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
    for each in (checking, showing):
        each.add_argument(
            "--local",
            action="store_true",
            help=f"read only this checkout's {DIRECTION}, never the product home's (spec 071)",
        )
    for each in (
        checking,
        showing,
        listing,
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
    planning = acting.add_parser(
        "plans",
        help="print the goals' plan and goal rows, as the wheel's intake_state.py --plans --goals --json prints "
        "them, and exit with its code (spec 112); not a release's plan (`plan`) nor a plan's answer (`goal-plan`)",
    )
    planning.add_argument("slug", metavar="owner/name", help="the GitHub repo")
    planning.add_argument(
        "--checkout", type=Path, default=Path("."), help="the repo's checkout intake_state.py runs in (default: .)"
    )
    planning.add_argument("--bot-login", help="passed to intake_state.py: the login shipmill's sessions write as")
    planning.add_argument(
        "--wip", type=int, help="passed to intake_state.py: no-work plans wait while N are in progress"
    )

    goals_help = (
        "read the goals' report (spec 112); the list of goals, the product's included for a component, is "
        f"`{cli_command()} product show --section goals`"
    )
    p = sub.add_parser("goals", help=goals_help, description=goals_help)
    goals_acting = p.add_subparsers(dest="goals", required=True)
    reporting = goals_acting.add_parser(
        "report",
        help="print spec 027's report per goal, as the wheel's retro.py gather --goals --json prints it, and exit "
        "with its code (spec 112)",
    )
    reporting.add_argument("slug", metavar="owner/name", help="the GitHub repo")
    reporting.add_argument(
        "--checkout", type=Path, default=Path("."), help="passed to retro.py: the repo's checkout (default: .)"
    )
    reporting.add_argument(
        "--bot", action="append", default=[], help="passed to retro.py: a trusted comment author (repeatable)"
    )

    # spec 107: one command per entity, its verb after it (#1789); --by names who decided
    def relay_args(q: argparse.ArgumentParser) -> None:
        q.add_argument("--repo", type=Path, default=argparse.SUPPRESS, help="the repository checkout (default: .)")
        q.add_argument("--by", required=True, help="the maintainer who answered, a login the maintainer role names")
        q.add_argument("--note", help="a Note: line after the answer, which no reader reads")
        q.add_argument("--relayed-by", default=answer.AGENT, help=f"the relaying agent (default: {answer.AGENT})")
        q.add_argument("--dry-run", action="store_true", help="print the comment and the label step; write nothing")
        q.add_argument(
            "--json", action="store_true", help="print the result or the refusal as one JSON object (spec 143)"
        )

    p = sub.add_parser(
        "decision", help="relay the maintainer's answer to a question (spec 107), or note a choice with none (spec 144)"
    )
    deciding = p.add_subparsers(dest="move", required=True)
    q = deciding.add_parser(
        "answer", help="answer the item's open question with an option or the maintainer's own words"
    )
    q.add_argument("number", type=int, help="the issue or pull request")
    q.add_argument("option", nargs="?", help="the option's number, as the question lists it")
    q.add_argument("--own", help="the maintainer's own words (`own: <words>`), in place of an option")
    q.add_argument(
        "--basis",
        choices=tuple(answer.Basis),
        help="a `Basis:` line after the answer: the user answered this item, a round of several, or by a standing "
        "approval (D-93)",
    )
    relay_args(q)
    q = deciding.add_parser(
        "note", help="record the maintainer's choice on an item with no needs-decision question (spec 144)"
    )
    q.add_argument("number", type=int, help="the issue or pull request")
    q.add_argument("--repo", type=Path, default=argparse.SUPPRESS, help="the repository checkout (default: .)")
    q.add_argument("--by", required=True, help="the maintainer who chose, a login the maintainer role names")
    q.add_argument("--text", required=True, help="the choice, on one line")
    q.add_argument("--until", help="the condition under which the choice may be looked at again, on one line")
    q.add_argument("--relayed-by", default=answer.AGENT, help=f"the recording agent (default: {answer.AGENT})")
    q.add_argument("--dry-run", action="store_true", help="print the comment; write nothing")
    q.add_argument("--json", action="store_true", help="print the result or the refusal as one JSON object (spec 143)")
    q = deciding.add_parser("veto", help="relay the maintainer's veto of a decision taken at notify (D-103, spec 143)")
    q.add_argument("number", type=int, help="the issue or pull request carrying the decided comment")
    q.add_argument("--text", help="what the maintainer wants instead, on one line")
    relay_args(q)

    def record_args(q: argparse.ArgumentParser) -> None:  # spec 150's operations
        q.add_argument("-R", dest="item_repo", metavar="OWNER/NAME", help="the item's repo (default: the checkout's)")
        q.add_argument("--repo", type=Path, default=argparse.SUPPRESS, help="the repository checkout (default: .)")
        q.add_argument("--dry-run", action="store_true", help="print the record it would write; write nothing")
        q.add_argument("--json", action="store_true", help="print one JSON object: the result or its refusals")

    q = deciding.add_parser(
        "ask", help="post a needs-decision question from its parts, and add the needs-decision label (spec 150)"
    )
    q.add_argument("number", nargs="?", type=_item_number, help="the issue or pull request (or --new)")
    q.add_argument("--new", metavar="TITLE", help="file a new issue whose body is the question, for one with no item")
    q.add_argument("--label", action="append", default=[], help="with --new: another label for the issue (repeatable)")
    q.add_argument("--to", required=True, metavar="LOGIN", help="the person the question waits on, mentioned bare")
    q.add_argument("--question", help="the question, one sentence on one line")
    q.add_argument("--option", action="append", default=[], help="an option, on one line (repeatable, two or more)")
    q.add_argument("--recommended", type=int, default=1, help="the recommended option's number (default: 1)")
    q.add_argument("--zone", help="the zone the decision falls in (D-130); `unknown` when none fits")
    q.add_argument("--asked-for", action="append", default=[], help="an `Asked for:` line (repeatable, D-182)")
    q.add_argument("--details-file", metavar="FILE", help="more text, after the options")
    q.add_argument("--recheck", metavar="ID", help="a direction-recheck question on an id the direction dropped")
    q.add_argument(
        "--relay-refused", choices=tuple(asking.RelayRefused), help="a re-ask after a relay that wasn't counted"
    )
    q.add_argument(
        "--proposal-file", metavar="FILE", help="a proposed verdict (`Proposed verdict: ...`) in place of a question"
    )
    record_args(q)
    q = deciding.add_parser(
        "decide", help="post the decided comment of a notify decision, and add the decided label (spec 150)"
    )
    q.add_argument("number", type=_item_number, help="the issue or pull request")
    q.add_argument("--to", required=True, metavar="LOGIN", help="the person who may veto, mentioned bare")
    q.add_argument("--zone", required=True, help="the decision's zone, at notify on the default branch")
    q.add_argument("--text", required=True, help="the decision, one sentence on one line")
    q.add_argument("--why", required=True, help="why, naming the D-n or S-NNN-k it rests on")
    q.add_argument("--not-taken", required=True, help="the other option, and what it would have meant for users")
    record_args(q)

    p = sub.add_parser("triage", help="post a triage verdict as an operation (spec 150)")
    triaging = p.add_subparsers(dest="move", required=True)
    q = triaging.add_parser(
        "verdict", help="post a `Triage: **implement**` or `Proposed plan:` verdict with its allowed files"
    )
    q.add_argument("number", type=_item_number, help="the issue")
    q.add_argument("verdict", choices=tuple(asking.Verdict), help="implement, or plan (a proposed plan, fix=propose)")
    q.add_argument("--plan-file", required=True, metavar="FILE", help="the plan's text, without its `Files:` line")
    q.add_argument(
        "--files",
        nargs="+",
        action="extend",
        default=[],
        metavar="PATH",
        help="the allowed files, relative to the root",
    )
    q.add_argument("--to", metavar="LOGIN", help="with plan: the person whose `apply` builds it, mentioned bare")
    q.add_argument("--serves", action="append", default=[], metavar="G-N", help="a goal it serves (repeatable)")
    q.add_argument("--waits", action="store_true", help="with implement: `Waits on your decision below.`")
    q.add_argument("--when", help="with implement: `for the next release candidate` or `after rcN`")
    record_args(q)

    p = sub.add_parser("pr", help="open an agent's pull request with its plan, as an operation (spec 156)")
    pulling = p.add_subparsers(dest="move", required=True)
    q = pulling.add_parser(
        "open", help="compose the body (text, `## Plan`, origin lines), check every rule, then open the pull request"
    )
    q.add_argument("--title", required=True, help="the pull request's title, on one line")
    q.add_argument("--body-file", required=True, metavar="FILE", help="the summary, `Fixes #N`, and test notes")
    q.add_argument(
        "--part-of",
        type=_item_number,
        metavar="N",
        help="the issue it builds part of, written as the `item part_of=#N` pair opening the body (spec 160)",
    )
    q.add_argument("--serves", metavar="IDS", help="the plan's `Serves:` line: goal ids, or `quality bar`")
    q.add_argument("--files", nargs="+", action="extend", metavar="PATH", help="the plan's `Files:` paths")
    q.add_argument("--order", help="the plan's `Order:` line, on one line")
    q.add_argument("--proof", help="the plan's `Proof:` line, on one line")
    q.add_argument("--kind", choices=tuple(pr_open_mod.PlanKind), help="the plan's `Kind:` line (spec 076)")
    q.add_argument("--tests-changed", help="the plan's `Tests changed:` line (spec 076), on one line")
    q.add_argument("--head", help="the branch to merge (default: the checkout's current branch)")
    q.add_argument("--base", help="the branch to merge into (default: the default branch)")
    q.add_argument("--label", action="append", default=[], help="a label for the pull request (repeatable)")
    q.add_argument("--draft", action="store_true", help="open it as a draft")
    q.add_argument(
        "--session",
        metavar="UUID|none",
        help="outside a gate session, the pull request's origin (spec 119): your Claude Code session's id writes "
        "Shipmill-Origin: steered, none writes hand; required there, refused in a gate session",
    )
    q.add_argument(
        "--as-host",
        action="store_true",
        help="with no [agents] app_id, write this one pull request as the host's login (spec 037)",
    )
    q.add_argument("--repo", type=Path, default=argparse.SUPPRESS, help="the repository checkout (default: .)")
    q.add_argument("--dry-run", action="store_true", help="print the body it would send; write nothing")
    q.add_argument("--json", action="store_true", help="print one JSON object: the result or its refusals")

    # spec 145: the pool review, triage's, under [autonomy] triage
    p = sub.add_parser("pool", help="review the open pool and propose its moves (spec 145)")
    pooling = p.add_subparsers(dest="pool", required=True)
    q = pooling.add_parser("review", help="read the pool, propose, and print the open proposals with their seeds")
    q.add_argument("--product", action="store_true", help="in a product's home, read each [product] repos repo too")
    q.add_argument("--dry-run", action="store_true", help="print what it would write; write nothing")
    q.add_argument("--json", action="store_true", help="one JSON object in spec 143's shape")
    q.add_argument("--repo", type=Path, default=argparse.SUPPRESS, help="the repository checkout (default: .)")
    q = pooling.add_parser("propose", help="record a proposal a session judged")
    proposing = q.add_subparsers(dest="kind", required=True)
    q = proposing.add_parser("cluster", help="record a root-cause cluster, with the session's case")
    q.add_argument("--root", required=True, metavar="N", help="the issue whose work removes the cause")
    q.add_argument("--member", required=True, action="append", metavar="N", help="a symptom issue (repeatable)")
    q.add_argument("--case", required=True, help="why they share the cause, on one line")
    q.add_argument("--dry-run", action="store_true", help="print what it would write; write nothing")
    q.add_argument("--json", action="store_true", help="one JSON object in spec 143's shape")
    q.add_argument("--repo", type=Path, default=argparse.SUPPRESS, help="the repository checkout (default: .)")
    q = pooling.add_parser("take", help="take an open proposal the App may take: its links, or its duplicate's close")
    q.add_argument("id", metavar="P-id", help="the proposal's id, as the record lists it")
    q.add_argument("--dry-run", action="store_true", help="print what it would write; write nothing")
    q.add_argument("--json", action="store_true", help="one JSON object in spec 143's shape")
    q.add_argument("--repo", type=Path, default=argparse.SUPPRESS, help="the repository checkout (default: .)")

    p = sub.add_parser(
        "goal-plan",
        help="relay the maintainer's answer to a goal's plan issue (spec 107); not a release's plan (`plan`) nor "
        "the plan rows (`product plans`)",
    )
    q = p.add_subparsers(dest="move", required=True).add_parser("answer", help="accept, decline, hold, or send back")
    q.add_argument("number", type=int, help="the plan issue")
    q.add_argument("verb", choices=answer.VERBS[answer.Kind.PLAN])
    q.add_argument("--only", metavar="W-1,W-3", help="accept: keep only these items")
    q.add_argument("--except", dest="excepted", metavar="W-2", help="accept: drop these items")
    q.add_argument("--until", help="hold: the wake condition, YYYY-MM-DD, #N, owner/repo#N, or release")
    q.add_argument("--reason", help="decline: why; send-back: the change to make")
    relay_args(q)

    p = sub.add_parser("project", help="relay the maintainer's move on a project head (specs 107, 108)")
    projecting = p.add_subparsers(dest="move", required=True)
    for verb, about in (
        ("add", "make an issue a project head, labelled project (spec 108)"),
        ("focus", "put a head in focus, labelled focus (spec 108)"),
        ("unfocus", "take a head's focus off (spec 108)"),
        ("continue", "keep the project going, answering its idle question"),
        ("hold", "put the head back in line: the comment, then the held label (spec 108)"),
        ("resume", "start a held head now, its held label off, while a slot is free (spec 108)"),
        ("stop", "stop the project, with its reason"),
    ):
        q = projecting.add_parser(verb, help=about)
        q.add_argument("number", type=int, help="the project's head issue")
        if verb == "stop":
            q.add_argument("--reason", help="why it stops, which its stop record gives")
        relay_args(q)
    q = projecting.add_parser("check", help="file a head's check issue and link it as its sub-issue (spec 108)")
    q.add_argument("number", type=int, help="the project's head issue")
    q.add_argument("--title", required=True, help="what will be true; the issue is titled `Check: <title>`")
    q.add_argument("--check-file", type=Path, required=True, help="the check a person other than the builder runs")
    q.add_argument("--cleanup-file", type=Path, help="the cleanup the check issue lists, as - [ ] lines")
    q.add_argument("--repo", type=Path, default=argparse.SUPPRESS, help="the repository checkout (default: .)")
    q.add_argument("--dry-run", action="store_true", help="print the issue and the link step; write nothing")

    p = sub.add_parser("opportunity", help="relay the maintainer's move on an opportunity (specs 107, 108)")
    opportunities = p.add_subparsers(dest="move", required=True)
    q = opportunities.add_parser(
        "accept", help="accept an opportunity, labelled planned after the relay, and name the goal it serves"
    )
    q.add_argument("number", type=int, help="the opportunity")
    q.add_argument(
        "goal", metavar="G-n|new", help="the open goal or standing measure it serves, or `new` for a new goal"
    )
    relay_args(q)
    q = opportunities.add_parser("decline", help="decline an opportunity: the relay, then the close (spec 108)")
    q.add_argument("number", type=int, help="the opportunity, not labelled planned")
    q.add_argument("--reason", help="why it is declined, which intake keeps")
    relay_args(q)

    p = sub.add_parser("spec", help="open a spec's pull request, naming its feature issue (spec 053)")
    speccing = p.add_subparsers(dest="spec", required=True)
    q = speccing.add_parser(
        "open", help="push spec/NNN-<slug>, open its pull request, and hold the feature issue on it"
    )
    q.add_argument("--repo", type=Path, default=argparse.SUPPRESS, help="the repository checkout (default: .)")
    q.add_argument("path", metavar="docs/specs/NNN-<slug>.md", help="the spec file, relative to the repo's root")
    q.add_argument(
        "--issue", type=int, help="the spec's feature issue: the maintainer's filing or accepted opportunity"
    )
    q.add_argument(
        "--with",
        dest="with_paths",
        action="append",
        default=[],
        metavar="PATH",
        help="another file for the same commit, such as docs/decisions.md (repeatable)",
    )
    q.add_argument("--body-file", type=Path, help="text for the pull request's body, after its `Spec for #N` line")
    q.add_argument(
        "--session",
        metavar="UUID|none",
        help="outside a gate session, the pull request's origin (spec 119): your Claude Code session's id writes "
        "Shipmill-Origin: steered, none writes hand; required there, refused in a gate session",
    )

    p = sub.add_parser("revert", help="back out the merges that turned the default branch red (spec 079)")
    reverting = p.add_subparsers(dest="revert", required=True)
    q = reverting.add_parser(
        "open", help="push revert/<N>-<sha7>, open its pull request, and reopen the issues the reverted merges closed"
    )
    q.add_argument("--repo", type=Path, default=argparse.SUPPRESS, help="the repository checkout (default: .)")
    q.add_argument("pulls", metavar="PR", type=int, nargs="+", help="a merged pull request's number to revert")
    q.add_argument("--run", required=True, help="the URL of the failed run on the default branch's head it repairs")
    q.add_argument(
        "--session",
        metavar="UUID|none",
        help="outside a gate session, the pull request's origin (spec 119): your Claude Code session's id writes "
        "Shipmill-Origin: steered, none writes hand; required there, refused in a gate session",
    )

    p = sub.add_parser("leaks", help="check what would leave the machine for private terms and secrets (spec 081)")
    leaking = p.add_subparsers(dest="leaks", required=True)
    q = leaking.add_parser(
        "push", help="exit 2 naming each finding in what a `git push` would send: its new commits and ref names"
    )
    q.add_argument("--repo", type=Path, default=argparse.SUPPRESS, help="the checkout the push runs in (default: .)")
    q.add_argument("--all", "--branches", dest="all_branches", action="store_true", help="the push pushes all branches")
    q.add_argument("--tags", action="store_true", help="the push pushes all tags")
    q.add_argument("--mirror", action="store_true", help="the push mirrors every ref")
    q.add_argument("remote", nargs="?", help="the push's remote or URL (default: git's for the current branch)")
    q.add_argument("refspec", nargs="*", help="the push's refspecs (default: the current branch)")
    q = leaking.add_parser(
        "check", help="exit 2 naming each finding a write of a file or stdin to a repo would be refused for"
    )
    q.add_argument(
        "--repo", type=Path, default=argparse.SUPPRESS, help="the checkout whose .env files hold secrets (default: .)"
    )
    q.add_argument(
        "--to", metavar="owner/name", help="the GitHub repo the text goes to (default: the checkout's origin, if any)"
    )
    q.add_argument("--field", metavar="NAME", help="what a finding calls the text, as `the NAME` (such as body)")
    q.add_argument("file", nargs="?", metavar="FILE", help="the text to check (default, or `-`: stdin)")

    p = sub.add_parser("evals", help="check the agents' eval suite, evals/, and compare its runs (spec 025)")
    evaluating = p.add_subparsers(dest="evals", required=True)
    q = evaluating.add_parser("check", help="exit 1 naming each case of evals/ and the rule it breaks; no case passes")
    q.add_argument("--repo", type=Path, default=argparse.SUPPRESS, help="the repository checkout (default: .)")
    q.add_argument(
        "--gate",
        action="store_true",
        help="also exit 1 naming each kind short of the first suite's counts (8 verdict, 4 decision, 4 finding, 4 fix)",
    )
    q = evaluating.add_parser(
        "compare", help="exit 1 when the head's eval results regress against the base's (D-37), naming the cases"
    )
    q.add_argument("--base", type=Path, required=True, help="the default branch run's aggregate-result.json")
    q.add_argument("--head", type=Path, required=True, help="the pull request run's aggregate-result.json")
    q.add_argument(
        "--tolerance",
        type=_tolerance,
        default=evals.TOLERANCE,
        help="how far the suite's pass rate may drop, from 0 to 1 (default: 0.05); a dispatched run's only",
    )
    q.add_argument(
        "--changed",
        type=_case_path,
        action="append",
        default=[],
        metavar="CASE",
        help="a case whose directory the pull request changed, relative to evals/; judged on its own (repeatable)",
    )
    q = evaluating.add_parser(
        "explain", help="print one Markdown entry per case of a run that did not pass, with why (D-72); no model call"
    )
    q.add_argument(
        "--repo",
        type=Path,
        default=argparse.SUPPRESS,
        help="the checkout whose evals/ ran, read for each failed case's max_turns and graders (default: .)",
    )
    q.add_argument("--result", type=Path, required=True, help="the run's aggregate-result.json")
    q.add_argument(
        "--traces",
        type=Path,
        help="the run's traces as the evals workflow copies them, <case>/run-<n>.jsonl and <case>/gh-*.jsonl"
        " (default: each run's tracePath, and no gh.jsonl)",
    )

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
    gh_runner: GhRunner | None = None,
    library: Library | None = None,
    downstream_reader: Reader | None = None,
    pulls: Pulls | None = None,
    merge_reader: MergeReader | None = None,
    credit_reader: CreditReader | None = None,
    login: LoginReader | None = None,
    claude: Runner | None = None,
    gh_capture: GhCapture | None = None,
    web: Web | None = None,
    spec_checkout: spec_open.Checkout | None = None,
    deprecation_reads: deprecations_report.Reads | None = None,
    today: dt.date | None = None,
    graphql: Callable[[], land_window.Graphql] | None = None,
    now: dt.datetime | None = None,
    rules_reader: RulesReader | None = None,
    merge_gate: GateRun | None = None,
    history_reads: Callable[[Path], review_history.Reads] | None = None,
    gh_feed: GhFeed | None = None,
    gh_tee: GhTee | None = None,
    record_reads: area_record.Reads | None = None,
    chains: link.ChainsRunner | None = None,
    read_runner: _ReadRun | None = None,
    job_loaded: Callable[[str], bool] | None = None,
    claims: _ClaimsOf | None = None,
    execute: Exec | None = None,
    pace: history_mod.Pace | None = None,
    item_reads: _ItemReads | None = None,
    item_rules: _ItemRules | None = None,
    goal_reads: _GoalReads | None = None,
    usage_run: EnvAuthRunner | None = None,
    item_graphql: Callable[[Path], item_list.GraphQL] | None = None,
    git_env: Mapping[str, str] | None = None,
) -> int:
    """pace stands in for how `history --follow` waits between two looks and the stop SIGINT and
    SIGTERM ask (spec 138); execute stands in for the exec that replaces a gate tick with the plugin's version, and
    claude also for the plugin read and the uvx probe before it (D-164); github stands in for
    gh, http for the health checks, sessions for `claude agents`, api for GitHub's REST API,
    signer for openssl, stdin for git's credential request, state for watch_state.py (and
    doctor's AGENT_AS_PERSON read), environ for this process's env, home for the user's home,
    gh_runner for running `shipmill gh`'s gh, library for the library's repository
    `downstream start` and `collect` write checks on, downstream_reader for
    what doctor reads of the secrets and the downstream workflows, pulls for the pull
    request `decide classify --pr` reads, merge_reader for the pull request a `shipmill
    gh` merge reads, credit_reader for what its credit reads (spec 049), login for the
    host's gh login `roles` reads, claude for the `claude plugin` and `gh api` commands
    plugin-clean runs, gh_capture for the gh that reads an edit's current body (spec 050), and
    web for github.com's device flow and the token revoke app-login and app-logout send (spec
    051), and spec_checkout for the checkout and origin `spec open` commits to and pushes (spec
    053), deprecation_reads for what `deprecations` reads of each repo and today for the date its
    report names (spec 047), graphql for the GitHub `window` reads the last held merge from and
    now for the moment it reads the window at (spec 056), and rules_reader for the branch rules
    doctor's landing row reads (spec 054), and merge_gate for the pr_gate.py a `shipmill gh` merge
    runs (spec 055), and history_reads for what `review history` reads of GitHub in a checkout
    (spec 073), and gh_feed for running `shipmill gh`'s gh with the stdin the leak check read
    (spec 081), gh_tee for its `issue create`'s gh, whose printed URL names the item (S-158-37),
    and record_reads for the issues and deployments `decide record` reads, and
    `decide classify` when the base's levels ask for the production record (spec 083),
    and chains for the chains.py `link` and `unlink` run (spec 041), and read_runner for each
    gh read and script of the read commands spec 112 runs as the App, with its environment,
    and claims for the claim refs `claim` reads and writes, given the checkout, its repo, and
    whether the call writes (spec 102), and usage_run for the `claude -p "/usage"` `usage` runs
    (spec 157), and git_env for the variables `status` runs its checkout's git with over this
    process's environment, apart from environ (D-208), as tests pass fakes; stdin is also a
    `shipmill gh` merge's --body-file -, and gh_capture also the gh whose output `spec open` reads"""
    refused.begin()  # each refused key is said once per command, however often it loads the config
    direct = script_commands.split(argv)
    if direct is not None:  # spec 148: every word after `state` or `script` is the script's, unparsed
        return script_commands.run(*direct)
    head, passed = _split_gh(argv)
    queue = _queue_dropped(head, git_env)
    if queue is not None:  # S-161-17: a dropped command, before parsing and any read
        print(f"shipmill: {queue}", file=sys.stderr)
        return 2
    args = _parser().parse_args(head)
    if args.command in script_commands.COMMANDS:  # after an option, such as `--repo PATH state ...`
        raise ReleaseError(f"{args.command} comes first, as in `shipmill {args.command} <name> <its arguments>`")
    root: Path = args.repo.resolve()
    dropped = _dropped(args)
    if dropped is not None:  # S-161-17: before any read
        print(f"shipmill: {dropped}", file=sys.stderr)
        return 2
    env = environ if environ is not None else os.environ
    user_home = home if home is not None else Path.home()
    # S-081-16: the private file's home is the account's, never $HOME, which a session can set
    private_home = home if home is not None else account_home()
    # spec 081: gh fed the stdin the leak check read; a runner given without a feed runs it, as it
    # runs every other gh (its stand-in reads no stdin)
    feed = gh_feed or (feed_gh if gh_runner is None else _feed_through(gh_runner))
    # S-158-37: an `issue create`'s gh, whose URL it reads; a runner given alone runs it, printing nothing
    tee = gh_tee or (tee_gh if gh_runner is None else _tee_through(gh_runner))
    # #2067: a read whose 404 is an expected answer, by the gh a capture given alone stands in for
    probe = probe_gh if gh_capture is None else probe_through(gh_capture)

    def item_reading() -> _ItemReading:
        """What `items show`, `claim --build` and `progress --holds` read an item's graph through
        (spec 158, spec 161 section 10); the maintainer as #1314 reads it below"""
        boss = "" if login is not None and environ is None else env.get(roles.GATE_MAINTAINER, "")
        reader, key = signer or Openssl(), api or UrllibApi()
        return _ItemReading(
            item_reads or _item_reads,
            item_rules or _item_rules_of(login or (lambda: host_login(root)), boss, reader, key, user_home),
            (lambda: now) if now is not None else (lambda: dt.datetime.now(dt.UTC)),
            item_graphql or _item_graphql,
            _item_login_of(reader, key, user_home),
            # D-223: the repo's permission read where main reads GitHub itself, none for given reads
            permission_of=forge_permission.RepoPermission if item_reads is None else _no_permission,
        )

    if args.command == "gh":
        if passed is None:  # such as `shipmill -- gh ...`
            raise ReleaseError("only --repo PATH may come before gh, as in `shipmill --repo PATH gh pr list`")
        readers = _GhReaders(
            merge_reader or _gh_reader,
            credit_reader or _credit_reader,
            stdin or sys.stdin,
            gh_capture or capture_gh,
            merge_gate or run_gate,
            private_home,
            feed,
            probe,
            tee,
            gh_runner or run_routed,  # S-166-28: a runner given alone runs a component's read too
        )
        reach = _GhHub(api or UrllibApi(), signer or Openssl(), web or UrllibWeb())
        return _gh(root, passed, reach, env, user_home, gh_runner or run_gh, readers)
    if args.command in ("spec", "revert", "pool", "progress", "wait", "readings", "triage", "pr", *_RELAYS) or (
        args.command == "review" and args.review_command == "record"
    ):
        readers = _GhReaders(
            merge_reader or _gh_reader,
            credit_reader or _credit_reader,
            stdin or sys.stdin,
            gh_capture or capture_gh,
            merge_gate or run_gate,
            private_home,
            feed,
            probe,
            tee,
            gh_runner or run_routed,
        )
        reach = _GhHub(api or UrllibApi(), signer or Openssl(), web or UrllibWeb())
        through = _GhPath(reach, env, user_home, readers)
        if args.command == "pool":  # spec 145: its reads and writes through shipmill gh's path
            reader = login or (lambda: host_login(root))
            return _pool(root, args, through, chains or link.run_chains, reader, env, now)
        if args.command in ("progress", "wait"):  # spec 147: through shipmill gh's path
            live = functools.partial(_live_graph, item_reading())
            return _progress_or_wait(root, args, through, chains or link.run_chains, live)
        if args.command == "readings":  # spec 160: through shipmill gh's path
            return _readings(root, args, through)
        if args.command == "triage" or (args.command == "decision" and args.move in ("ask", "decide")):
            return _asking(root, args, through)  # spec 150: through shipmill gh's path
        if args.command == "pr":
            return _pr_open(root, args, through)  # spec 156: its write through shipmill gh's composed route
        if args.command == "review":

            def classify(top: Path) -> tuple[Pulls, area_record.Reads, RulesReader | None]:
                # S-083-11: read as `decide classify --pr` reads them, below
                found = rules_reader or (GhRules(top) if shutil.which("gh") is not None else None)
                return pulls or GhCli(top), record_reads or GhCli(top), found

            return _review_record(root, args, through, classify)
        if args.command == "revert":
            return _revert_open(root, args, through)
        if args.command in _RELAYS:  # specs 107, 108: each move prints what it wrote and reads no state (D-192)
            reader = login or (lambda: host_login(root))
            if args.command == "project" and args.move == "check":
                check_reads = (_intake_runner(state), chains or link.run_chains)
                return _project_check(root, args, through, reader, env, check_reads)
            # spec 143: with --json the operation prints one JSON object, its result or its refusal
            as_json = bool(getattr(args, "json", False))
            say: Callable[[str], None] = (lambda _line: None) if as_json else print
            operation, item = f"{args.command} {args.move}", f"{_known_origin(root) or '<repo>'}#{args.number}"
            try:
                if args.command == "opportunity":
                    relayed = _opportunity(root, args, through, reader, env, say)
                elif args.command == "project" and args.move in tuple(moves.Verb):
                    relayed = _move(root, args, through, reader, env, _intake_runner(state), say)
                elif args.command == "decision" and args.move == "note":
                    relayed = _note(root, args, through, reader, env, say)
                elif args.command == "decision" and args.move == "veto":
                    relayed = _veto(root, args, through, reader, env, say)
                else:
                    relayed = _answer(root, args, through, reader, env, say)
                relayed = _settled(root, operation, relayed, through.settle_login())
            except moves.StepFailed as exc:  # S-108-12: the relay is written, a step after it failed
                _settled_partial(root, operation, exc, through.settle_login())
                if as_json:
                    print(operations.as_json(operation, item, ReleaseError(str(exc)), exc.written))
                else:
                    print(f"shipmill: {exc}", file=sys.stderr)
                return exc.code
            except ReleaseError as exc:
                _settled_partial(root, operation, exc, through.settle_login())
                if not as_json:
                    raise
                print(operations.as_json(operation, item, exc))
                return 2
            if as_json:
                print(operations.as_json(operation, item, relayed))
            return 0
        return _spec_open(root, args, through, spec_checkout)
    if args.command == "marker":  # spec 160: prints a pair, reads no config and no GitHub
        repo = args.item_repo or _known_origin(root)
        if repo is None:
            raise ReleaseError(f"{root} has no GitHub origin to read refs against; name the item's repo with -R")
        print(marker_render.render(args.kind, args.keys, repo))
        return 0
    if args.command == "leaks":  # reads no config: the private file and what is checked alone (spec 081)
        if args.leaks == "check":
            return _leaks_check(root, args, env, gh_capture or capture_gh, private_home, stdin or sys.stdin)
        return _leaks_push(root, args, env, gh_capture or capture_gh, private_home)
    if args.command in ("link", "unlink"):  # chains.py reads the checkout's config for its writes
        origin = _origin_repo(root)
        request = link.LinkRequest(
            args.command == "unlink",
            link.parse(args.item, origin),
            link.parse(args.child if args.child is not None else args.blocked_by, origin),
            args.child is not None,
            getattr(args, "product", False),
            getattr(args, "no_text", False),
        )
        both = (request.item, request.other)  # S-158-23: a link or unlink writes both items' relations
        bot = _bot_login(env, user_home, signer or Openssl(), api or UrllibApi())  # #3110, D-208
        settling = _settle_login(env, user_home, signer or Openssl(), api or UrllibApi())
        ran: list[subprocess.CompletedProcess[str]] = []
        running = chains or link.run_chains

        def recorded(cmd: list[str], cwd: Path) -> subprocess.CompletedProcess[str]:
            proc = running(cmd, cwd)
            ran.append(proc)
            return proc

        if args.json:  # spec 147: chains.py's one object, as spec 143's
            item = str(request.item)
            try:
                linked, error = link.run_json(request, root, recorded, bot)
                said = (("link", linked),) if error is None else (("link", linked), ("error", error))
                wrote = _link_wrote(request, linked)
                relation = operations.Done(None, False, False, extra=said, touched=both, wrote=wrote)
                linked_done = _settled(root, args.command, relation, settling)
            except ReleaseError as exc:
                print(operations.as_json(args.command, item, exc))
                return 2
            print(operations.as_json(args.command, item, linked_done))
            return 0
        code = link.run_link(request, root, recorded, bot)
        if code == 0:
            linked_as = str(_chains_state(args.command, ran[-1].stdout if ran else "")["link"])
            relation = operations.Done(None, False, False, touched=both, wrote=_link_wrote(request, linked_as))
            _settled(root, args.command, relation, settling)
        return code
    if args.command == "claim":  # spec 102: as `shipmill gh` would write, the App where app_id is set
        reach = _GhHub(api or UrllibApi(), signer or Openssl(), web or UrllibWeb())
        hub_of = claims or functools.partial(_claims_gh, environ=env, home=user_home, hub=reach)
        live = functools.partial(_live_graph, item_reading())
        return _claim(root, args, env, now or dt.datetime.now(dt.UTC), hub_of, live)
    if args.command == "usage":  # spec 157: the /usage probe and [agents] fanout_usage, no GitHub read
        return _usage(root, args.json, env, usage_run or run_auth_in)
    if args.command == "states":  # spec 129: this host's gate journals alone, no GitHub read, no write
        return _states(args, user_home, now or dt.datetime.now(dt.UTC))
    # spec 112: a person's read commands read as the App, with the read token in their reads alone
    person = _person_reads(state, read_runner, env, user_home, api or UrllibApi(), signer or Openssl())
    if args.command == "goals" or (args.command == "product" and args.product == "plans"):
        return _report_read(args, person.runner)  # spec 112: the wheel's script, passed through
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
    # #1314: in a gate session the maintainer is the gate's SHIPMILL_MAINTAINER, since `gh api
    # user` answers 403 under the App's token; a test that fakes the login without an environment
    # never reads the one it runs in
    maintainer = "" if login is not None and environ is None else env.get(roles.GATE_MAINTAINER, "")
    if args.command == "status":
        host = login or (lambda: host_login(root))
        hub_api, hub_signer = api or UrllibApi(), signer or Openssl()

        return _status(
            root,
            args,
            state or run_state,
            hub_api,
            hub_signer,
            host,
            home,
            gate_maintainer=maintainer,
            reads=person.state_runner,
            git_env=git_env,
        )
    if args.command == "items":  # spec 158: reads GitHub through the item cache, writes only the cache
        reading = item_reading()
        return _items_show(
            root,
            args,
            reading.reads,
            reading.rules_of,
            reading.clock,
            goal_reads or _goal_reads,
            reading.graphql_of,
            reading.login_of,
            reading.permission_of,
        )
    if args.command == "history":
        return _history(
            root,
            args,
            home if home is not None else Path.home(),
            now or dt.datetime.now(dt.UTC),
            job_loaded or loaded,
            env,
            pace or history_mod.Pace(time.sleep, history_mod.Stop()),
        )
    if args.command == "factory":
        hub_api, hub_signer = api or UrllibApi(), signer or Openssl()
        return _factory(root, args, state or run_state, hub_api, hub_signer, github, sessions, user_home)
    if args.command == "milestones":
        return _milestones(root, args, github)
    if args.command == "deprecations":  # reads GitHub only, never the checkout's config (spec 047)
        reads = deprecation_reads or deprecations_report.GhReads(state or run_state)
        return _deprecations(args, reads, user_home, today or dt.datetime.now(dt.UTC).date())
    if args.command == "roles":
        resolved = roles.resolve(roles.configured(root), login or (lambda: host_login(root)), maintainer)
        if args.json:
            sys.stdout.write(roles.as_json(resolved, refused.in_checkout(root)))
        else:
            sys.stdout.write(roles.flags(resolved) if args.flags else roles.text(resolved))
        return 0
    if args.command == "upgrade":
        written = _write_through(root, _settle_login(env, user_home, signer or Openssl(), api or UrllibApi()))
        return _upgrade(root, args, github or GhCli(root, through=written))
    if args.command == "product":
        return _product(root, args, HomeReach(api or UrllibApi(), signer or Openssl(), env, user_home))
    if args.command == "review" and args.review_command == "history":
        history_of = history_reads or (lambda top: review_history.GhReads(GhCli(top)))
        return _review_history(root, args, history_of, now or dt.datetime.now(dt.UTC))
    if args.command == "review":
        return _review(root, args)
    if args.command == "decide" and args.decide == "record":
        return _decide_record(root, args.json, record_reads or GhCli(root))
    if args.command == "decide":
        rules = rules_reader or (GhRules(root) if shutil.which("gh") is not None else None)
        return _decide(root, args, pulls or GhCli(root), record_reads or GhCli(root), rules)
    if args.command == "autonomy":
        return _autonomy(root, args.ref, args.json, github or GhCli(root))
    if args.command == "window":
        return _window(root, args.ref, args.json, graphql or (lambda: GhCli(root)), now or dt.datetime.now(dt.UTC))
    if args.command == "merge-checks":
        return _merge_checks(root, args, rules_reader or (GhRules(root) if shutil.which("gh") is not None else None))
    if args.command == "evals":
        if args.evals == "compare":
            return _evals_compare(args.base, args.head, frozenset(args.changed), args.tolerance)
        if args.evals == "explain":
            if args.traces is not None and not args.traces.is_dir():
                raise ReleaseError(f"--traces {args.traces}: no such directory")
            sys.stdout.write(evals.explain(evals.read_runs(args.result), args.traces, root))
            return 0
        return _evals(root, gate=args.gate)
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
                    f"next: create the {LAND_ENVIRONMENT} environment, limited to the default branch, with the App's"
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
            credential=lambda: job_credential(job_args, user_home, slug or "<owner/repo>"),
            launchd_job=job is not None,
            launchd_every=None if job is None else job_every(job),  # S-102-15
            downstream=downstream_reader or (GhReader(root) if has_gh else None),
            app=app_on_host(key, user_home, hub_signer, hub_api, lambda: dt.datetime.now(dt.UTC)),
            gate_cli=None if slug is None else (lambda: _gate_cli(root, slug, user_home)),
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
        readers = _GhReaders(
            merge_reader or _gh_reader,
            credit_reader or _credit_reader,
            stdin or sys.stdin,
            gh_capture or capture_gh,
            merge_gate or run_gate,
            private_home,
            feed,
            probe,
            tee,
        )
        # spec 117: the tick's state labels are written as `shipmill gh` writes
        through = _GhPath(_GhHub(api or UrllibApi(), signer or Openssl(), web or UrllibWeb()), env, user_home, readers)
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
        pusher = None if args.app_key is None else _land_app(root, args.app_key, env, api, signer)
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


def _gate_cli(root: Path, repo: str, home: Path) -> GateCli | None:
    """S-031-17: the version the repo's gate last ran as (None before one recorded it), with the
    fix for its install: its launchd job's, else uv's"""
    git = Git(root)
    if not git.ok("rev-parse", "--git-common-dir"):
        return None
    version = load_cli(state_dir(git) / CLI_RECORD)
    return None if version is None else gate_cli(version, read_job(repo, home), repo)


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
    confine = sandbox_for(git, args.slug, Path.home(), ledger=ledger) if args.sandbox else None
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
            host_dir(os.environ, Path.home()),
            rate_probe(bucket_env, real_gh, None if args.dry_run else Ledger(ledger_dir(os.environ, Path.home()))),
        ),
        reads=reads,
        precheck=gate_precheck(git, args.slug, state_dir(git), reads),  # spec 103; --every is read by nothing
        # spec 087, Per item: a sandboxed launch's item's labels, read as the tick reads (spec 093)
        grants=Deferred(lambda: GhCli(root, env=reads.env())) if args.sandbox else None,
        # spec 102: the claim refs, read as the tick reads (#2201) and written as `shipmill claim`
        # writes them, with --app-key's key
        claims=_gate_claims(root, args.slug, _gate_writes(through, args.app_key), args.dry_run, reads.env),
        # spec 157: a limit end's status comments, written as the claims are, with --app-key's key (S-157-6)
        progress=_gate_progress(root, args.slug, _gate_writes(through, args.app_key)),
        switched=switched,  # D-164
        # S-141-5: a dry run with --walk runs pr_gate.py once on every open pull request, as the tick reads
        verdicts=pr_gate_verdicts(args.slug, reads.env) if args.dry_run and args.walk else None,
        cache=item_cache.keep_listing,  # S-158-38: a real tick keeps its list read as the item cache's listing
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
        return inspect(KeySource.of(key), fs)
    return inspect(TokenSource.of(given, home), fs)


def _gate_credential(args: argparse.Namespace, home: Path, fs: TokenFs = TOKEN_FS) -> Credential:
    """The tick's credential: S-100-21, a key file without --sandbox refused before it is
    looked at (D-144); else _credential's"""
    if args.anthropic_api_key is not None and not args.sandbox:
        return unsandboxed(KeySource.of(args.anthropic_api_key), args.slug)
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


def _split_gh(argv: list[str]) -> tuple[list[str], list[str] | None]:
    """argv up to and including the gh command, and the arguments after it, which go to gh
    untouched (spec 012); None when the command isn't gh. Before a command only --repo PATH
    (or an abbreviation of it) takes a value"""
    index = 0
    while index < len(argv):
        arg = argv[index]
        if arg == "gh":
            return argv[: index + 1], argv[index + 1 :]
        if not arg.startswith("-") or arg == "--":
            return argv, None
        index += 2 if len(arg) > 2 and "--repo".startswith(arg) else 1
    return argv, None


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
        top, _, repos = _coordinator(root, args.slug, f"app-token {args.slug} --product")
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
    top = top or _unreadable_top(root) or root
    identity = gh_identity_of(top)
    app_id = identity.app_id
    if app_id is None:  # S-082-6: the repo's recorded choice, else the three choices
        if identity.identity is WriteAs.HOST:
            print(f'writes here go as the host\'s gh login: {top / CONFIG_PATH} sets [agents] identity = "host"')
            return 0
        repo = _refused_repo(top, top, _known_origin(top) if git.ok("rev-parse", "--show-toplevel") else None, None)
        if identity.identity is WriteAs.NONE:
            raise _owners_choice(repo)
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
    top = Path(git.run("rev-parse", "--show-toplevel").strip()) if readable else _unreadable_top(root)
    product = None if top is None else ProductConfig.load(top)
    if top is None or product is None or not product.component:
        return
    if not readable:
        raise ReleaseError(
            f"git can't read the checkout at {top}, a component of {product.home}, so its origin repo "
            f"can't be told; `git -C {top} status` names why"
        )
    product.refuse_outside(repo, _origin_repo(top), f"app-token {repo}")


def _coordinator(root: Path, repo: str, what: str) -> tuple[Path, tuple[str, ...], tuple[str, ...]]:
    """Spec 038: the home repo's checkout, the listed repos of repo's owner, and the repos one
    product token covers: those, plus the home repo when it has their owner (S-038-8, #1032).
    Exits 2 in a component (S-065-7), in a repo its own [product] names (S-038-3), and
    without [product] repos or with repo not listed (S-038-5, S-038-9); all before any token
    is minted"""
    if not is_plain_repo(repo):
        raise ReleaseError(f"{what} needs owner/name of letters, digits, '.', '-', or '_'; got {repo!r}")
    if not root.is_dir():
        raise ReleaseError(f"--repo {root} is not a folder")
    git = Git(root)
    if not git.ok("rev-parse", "--show-toplevel"):
        raise ReleaseError(
            f"{what} needs the product's home checkout, and git can't read {root}; `git -C {root} status` names why"
        )
    top = Path(git.run("rev-parse", "--show-toplevel").strip())
    product = ProductConfig.load(top)
    if product is None:
        raise ReleaseError(f"{what} needs [product] repos in {CONFIG_PATH}; {top} has no [product] table")
    product.refuse_product()
    origin = _known_origin(top)
    product.refuse_self(origin)
    listed = product.coordinated(repo, what)
    return top, listed, with_home(listed, origin)


@dataclass(frozen=True, slots=True)
class _Leading:
    """shipmill's own options before gh's first argument, and gh's arguments"""

    key: Path | None  # --app-key
    product: str | None  # --product
    as_host: bool  # --as-host (spec 037)
    gh_args: list[str]


def _leading(passed: list[str]) -> _Leading:
    """A leading --app-key PATH, --product OWNER/NAME (or --flag=value), and --as-host, in any
    order, are shipmill's, since gh has no such flags before its command; the rest goes to gh
    untouched, an --as-host after gh's first argument included"""
    key: Path | None = None
    product: str | None = None
    host = False
    rest = passed
    while rest:
        if rest[0] == AS_HOST:
            if host:
                raise ReleaseError(f"{AS_HOST} is given twice")
            host, rest = True, rest[1:]
            continue
        flag, equals, value = rest[0].partition("=")
        if flag not in ("--app-key", "--product"):
            break
        if not equals:
            if len(rest) < 2:
                need = "the App's private key, such as ~/.config/shipmill/app-123.pem"
                raise ReleaseError(f"--app-key needs {need}" if flag == "--app-key" else "--product needs OWNER/NAME")
            value, rest = rest[1], rest[2:]
        else:
            rest = rest[1:]
        if flag == "--app-key":
            if key is not None:
                raise ReleaseError("--app-key is given twice")
            key = Path(value).expanduser()
        else:
            if product is not None:
                raise ReleaseError("--product is given twice")
            product = value
    if host and key is not None:
        raise ReleaseError(
            f"{AS_HOST} runs gh as the host's login and --app-key names an App's key: pass one of them, not both"
        )
    if host and product is not None:
        raise ReleaseError(f"{AS_HOST} can't go with --product: the product's token comes from [agents] app_id's App")
    return _Leading(key, product, host, rest)


AS_HOST = "--as-host"


def _refused_repo(root: Path, top: Path | None, origin: str | None, gh_args: list[str] | None) -> str:
    """The repo a refused write names: gh's -R, else the checkout's origin, else its path, else
    the folder outside any checkout"""
    named = None if gh_args is None else repo_value(gh_args)
    return named or origin or (str(top) if top is not None else f"the folder {root} (no git checkout)")


def _owners_choice(repo: str) -> ReleaseError:
    """S-082-2, S-082-3, S-082-5, S-082-6: the exit 2 of a write in a repo whose [agents]
    identity = "none"; it recommends no other identity, since the owner already chose"""
    return ReleaseError(
        f'refusing a write to {repo}: {CONFIG_PATH} sets [agents] identity = "none", so this repo\'s owner chose '
        "that agents don't write to GitHub here\n"
        "shipmill wrote nothing: hand the text to a person, who posts it as themselves"
    )


def _host_write_refused(
    root: Path, top: Path | None, origin: str | None, config: bool, gh_args: list[str] | None
) -> ReleaseError:
    """S-037-1, S-037-2, S-082-4: the exit 2 of a write with no [agents] app_id and no recorded
    choice, which the call (--as-host) doesn't allow, naming the repo, the three choices, and
    the setup that records one; without gh_args (spec open's writes, S-053-7, S-082-5) no
    one-call line, since no one call allows a command of shipmill's own"""
    repo = _refused_repo(root, top, origin, gh_args)
    if top is None:
        why = f"the folder {root} is in no git checkout, so it has no {CONFIG_PATH} and no [agents] app_id"
    elif not config:
        why = f"{top} has no {CONFIG_PATH}, so no [agents] app_id"
    else:
        why = f"{CONFIG_PATH} sets no [agents] app_id"
    lines = [f"refusing a write to {repo} as the host's gh login: {why}", *identity_choices(repo)]
    if gh_args is not None:
        lines.append(f"allow this one call: {cli_command()} gh {AS_HOST} {shlex.join(gh_args)}")
    return ReleaseError("\n".join(lines))


def _unreadable_top(root: Path) -> Path | None:
    """The nearest folder at or above root holding a .git that git couldn't read (a worktree
    whose repo is gone, a checkout of dubious ownership); None outside any checkout. Its config
    still decides gh's identity, so git failing never reads as "no App" (D-14)"""
    return next((folder for folder in (root, *root.parents) if (folder / ".git").exists()), None)


@dataclass(frozen=True, slots=True)
class _GhHub:
    """How `shipmill gh` reaches GitHub besides gh: its REST API, openssl for the App's JWT, and
    github.com for a decider's token refresh (spec 051)"""

    api: Api
    signer: Signer
    web: Web


def _gh(
    root: Path,
    passed: list[str],
    hub: _GhHub,
    environ: Mapping[str, str],
    home: Path,
    runner: GhRunner,
    readers: _GhReaders,
    *,
    composed_relay: bool = False,
    composed_wait: bool = False,
    composed_record: bool = False,
    composed_pairs: ComposedPairs = NO_PAIRS,
    settles: bool = True,  # a status write settles its row (S-158-23); _through_gh says when not
) -> int:
    """Spec 012: gh as the App when the checkout's config sets [agents] app_id; gh's exit code.
    With app_id set any failure to get the token exits 2 and gh never runs (D-14), and so does
    --as-host. Without it (spec 037), a read runs as the host's login, and a write too when
    [agents] identity = "host" or the call passes --as-host; any other write exits 2 and gh
    never runs, and with identity = "none" a write exits 2 with the owner's choice, --as-host
    or not (spec 082). GH_TOKEN is never set but empty. A merge naming its head commit by less than its
    full SHA exits 2 before any token, in every mode (S-030-24). As the App, a merge of a pull
    request with a `never` zone or the needs-decision label exits 2 and gh never runs (S-030-13,
    S-030-23), and with [agents] author set, or without
    it the deprecated credit = "decider", it names who decided it (specs 049, 051). With author =
    "decider", `issue create`, `pr create`, and `pr merge` run with the decider's stored user
    access token, and as the App after one stderr line saying why when there is none; every
    other command runs as the App (spec 051). shipmill's own `--decided-in <n>` of `issue
    create` never reaches gh, in any mode. In every mode, the body a create writes ends with the agent
    marker, and one that can't be marked exits 2 and gh never runs; an edit's body carries it
    exactly when the record's current body does, read first with the same token, and one whose
    current body can't be read exits 2 and gh never edits (spec 050). As the App, a `pr create`,
    or `api`'s POST on `repos/<owner>/<repo>/pulls`, whose body's plan pr_gate.py's
    plan_problems refuses, by the default branch's docs/product.md, exits 2 before any token
    (S-055-17, `hold_plan`); so does one whose body's `Shipmill-Session:` and `Shipmill-Origin:`
    lines don't hold, and in a gate session a body with neither gets both (S-119-1, S-119-2,
    S-119-4, `origin_args`), and a pull request's body edit keeps its current lines (S-119-6).
    As the App, a merge runs the wheel's pr_gate.py after those holds,
    exits 2 unless it reads READY, and merges only the head it judged (S-055-1 to S-055-3,
    `hold_gate`); on QUEUED it first adds the base's [land.window] queued_label as the App, and
    a merge gh ran that exited 0 removes that label, as the App, when the pull request carries
    it (S-056-8). As the App, an `issue edit` or `pr edit` that adds needs-decision exits 2
    unless the item carries a question, and one that removes it unless a reply, a counted relay,
    or a withdrawn marker follows the newest question, read with the App's token before gh runs
    (#1312, `hold_label`); on a pull request it adds the label only under a question naming its
    current head (#1484). In every mode a body whose first line is the needs-decision marker or a
    decided marker, an edit writing a decided marker into a comment, and an allowing verdict exit 2
    before any token or gh, save the ones spec 150's operations composed, which pass
    composed_record (S-150-12, `hold_record_by_operation`); a write whose
    text holds a private term (to a public repo), a secret's value, or a known token format
    exits 2 right before gh would run
    (spec 081, `_leak_check`). shipmill's own `--status` of `issue|pr comment <n>` never reaches gh:
    refused from the args alone before any token (S-090-4), it reads the item's comments as the
    identity the write goes out as and turns the comment into the create, or the PATCH, of the
    writer's one status comment, which then runs every hold and check above (spec 090). In every
    mode a comment whose first line is a `Decision by` header exits 2 with RELAY_BY_OPERATION
    before any token or gh, save the relay an operation composed and read back, which passes
    composed_relay (S-143-8, S-150-13). In every mode a comment
    whose first line is a waits-on marker exits 2 with WAIT_BY_OPERATION before any token or gh,
    save the one `shipmill wait` composed, which passes composed_wait (S-147-10). In every mode a
    text holding a line that claims a moved kind of spec 160's grammar and fails it exits 2 with
    MARKER_MALFORMED before any token or gh (`hold_malformed_markers`), and a text, or an edit
    against the body it replaces, holding a pair of a kind no session writes exits 2 with
    WRITER_BY_OPERATION, save the kinds composed_pairs names, its operation's route's own, and the
    status comment's pair on a status write (S-160-3, `hold_writer_by_operation`). A status
    write's leak refusal is LEAK, naming the kinds of leak alone (S-147-2)"""
    api, signer = hub.api, hub.signer
    leading = _leading(passed)
    key = leading.key
    decided, gh_args = decided_in(leading.gh_args)  # S-051-7: before anything reads gh's args
    read = body_reader(readers.stdin)
    status, gh_args = status_write(gh_args, read)  # S-090-4: refused from the args alone, before any token
    route_args = gh_args  # S-158-37: the route as written, before shipmill rewrites its args
    if status is not None and leading.product is not None:
        raise ReleaseError(
            f"{status.what} --status is refused with --product: a status comment is written on the session's own "
            "repo's items (spec 090)"
        )
    if leading.product is not None:
        component = _component_checkout(root)
        if component is not None:  # spec 065: a component's read token; the home's path below is spec 038's
            reach = _ReadReach(api, signer, environ, home, readers.read)
            return _gh_component_read(component, leading.product, key, gh_args, reach)
        return _gh_product(
            root,
            leading.product,
            key,
            gh_args,
            read,
            api,
            signer,
            environ,
            home,
            runner,
            readers.current,
            readers.private_home,
            readers.feed,
            readers.stdin,
            readers.probe,
            composed_record=composed_record,
            composed_pairs=composed_pairs,
        )
    pairs = composed_pairs | STATUS_PAIRS if status is not None else composed_pairs  # spec 090: its own pair
    hold_short_head(gh_args)  # S-030-24: before any token, App or not; --product refuses a merge whole
    if not root.is_dir():  # a mistyped --repo must not read as a repo with no App
        raise ReleaseError(f"--repo {root} is not a folder")
    git = Git(root)
    readable = git.ok("rev-parse", "--show-toplevel")
    top = Path(git.run("rev-parse", "--show-toplevel").strip()) if readable else _unreadable_top(root)
    identity = GhIdentity(config=False) if top is None else gh_identity_of(top)
    app_id = identity.app_id
    if app_id is not None and leading.as_host:  # S-037-10: before any token, App or not (D-14)
        raise ReleaseError(
            f"{AS_HOST} is refused: {CONFIG_PATH} sets [agents] app_id, so a write here goes as the App or not at "
            "all (D-14); drop --as-host, or, without the App's key on this host, run plain gh as yourself (spec 033)"
        )
    product = None if top is None else ProductConfig.load(top)
    if top is not None and product is not None and readable:  # S-038-3: before any token, App or not
        product.refuse_self(_known_origin(top))
    if top is not None and product is not None and product.component:  # S-065-7: before any token, App or not
        if not readable:
            raise ReleaseError(
                f"git can't read the checkout at {top}, a component of {product.home}, so its origin repo "
                f"can't be told; `git -C {top} status` names why"
            )
        bundled = bundled_repo_flag(gh_args)
        if bundled is not None:
            raise ReleaseError(
                f"gh's {bundled} bundles -R with another flag, and this repo is a component of {product.home} "
                "([product] home), whose session writes only its origin repo (D-84); write -R owner/name on its "
                "own, so the repo it names can be checked"
            )
        named = named_repo(gh_args)
        if named is not None:
            product.refuse_outside(named, _origin_repo(top), f"gh's -R {named}")
    if top is None or app_id is None:
        if key is not None:
            raise ReleaseError(f"--app-key names an App's key, but no [agents] app_id is set in {CONFIG_PATH}")
        if not is_read(gh_args) and identity.identity is WriteAs.NONE:  # S-082-2, S-082-3: --as-host too
            origin = _known_origin(top) if top is not None and readable else None
            raise _owners_choice(_refused_repo(root, top, origin, gh_args))
        if not (is_read(gh_args) or identity.identity is WriteAs.HOST or leading.as_host):
            origin = _known_origin(top) if top is not None and readable else None
            raise _host_write_refused(root, top, origin, identity.config, gh_args)
        if status is not None:  # S-090-3: the host's login writes it, found among the item's comments
            binary, env = find_gh(environ), as_host(environ)
            origin = _known_origin(top) if top is not None and readable else None
            login = functools.partial(status_login, readers.current, binary, env, status)
            gh_args = _status_args(status, _gh_default(environ, origin), binary, env, readers.current, login)
        edit = body_edit(gh_args, read)
        # S-165-2: a session's issue gets the filed pair, an operation's record none
        gh_args = marked_args(gh_args, read, environ, operation=composed_record) if edit is None else gh_args
        hold_relay_by_operation(gh_args, composed_relay, edit)  # S-143-8, S-150-13: a relay goes through its operation
        hold_wait_by_operation(gh_args, composed_wait, edit)  # S-147-10: a wait goes through `shipmill wait`
        hold_record_by_operation(gh_args, composed_record, edit)  # S-150-12: a question, decided, or verdict too
        hold_writer_by_operation(gh_args, pairs, read)  # S-160-3: a kind no session writes goes through its operation
        hold_malformed_markers(gh_args, edit)  # spec 160: a malformed pair never reaches GitHub
        binary, env = find_gh(environ), as_host(environ)
        origin = _known_origin(top) if top is not None and readable else None
        if edit is not None:
            gh_args = edited_args(
                edit,
                _gh_default(environ, origin),
                binary,
                env,
                readers.current,
                composed_record=composed_record,
                composed=pairs,
            )
        sent = _Sent(gh_args, read, readers.stdin, top if readable else None, _gh_default(environ, origin))
        fed = _status_leak(
            status, lambda: _leak_check(sent, _Reach(binary, env, readers.current, readers.probe), readers.private_home)
        )
        budget = _gh_budget(environ, home, HOST)  # spec 114: the host login's bucket
        routed = settles and status is None and top is not None  # S-158-37: a hand-run route names its changes
        teed = routed and creates_issue(route_args)
        code, printed = _run_route(runner, readers, [str(binary), *gh_args], env, fed, budget, teed=teed)
        if settles and status is not None and code == 0 and top is not None:  # S-158-23: progress's other adapter
            _status_settled(top, status, _gh_default(environ, origin), _settle_login(environ, home, signer, api))
        if routed and top is not None:
            route = _RouteRun(route_args, _gh_default(environ, origin), code, printed)
            _route_settled(top, route, _settle_login(environ, home, signer, api))
        return code
    if not readable:
        raise ReleaseError(
            f"git can't read the checkout at {top}, which sets [agents] app_id, so the App's token can't be had; "
            f"`git -C {top} status` names why"
        )
    repo = named_repo(gh_args) or _origin_repo(top)
    if status is not None and status.repo is not None:  # S-090-1: a URL's repo is the one written
        repo = status.repo
    if repo is None:
        raise ReleaseError(f"{top}'s origin isn't a GitHub repo; name the repo with gh's -R owner/name")
    app_bucket = Bucket.app(app_id, repo.partition("/")[0])  # S-155-3: named beside the App's token
    merge = merge_of(gh_args)
    trailer = identity.trailer  # S-051-3, S-051-4: author, else the deprecated credit; None: as before (S-051-2)
    if merge is not None and gh_args[0] == "api":  # S-049-10, S-119-9: before any token
        why = (
            f"[agents] app_id in {CONFIG_PATH}, and a merge through the API can't write its "
            "Shipmill-Session and Shipmill-Origin trailers (spec 119)"
            if trailer is None
            else f"{trailer} in {CONFIG_PATH}, and a merge through the API leaves out who decided it (spec 049)"
        )
        raise ReleaseError(  # S-072-7: the command names the method [agents] merge does
            f"{merge.command} is refused: {why}; run `{cli_command()} gh pr merge {merge.number} "
            f"--{identity.merge_method}` instead"
        )
    binary = find_gh(environ)
    cache = state_dir(Git(top)) / CACHE
    # S-033-11: the key at --app-key, else SHIPMILL_APP_KEY, else the default path; none there
    # exits 2 before any token, cached or not, and gh never runs (D-14)
    path = require_key(key or session_key(app_id, environ, home))
    # the App's bot login, read once however many readers ask for it
    bot_login = functools.cache(functools.partial(app_login(signer, api), app_id, path))
    token: str | None = None
    if status is not None:  # S-090-3: as the App, its bot's status comment, found with the App's token
        token = _gh_token(cache, repo, app_id, path, hub)
        default = _gh_default(environ, _known_origin(top))
        gh_args = _status_args(
            status, default, binary, as_app(environ, token, app_bucket.name), readers.current, bot_login
        )
    # spec 050: before any token; a merge's args pass as given, and an edit's wait for its record
    edit = body_edit(gh_args, read)
    # S-165-2: a session's issue gets the filed pair, an operation's record none
    gh_args = marked_args(gh_args, read, environ, operation=composed_record) if edit is None else gh_args
    hold_relay_by_operation(gh_args, composed_relay, edit)  # S-143-8, S-150-13: a relay goes through its operation
    hold_wait_by_operation(gh_args, composed_wait, edit)  # S-147-10: a wait goes through `shipmill wait`
    hold_record_by_operation(gh_args, composed_record, edit)  # S-150-12: a question, decided, or verdict too
    hold_writer_by_operation(gh_args, pairs, read)  # S-160-3: a kind no session writes goes through its operation
    hold_malformed_markers(gh_args, edit)  # spec 160: a malformed pair never reaches GitHub
    hold_plan(top, gh_args, repo)  # S-055-17: `pr create` and the api's create, before any token, so gh never runs
    gh_args = origin_args(gh_args, environ)  # S-119-1, S-119-2, S-119-4: before any token, so gh never runs
    labelled = label_edit(gh_args)  # #1312: read from the args before any token, checked once it is had
    if token is None:
        token = _gh_token(cache, repo, app_id, path, hub)
    if edit is not None:
        default = _gh_default(environ, _known_origin(top))
        # S-119-6: a pull request's body edit keeps its origin lines
        gh_args = edited_args(
            edit,
            default,
            binary,
            as_app(environ, token, app_bucket.name),
            readers.current,
            composed_record=composed_record,
            composed=pairs,
            keep_origin=True,
        )
    closing = issue_close(gh_args)
    if closing is not None:  # #1313: as the App, no parent closes over a person's open sub-issue
        hold_close(
            closing,
            _gh_default(environ, _known_origin(top)),
            binary,
            as_app(environ, token, app_bucket.name),
            readers.current,
        )
    env = as_app(environ, token, app_bucket.name)
    if labelled is not None:  # #1312: as the App, before gh runs, by triage_state.py's readers
        hold_label(labelled, _gh_default(environ, _known_origin(top)), binary, env, readers.current, bot_login)
    app = functools.partial(_app_login, bot_login, trailer) if trailer else None
    assisted = identity.author is Author.DECIDER  # whose trailer is set (S-051-3)
    held: _Held | None = None
    if merge is not None:
        held = _hold_never(top, merge, gh_args, identity.merge, env, binary, readers.merge)
        pull = held.repo, held.number
        # S-055-1 to S-055-3: after the holds above, with the App's token, before any author's
        try:
            gh_args = hold_gate(
                merge, held.number, held.repo, top, _gate_login(merge, bot_login), gh_args, env, readers.gate
            )
        except Queued as exc:  # S-056-8: labelled queued_label as the App, and still refused
            _queue(held, exc, binary, env, readers.current)
            raise
        # spec 049's records and spec 119's origin read the pull request once, as the App
        record = _merge_record(top, pull, gh_args, env, binary, readers, trailer is not None)
        provenance = _provenance(record, gh_args)
        if trailer is not None and app is not None:
            credit = _merge_credit(record, app, assisted)
            author = _AsApp(dict(env))
            if assisted:  # S-051-7: the pull request's deciders, by spec 049
                found = [] if credit is None else credit.found
                author = _as_decider(
                    found, f"no trusted person decided pull request #{pull[1]}", app_id, home, hub, env
                )
            if credit is not None:
                bot = None
                # S-051-11, D-170: the App's bot on a merge commit, whose author GitHub makes the person
                # merging; on a squash only when the App, which GitHub makes its author, didn't open it
                merge_commit = named_method(gh_args) is MergeMethod.MERGE
                if author.writer is not None and (merge_commit or not opened_by(credit.record, app())):
                    try:
                        bot = _bot_account(app(), app_id, api, token, author.writer.login)
                    except AsApp as exc:  # S-051-9: as the App, with autonomous mode's trailer
                        author = _AsApp(dict(env), None, f"author: the App; {exc}")
                gh_args = _credit(gh_args, credit, readers, trailer, identity.merge_method, author.writer, bot)
            author.say()
            env = author.env
        if record is not None and provenance is not None:  # S-119-7: after any credit trailer
            gh_args = with_body(gh_args, with_origin(_merge_base(gh_args, record, readers), provenance))
    elif assisted and app is not None and write_command(gh_args) in (ISSUE_CREATE, PR_CREATE):
        credit_reads = readers.credit(top, binary, {**env, "GH_REPO": repo})
        found, none = _create_deciders(credit_reads, gh_args, decided, repo, app)
        author = _as_decider(found, none, app_id, home, hub, env)
        if author.writer is not None:  # S-051-10: the marker kept, and the line naming whose decision it was
            gh_args = person_args(gh_args, author.writer.login.value)
        author.say()
        env = author.env
    # spec 081: the text as gh would send it, the repo's visibility read as the App
    sent = _Sent(gh_args, read, readers.stdin, top, _gh_default(environ, _known_origin(top)))
    fed = _status_leak(
        status,
        lambda: _leak_check(
            sent,
            _Reach(binary, as_app(environ, token, app_bucket.name), readers.current, readers.probe),
            readers.private_home,
        ),
    )
    # S-051-12: every other command as the App
    # spec 114: the App's bucket on the repo's owner; a decider's own token spends none of shipmill's
    as_the_app = env.get("GH_TOKEN") == token
    budget = _gh_budget(environ, home, Bucket.app(app_id, repo.partition("/")[0]))
    routed = settles and status is None  # S-158-37: a hand-run route names its changes
    argv = [str(binary), *gh_args]
    teed = routed and creates_issue(route_args)
    code, printed = _run_route(runner, readers, argv, env, fed, budget if as_the_app else None, teed=teed)
    if held is not None and code == 0:  # S-056-8: as the App, whoever the merge went out as
        _unqueue(held, binary, as_app(environ, token, app_bucket.name), readers.current)
    if settles and status is not None and code == 0:  # S-158-23: progress's other adapter
        _status_settled(top, status, repo, _settle_login(environ, home, signer, api))
    if routed:
        route = _RouteRun(route_args, _gh_default(environ, _known_origin(top)), code, printed)
        _route_settled(top, route, _settle_login(environ, home, signer, api))
    return code


def _run_route(
    runner: GhRunner,
    readers: _GhReaders,
    argv: list[str],
    env: Mapping[str, str],
    stdin: bytes | None,
    budget: _GhBudget | None,
    *,
    teed: bool,
) -> tuple[int, str]:
    """gh run as `_run_checked` runs it, its exit code and, for a write whose output names its
    item (`issue create`, S-158-37), its stdout, read through readers.tee; else no output"""
    if not teed:
        return _run_checked(runner, readers.feed, argv, env, stdin, budget), ""
    if budget is not None:
        priority = priority_of(argv[1:], Priority.SESSION, env)
        refused = admit(budget.ledger, budget.bucket, priority, argv[1:], lambda: None, Clock())
        if refused is not None:
            return refused, ""
    return readers.tee(argv, env, stdin)


@dataclass(frozen=True, slots=True)
class _RouteRun:
    """S-158-37: a hand-run route gh ran: its args as written, the repo gh works on when they
    name none, gh's exit code, and what it printed when it was read (an `issue create`'s URL)"""

    args: Sequence[str]
    default: str | None
    code: int
    printed: str


def _route_settled(top: Path, route: _RouteRun, login: _SettleLogin) -> None:
    """S-158-37, spec 158 section 11: a hand-run `shipmill gh` route's writes go through the shared
    path an operation's `Done` takes: the changes its args and gh's output name (`route_write`) are
    applied and the rows it touched dropped. A write gh reported failed may still have gone
    through (#2490), so it drops the rows it touched and, where it would have moved the kept
    listing, the listing too, naming no change. A checkout with no item cache yet holds no row or
    listing to follow, so none is made (S-038-4)"""
    folder = item_cache.state_folder(top)
    if folder is None or not (folder / item_cache.NAME).exists():
        return
    found = route_write(route.args, route.default, route.printed)
    wrote, unlisted = found.wrote, found.unlisted
    if route.code != 0:
        moved = (ref.repo for change in found.wrote for ref in model.changed(change))
        wrote, unlisted = (), tuple(dict.fromkeys((*unlisted, *moved)))
    done = operations.Done(None, False, False, touched=found.touched, wrote=wrote)
    _follow(top, "shipmill gh", done, login, unlisted=unlisted, texts=found.texts)


def _status_settled(top: Path, status: StatusWrite, default: str | None, login: _SettleLogin) -> None:
    """S-158-23: `gh issue|pr comment <n> --status` is `shipmill progress`'s adapter through `shipmill
    gh`: once it wrote, the item's row goes through the same shared path as the operation's `Done`"""
    written = model.ItemRef(status.target(default), status.number)
    _settled(top, "progress", operations.Done(None, False, False, touched=(written,)), login)


def _status_leak(status: StatusWrite | None, check: Callable[[], bytes | None]) -> bytes | None:
    """check's answer; a status write's leak refusal as LEAK, naming the kinds of leak and never
    the term or the value (S-147-2, D-94). Any other write's refusal is the leak check's own"""
    try:
        return check()
    except LeakRefused as exc:
        if status is None:
            raise
        kinds = ", ".join(exc.kinds) or "a leak"
        raise operations.refuse(
            operations.Code.LEAK,
            f"{status.what} {status.number} --status is refused: the leak check found {kinds} in its text (D-94); "
            f"nothing was written. Run `{cli_command()} leaks check` on the text to see where",
        ) from None


def _vetted(top: Path, path: _GhPath, gh_args: list[str], repo: str, what: str) -> list[operations.Refusal]:
    """S-147-2, S-147-7: the leak check `shipmill gh` would run on gh_args, a comment an
    operation composed, run before the operation's first write: LEAK naming the kinds of leak
    alone (D-94), none when the text may go"""
    readers = path.readers
    sent = _Sent(gh_args, body_reader(readers.stdin), readers.stdin, top, repo)
    reach = _Reach(find_gh(path.environ), as_host(path.environ), readers.current, readers.probe)
    try:
        _leak_check(sent, reach, readers.private_home)
    except LeakRefused as exc:
        kinds = ", ".join(exc.kinds) or "a leak"
        return [
            operations.Refusal(
                operations.Code.LEAK,
                f"{what} is refused: the leak check found {kinds} in the comment it would write (D-94); nothing was "
                f"written. Run `{cli_command()} leaks check` on the text to see where",
            )
        ]
    return []


def _gh_token(cache: Path, repo: str, app_id: int, path: Path, hub: _GhHub) -> str:
    """The App's installation token for repo (spec 012); one not installed there exits 2 naming
    the install command"""
    try:
        return app_token(cache, repo, app_id, path, dt.datetime.now(dt.UTC), hub.signer, hub.api)
    except NotInstalled as exc:
        raise ReleaseError(f"{exc}; install it with `{cli_command()} app-install {repo}`") from None


def _status_args(
    status: StatusWrite,
    default: str | None,
    binary: Path,
    env: Mapping[str, str],
    capture: GhCapture,
    login: Callable[[], str],
) -> list[str]:
    """Spec 090: gh's args for a status write, once the item's comments are read with env, the
    identity the write goes out as, whose login login reads: the PATCH of its status comment, or
    the create of one, its body `status_body` at the clock's time. A login or comments that can't
    be read exit 2 before any write"""
    repo = status.target(default)
    try:
        writer = login()
    except ReleaseError as exc:
        raise ReleaseError(
            f"{status.what} {status.number} --status is refused: the login it writes as, whose status comment it "
            f"edits, can't be read: {exc}"
        ) from None
    comments = status_comments(capture, binary, env, status, repo)
    return status_args(status, repo, writer, comments, status_body(status.text, dt.datetime.now(dt.UTC)))


@dataclass(frozen=True, slots=True)
class _Held:
    """The pull request a merge names, once the holds of spec 030 let it through: its repo and
    number, the base's [land.window] queued_label (None without the section), and that label as
    the pull request carries it (None when it doesn't), for S-056-8"""

    repo: str
    number: int
    queued_label: str | None
    carried: str | None


def _queue(held: _Held, refused: Queued, binary: Path, env: Mapping[str, str], current: GhCapture) -> None:
    """S-056-8: add queued_label to the pull request pr_gate.py read QUEUED, with the App's env;
    nothing when it carries it already. The merge stays refused either way: a label that can't
    be added says so beside the refusal"""
    label = held.queued_label
    if label is None or held.carried is not None:
        return
    code, _ = current([str(binary), *label_args(held.repo, held.number, label)], env)
    if code != 0:  # still GATE_QUEUED (S-154-3), now with the label's step the caller's own
        add = f"{cli_command()} gh pr edit {held.number} -R {held.repo} --add-label {label}"
        raise operations.refuse(
            operations.Code.GATE_QUEUED,
            f"{refused}\nand adding {label} to #{held.number} failed (gh exited {code}), so the land window's "
            f"queue doesn't list it; add it with `{add}`",
            add,
        ) from None


def _unqueue(held: _Held, binary: Path, env: Mapping[str, str], current: GhCapture) -> None:
    """S-056-8: remove queued_label, with the App's env, from the pull request a merge exited 0
    on; nothing when it doesn't carry it. One that can't be removed exits 2 naming the merge as
    done, so nothing merges it again"""
    if held.carried is None:
        return
    code, _ = current([str(binary), *unlabel_args(held.repo, held.number, held.carried)], env)
    if code != 0:
        raise ReleaseError(
            f"the merge of #{held.number} in {held.repo} went through, but removing its {held.carried} label failed "
            f"(gh exited {code}), so the land window's queue still lists it; remove it with "
            f"`{cli_command()} gh pr edit {held.number} -R {held.repo} --remove-label {held.carried}`"
        )


def _create_deciders(
    reads: CreditReads, gh_args: list[str], decided: int | None, repo: str, app: Callable[[], str]
) -> tuple[list[Named], str]:
    """S-051-7: the deciders of `gh issue create` (the record --decided-in names: a pull
    request's by spec 049, an issue's and its parent's by its sources 2 to 4) or of `gh pr
    create` (those of the issues of repo its body closes, and their parents), and why there
    are none, for the stderr line. A record that can't be read names none, so the write goes
    as the App, never as the host's login"""
    try:
        if write_command(gh_args) == PR_CREATE:
            numbers = closed_by(created_body(gh_args), repo)
            if not numbers:
                return [], "the pull request's body closes no issue of the repo"
            issues = [issue for issue in map(reads.credit_issue, numbers) if issue is not None]
            listed = ", ".join(f"#{n}" for n in numbers)
            return issue_deciders(reads, with_parents(issues), app()), f"no trusted person decided {listed}"
        if decided is None:
            return [], f"no {DECIDED_IN} names the issue or pull request that decided it"
        issue = reads.credit_issue(decided)
        if issue is None:
            found = deciders(reads, reads.credit_pull(decided), app())
            return found, f"no trusted person decided pull request #{decided}"
        return issue_deciders(reads, with_parents([issue]), app()), f"no trusted person decided #{decided}"
    except ReleaseError as exc:
        return [], f"its decider can't be read: {exc}"


@dataclass(frozen=True, slots=True)
class _AsApp:
    """Whom a write goes out as (spec 051): gh's env, the person written as (None: the App),
    and the stderr line saying so (None: autonomous mode, which says nothing). The line never
    holds a token"""

    env: dict[str, str]
    writer: Writer | None = None
    line: str | None = None

    def say(self) -> None:
        if self.line is not None:
            print(self.line, file=sys.stderr)


def _as_decider(
    found: Sequence[Named], none: str, app_id: int, home: Path, hub: _GhHub, env: Mapping[str, str]
) -> _AsApp:
    """S-051-7 to S-051-9: gh's env as the first decider found, with their stored user access
    token, refreshed when it has expired, and the line naming them and why; env, the App's,
    with the line saying why when there is no decider (none) or no token of theirs GitHub takes"""
    if not found:
        return _AsApp(dict(env), None, f"author: the App; {none}")
    first = found[0]
    try:
        login = UserLogin(first.person.login)
    except ReleaseError:  # a login no user can have stores no token
        return _AsApp(dict(env), None, f"author: the App; `@{first.person.login}` is no user who can run app-login")
    try:
        writer = decider_token(app_id, login, home, hub.api, hub.web, dt.datetime.now(dt.UTC))
    except AsApp as exc:
        return _AsApp(dict(env), None, f"author: the App; {exc}")
    return _AsApp(as_person(env, writer.token.access_token), writer, f"author: `@{login}`, who {first.why}")


def _bot_account(login: str, app_id: int, api: Api, token: str, decider: UserLogin) -> Account:
    """S-051-11: the App's bot account, `<slug>[bot]`, its id read from GET /users/<slug>[bot]
    with the App's installation token (#1034), named by its login alone in the merge's
    Co-authored-by. Raises AsApp, naming the decider in a code span (D-61), when it can't be
    read, since a merge written as a person names the App"""
    try:
        return Account(bot_id(login.removesuffix("[bot]"), app_id, api, token), login, None)
    except ReleaseError as exc:
        raise AsApp(
            f"a merge as `@{decider}` names the App's bot {login} in Co-authored-by, whose user id can't be read: {exc}"
        ) from None


@dataclass(frozen=True, slots=True)
class _GhReaders:
    """What `shipmill gh` reads besides gh's arguments: the pull request a merge names (spec
    030), its deciders (spec 049), stdin, for a `--body-file -`, and an edit's current body
    through gh (spec 050), the pr_gate.py a merge as the App runs (spec 055), and the home whose
    ~/.config/shipmill/private.toml the leak check reads, and the runner that feeds gh the stdin
    it read (spec 081), and the gh whose stderr a read keeps when its 404 is an expected answer
    (#2067)"""

    merge: MergeReader
    credit: CreditReader
    stdin: TextIO
    current: GhCapture
    gate: GateRun
    private_home: Path
    feed: GhFeed
    probe: GhProbe
    tee: GhTee = tee_gh  # S-158-37: a create's gh, whose printed URL names the item it filed
    read: GhRunner = run_routed  # S-166-28: a component's --product read, through forge.call


def _credit_reader(top: Path, binary: Path, env: Mapping[str, str]) -> CreditReads:
    """The records a merge's credit reads, through the gh shipmill runs, with its env"""
    return GhCli(top, gh=str(binary), env=env)


def _app_login(login: Callable[[], str], trailer: str) -> str:
    """The App's bot login, whose comments alone ask and relay a decision (S-049-4); exit 2
    when it can't be read, since the credit can't then tell the App from another bot. trailer
    names the setting that asked for the credit"""
    try:
        return login()
    except ReleaseError as exc:
        raise ReleaseError(
            f"{trailer} in {CONFIG_PATH} needs the App's bot login, which can't be read: {exc}"
        ) from None


def _gate_login(merge: Merge, login: Callable[[], str]) -> str:
    """S-055-1: the App's bot login pr_gate.py reads the agents' pull requests by; exit 2 when it
    can't be read, so the merge fails closed"""
    try:
        return login()
    except ReleaseError as exc:  # S-154-3: a read that failed (S-143-5)
        raise operations.refuse(
            operations.Code.FAILED,
            f"{merge.command} is refused: pr_gate.py needs the App's bot login, which can't be read: {exc}",
        ) from None


@dataclass(frozen=True, slots=True)
class _MergeRecord:
    """The pull request a merge names, as spec 049 and spec 119 read it: its number, the reads
    of its records, and the pull request itself"""

    number: int
    reads: CreditReads
    record: Pull


@dataclass(frozen=True, slots=True)
class _MergeCredit:
    """What spec 049 read of a merge's pull request: its records and its deciders, in order"""

    number: int
    reads: CreditReads
    record: Pull
    found: list[Named]


def _origin_merge(gh_args: Sequence[str]) -> bool:
    """S-119-7: whether gh writes a body for the merge, so spec 119 writes its origin there: a
    `--squash` or `--merge` that doesn't only turn auto-merge off"""
    flags = merge_flags(gh_args)
    return not flags.disable_auto and flags.method in ORIGIN_METHODS


def _merge_record(
    top: Path,
    pull: tuple[str, int],
    gh_args: list[str],
    env: Mapping[str, str],
    binary: Path,
    readers: _GhReaders,
    credit: bool,
) -> _MergeRecord | None:
    """The pull request (repo, number) of `gh pr merge`, read with env, the App's, when spec 049
    credits it (credit) or spec 119 writes its origin (_origin_merge); None for a rebase (spec
    026 refuses it) and for --disable-auto, which read none, and for a merge naming no method
    with the credit off"""
    repo, number = pull
    flags = merge_flags(gh_args)
    if flags.disable_auto or flags.method == "rebase" or not (credit or _origin_merge(gh_args)):
        return None
    reads = readers.credit(top, binary, {**env, "GH_REPO": repo})
    return _MergeRecord(number, reads, reads.credit_pull(number))


def _merge_credit(record: _MergeRecord | None, app: Callable[[], str], assisted: bool) -> _MergeCredit | None:
    """Spec 049: the records and deciders of the merge's pull request; None when none was read.
    app reads the App's bot login, once the merge's records are read. In assisted mode
    (S-051-11, D-133) the deciders keep the pull request's author, so its decider is named
    whoever opened it"""
    if record is None:
        return None
    found = deciders(record.reads, record.record, app(), keep_author=assisted)
    return _MergeCredit(record.number, record.reads, record.record, found)


def _merge_base(gh_args: list[str], record: _MergeRecord, readers: _GhReaders) -> str:
    """The body a `--squash` or `--merge` would have had: the one given by --body or
    --body-file, else the one GitHub writes for the repo's setting (S-049-8)"""
    flags = merge_flags(gh_args)
    if flags.body is not None:
        return flags.body
    if flags.body_file is not None:
        return readers.stdin.read() if flags.body_file == "-" else _body_file(flags.body_file)
    squash = flags.method == "squash"
    messages = record.reads.credit_messages()
    setting = messages.squash if squash else messages.merge
    return default_body(setting, record.record, record.reads.credit_commits(record.number), squash)


def _provenance(record: _MergeRecord | None, gh_args: Sequence[str]) -> Provenance | None:
    """S-119-8: the origin a `--squash` or `--merge` writes, read from its pull request, with the
    stderr line when it reads as unknown, said before any other; None for any other merge, which
    gets no body. gh then runs with one `--body`, the body it would have had (any credit's in
    it) less its last paragraph's origin lines and with these two in its trailer block, and
    --subject and every other argument as given (S-119-7)"""
    if record is None or not _origin_merge(gh_args):
        return None
    provenance, unknown = merge_origin(record.record)
    if unknown is not None:
        print(unknown, file=sys.stderr)
    return provenance


def _credit(
    gh_args: list[str],
    credit: _MergeCredit,
    readers: _GhReaders,
    trailer: str,
    method: MergeMethod,
    writer: Writer | None,
    bot: Account | None,
) -> list[str]:
    """Spec 049: gh's arguments for the merge credit read, with one `--body` in place of any
    given, the body it would have had followed by a Co-authored-by trailer for each decider it
    doesn't name yet, and one stderr line per decider; unchanged when no record names one.
    trailer names the setting that asked for the credit (spec 051), and method the one
    [agents] merge names, which a merge naming none is told to add (S-072-7). Written as a person
    (writer, S-051-11), a squash's author is the pull request's opener and a merge commit's the
    writer, as GitHub writes them (D-133, D-170), so the trailers name every decider, the writer
    first, and then the App's bot (bot, None on a squash the App opened); as the App, the
    deciders but the pull request's author, as autonomous mode names them"""
    number, reads, record, found = credit.number, credit.reads, credit.record, credit.found
    if writer is None:  # S-051-9: autonomous mode's trailers, even when assisted mode kept the author
        found = [n for n in found if n.person.login.lower() != record.author.login.lower()]
    if not found:
        return gh_args
    flags = merge_flags(gh_args)
    if flags.method is None and flags.body is None and flags.body_file is None:
        add = "--merge" if method is MergeMethod.MERGE else "--squash (or --merge for a stack's base, D-96)"
        raise ReleaseError(
            f"gh pr merge names no method, and {trailer} in {CONFIG_PATH} needs it to write the "
            f"body GitHub would: add {add}"
        )
    base = _merge_base(gh_args, _MergeRecord(number, reads, record), readers)
    if _origin_merge(gh_args):  # S-119-7: the origin lines go after the credit, so none stays above it
        base = without_origin(base)
    accounts = [reads.credit_account(named.person.login) for named in found]
    for named in found:  # S-049-9: a code span, so no email goes out for it (D-61)
        print(f"credit: `@{named.person.login}` {named.why}", file=sys.stderr)
    if writer is not None and bot is not None:  # S-051-11: the App's bot, last
        accounts.append(bot)
    body = credited_body(base, accounts)
    # stdin is read to its end, so gh can't read it again; and the origin (S-119-7) is written on
    # this body, so neither the setting nor the commits are read a second time for it
    if body is None and (flags.body_file == "-" or _origin_merge(gh_args)):
        body = base
    credited = gh_args if body is None else with_body(gh_args, body)
    return credited if writer is None else without_author_email(credited)


def _body_file(path: str) -> str:
    try:
        return Path(path).read_text(encoding="utf-8")
    except OSError as exc:
        raise ReleaseError(f"gh pr merge's --body-file {path} can't be read: {exc.strerror}") from None


def _gh_reader(top: Path, binary: Path, env: Mapping[str, str]) -> MergeReads:
    """The pull request a merge names, read through the gh shipmill runs, with its env"""
    return GhCli(top, gh=str(binary), env=env)


def _hold_never(
    top: Path,
    merge: Merge,
    gh_args: Sequence[str],
    setting: MergeMethod | None,
    env: Mapping[str, str],
    binary: Path,
    reader: MergeReader,
) -> _Held:
    """S-030-13: a merge of a pull request whose classification, by the levels at origin/HEAD,
    has a `never` zone exits 2, naming the zone and the maintainer's hand merge; approval in
    chat changes nothing, since nothing here reads it (D-48). S-030-23: so does one labelled
    needs-decision, whose question waits on an answer (D-21, D-49), read in the same call.
    S-072-6: so does one naming a method the repo's settings don't allow, setting being
    [agents] merge (None without the key). Read with the App's token, in the checkout's own
    repo only, whose levels it holds. The pull request held, with the queued_label of the same
    base's [land.window] (spec 056)"""
    origin = _origin_repo(top)
    if origin is None:
        raise operations.refuse(  # S-154-3
            operations.Code.LEVELS_UNREADABLE,
            f"{top}'s origin isn't a GitHub repo, so {merge.command}'s pull request can't be classified",
        )
    gh_repo = env.get("GH_REPO")  # [HOST/]OWNER/REPO, as gh reads it
    target = merge.target(origin if not gh_repo else named_repo(["-R", gh_repo]) or origin)
    reads: MergeReads = reader(top, binary, {**env, "GH_REPO": target})
    number = merge.number
    if number is None:
        target, number = pull_url(reads.pull_of(merge.selector))
    if target.lower() != origin.lower():
        raise operations.refuse(  # S-154-3
            operations.Code.MERGE_OTHER_REPO,
            f"{merge.command} names a pull request in {target}, and the levels that decide who merges it are "
            f"{target}'s: merge it from a checkout of {target}, whose origin it is (spec 030); this one's is {origin}",
        )
    git = Git(top)
    if not git.ok("rev-parse", "--verify", "--quiet", f"{DEFAULT_REF}^{{commit}}"):
        set_head = f"git -C {top} remote set-head origin --auto"
        raise operations.refuse(  # S-154-3
            operations.Code.LEVELS_UNREADABLE,
            f"{DEFAULT_REF} is not set in {top}, so the levels that decide who merges #{number} can't be read: run "
            f"`{set_head}`",
            set_head,
        )
    if git.show(DEFAULT_REF, CONFIG_PATH.as_posix()) is None:
        raise operations.refuse(  # S-154-3: the config lands only through the maintainer's merge
            operations.Code.LEVELS_UNREADABLE,
            f"{DEFAULT_REF} has no {CONFIG_PATH}, so the levels that decide who merges #{number} can't be read: land "
            f"the config on the default branch through a pull request the maintainer merges, then run "
            f"`git -C {top} fetch origin`",
            None,
            operations.Next.MAINTAINER,
        )
    change = reads.pull_change(number)
    if DECISION_LABEL in model.Labels.of(change.labels):  # S-030-23, D-21, D-49, S-151-7
        raise operations.refuse(  # S-154-3
            operations.Code.DECISION_LABELLED,
            f"{merge.command} is refused: #{number} in {target} is labelled {DECISION_LABEL}, so its question still "
            "waits on an answer; answer its question and remove the label first, then merge (D-21, D-49)",
            None,
            operations.Next.MAINTAINER,
        )
    base = Base.read(git, DEFAULT_REF)
    found = classify_change(base, reads, change)
    never = [z for z in found.zones if z.level is decide.Level.NEVER]
    if never:
        zones = "; ".join(f"{z.zone.value}: {z.reason}" for z in never)
        raise operations.refuse(  # S-154-3
            operations.Code.ZONE_NEVER,
            f"{merge.command} is refused: #{number} in {target} has a never zone ({zones}), so only the maintainer "
            "merges it, by hand; an approval in chat doesn't change that (spec 030, D-48). Assign it to the "
            "maintainer and leave it",
            None,
            operations.Next.MAINTAINER,
            "S-030-13",
        )
    if named_method(gh_args) is not None:  # S-072-6: the repo's settings read only for a named method
        hold_method(merge, gh_args, reads.merge_methods(), setting)
    window = base.policy.land_window
    if window is None:
        return _Held(target, number, None, None)
    label = window.queued_label
    carried = next((name for name in change.labels if model.LabelName(name) == model.LabelName(label)), None)
    return _Held(target, number, label, carried)


def _gh_product(
    root: Path,
    coordinated: str,
    key: Path | None,
    gh_args: list[str],
    read: BodyRead,
    api: Api,
    signer: Signer,
    environ: Mapping[str, str],
    home: Path,
    runner: GhRunner,
    current: GhCapture,
    private_home: Path,
    feed: GhFeed,
    stdin: TextIO,
    probe: GhProbe,
    *,
    composed_record: bool = False,
    composed_pairs: ComposedPairs = NO_PAIRS,
) -> int:
    """S-038-9: gh with the coordinator's token over the listed repos of coordinated's owner,
    and the home repo when it has that owner (S-038-8, #1032), so a write that names both a
    home-repo issue and a listed repo's (a sub-issue) sees both. Before any token is minted it
    exits 2 in a component, without [product] repos, for a repo not listed, for a -R naming a
    repo not listed or of another owner (the home included: its own calls go through the
    session's gh), and for a command that writes code or pull requests (D-47). gh works on
    -R's repo, else on coordinated, never on the checkout's origin: GH_REPO names it"""
    what = f"gh --product {coordinated}"
    top, repos, covered = _coordinator(root, coordinated, what)
    refused = product_refusal(gh_args)
    if refused is not None:
        raise ReleaseError(
            f"{refused} under --product is refused: the coordinator never changes files, pushes, opens, edits, "
            "or merges a pull request, or runs a workflow outside the home repo (D-47); name the gh command "
            "first and its subcommand right after it, from the ones that read"
        )
    bundled = bundled_repo_flag(gh_args)
    if bundled is not None:
        raise ReleaseError(
            f"gh's {bundled} bundles -R with another flag; under --product write -R owner/name on its own, so the "
            "repo it names can be checked against [product] repos (D-47)"
        )
    named = named_repo(gh_args)
    target = coordinated if named is None else named
    if named is not None and named.lower() not in {r.lower() for r in repos}:
        raise ReleaseError(
            f"gh's -R {named} isn't a listed repo of {coordinated.partition('/')[0]}, which the token for "
            f"{coordinated} covers: {', '.join(repos)}; name it with --product (D-47)"
        )
    app_id = app_id_of(top)
    if app_id is None:
        raise ReleaseError(f"{what} needs [agents] app_id in {CONFIG_PATH}; the product's token comes from that App")
    edit = body_edit(gh_args, read)  # spec 050: before any token
    # S-165-2: a session's issue gets the filed pair, an operation's record none
    gh_args = marked_args(gh_args, read, environ, operation=composed_record) if edit is None else gh_args
    hold_relay_by_operation(gh_args, False, edit)  # S-143-8, S-150-13: a relay goes through its operation
    hold_wait_by_operation(gh_args, False, edit)  # S-147-10: a wait goes through `shipmill wait`
    # S-150-12: a question, decided, or verdict too; `decision ask -R` on a listed repo's item composes its own
    hold_record_by_operation(gh_args, composed_record, edit)
    hold_writer_by_operation(gh_args, composed_pairs, read)  # S-160-3: by its operation
    hold_malformed_markers(gh_args, edit)  # spec 160: a malformed pair never reaches GitHub
    # In the coordinator's session the session's gh helper comes first on PATH, and would put
    # the session's token over the product token: skip it, as the helper itself does
    binary = resolve_gh(state_dir(Git(top)) / HELPERS, environ.get("PATH", ""))
    cache = state_dir(Git(top)) / product_cache(coordinated.partition("/")[0])
    now = dt.datetime.now(dt.UTC)
    path = key or session_key(app_id, environ, home)
    try:
        token = product_token(cache, covered, app_id, path, now, signer, api)
    except NotInstalled as exc:
        raise ReleaseError(f"{exc}; install it with `{cli_command()} app-install {' '.join(covered)}`") from None
    product_bucket = Bucket.app(app_id, target.partition("/")[0])  # spec 114, S-155-3
    env = {**as_app(environ, token, product_bucket.name), "GH_REPO": target}
    if edit is not None:
        gh_args = edited_args(
            edit, target, binary, env, current, composed_record=composed_record, composed=composed_pairs
        )
    fed = _leak_check(_Sent(gh_args, read, stdin, top, target), _Reach(binary, env, current, probe), private_home)
    budget = _gh_budget(environ, home, product_bucket)  # spec 114
    return _run_checked(runner, feed, [str(binary), *gh_args], env, fed, budget)


def _component_checkout(root: Path) -> tuple[Path, str] | None:
    """Spec 065: the checkout's top and its [product] home when its config sets one; None for
    any other checkout, and for a folder or checkout git can't read, which `_gh_product` refuses
    as before. A malformed config exits 2 here as it would there"""
    if not root.is_dir():
        return None
    git = Git(root)
    if not git.ok("rev-parse", "--show-toplevel"):
        return None
    top = Path(git.run("rev-parse", "--show-toplevel").strip())
    product = ProductConfig.load(top)
    return None if product is None or product.home is None else (top, product.home)


@dataclass(frozen=True, slots=True)
class _ReadReach:
    """What a component's `shipmill gh --product` reaches GitHub and gh with"""

    api: Api
    signer: Signer
    environ: Mapping[str, str]
    home: Path
    runner: GhRunner


def _no_read_set(component: str, home: str, why: str) -> ReleaseError:
    """S-065-3: the refusal of a read token over the set, naming D-84 and the fix"""
    return ReleaseError(
        f"gh --product reads no repo of {home}'s product: {why}, so this component's read token covers nothing "
        f'beyond the home (D-84); fix: add "{component}" to [product] repos in {home}\'s {CONFIG_PATH}'
    )


def _read_set(
    component: str, product_home: str, owner: str, reach: _ReadReach, app_id: int, key: Path
) -> tuple[str, ...]:
    """S-065-1, S-065-2, S-065-3: the repos of owner one read token covers: the home and every
    repo the home's own [product] repos lists, save the component, read from the home's config on
    its default branch with a read token over the home alone. The component's own config adds
    only the home. A home that doesn't list the component (case ignored), or whose config is
    missing or can't be parsed, exits 2 naming D-84 and the fix"""
    now = dt.datetime.now(dt.UTC)
    alone = mint_read(app_id, (product_home,), key, now, reach.signer, reach.api)
    where = f"{product_home}:{CONFIG_PATH}"
    try:
        text = contents(product_home, str(CONFIG_PATH), alone.value, reach.api)
        found = None if text is None else ProductConfig.of_text(text, where)
    except ReleaseError as exc:
        raise _no_read_set(component, product_home, f"{where} can't be read ({exc})") from None
    if text is None:
        raise _no_read_set(component, product_home, f"GitHub has no {where} on its default branch")
    if found is None or not found.lists(component):
        raise _no_read_set(component, product_home, f"its [product] repos doesn't list {component}")
    candidates = (product_home, *found.repos)
    return tuple(
        r for r in candidates if r.partition("/")[0].lower() == owner.lower() and r.lower() != component.lower()
    )


def _gh_component_read(
    checkout: tuple[Path, str], wanted: str, key: Path | None, gh_args: list[str], reach: _ReadReach
) -> int:
    """Spec 065, D-84: in a component, gh with the read token over the product's repos of
    wanted's owner, the home and every repo the home lists, save the component. Before gh runs
    it exits 2 for wanted naming the component itself or a repo outside the set, a -R outside the
    set or of another owner, a config without [agents] app_id, and every command that writes
    (S-065-6, S-065-7). gh works on -R's repo, else on wanted: GH_REPO names it. The token goes
    to gh in GH_TOKEN alone, and is cached in `app-token-read-<owner>.json`, never the session's
    or the coordinator's cache"""
    top, product_home = checkout
    what = f"gh --product {wanted}"
    if not is_plain_repo(wanted):
        raise ReleaseError(f"{what} needs owner/name of letters, digits, '.', '-', or '_'; got {wanted!r}")
    component = _known_origin(top)
    if component is None:
        raise ReleaseError(f"{what}: {top}'s origin isn't a GitHub repo, so the component reading can't be told (D-84)")
    ProductConfig(home=product_home).refuse_self(component)  # S-038-3
    if wanted.lower() == component.lower():
        raise ReleaseError(
            f"{what} names this checkout's own repo; a component reads its own repo with `{cli_command()} gh`, and "
            "--product only its product's other repos (D-84)"
        )
    refused = read_refusal(gh_args)
    if refused is not None:
        raise ReleaseError(
            f"{refused} under --product is refused: this repo is a component of {product_home}, whose session reads "
            "its product's other repos and writes nothing there (D-84); name the gh command first and its "
            "subcommand right after it, from the ones that read"
        )
    bundled = bundled_repo_flag(gh_args)
    if bundled is not None:
        raise ReleaseError(
            f"gh's {bundled} bundles -R with another flag; under --product write -R owner/name on its own, so the "
            "repo it names can be checked against the product's repos (D-84)"
        )
    owner = wanted.partition("/")[0]
    named = named_repo(gh_args)
    if named is not None and named.partition("/")[0].lower() != owner.lower():
        raise ReleaseError(
            f"gh's -R {named} isn't a repo of {owner}, whose read token --product {wanted} asks for; name it with "
            "--product (D-84)"
        )
    target = wanted if named is None else named
    app_id = app_id_of(top)
    if app_id is None:
        raise ReleaseError(f"{what} needs [agents] app_id in {CONFIG_PATH}; the read token comes from that App (D-84)")
    path = require_key(key or session_key(app_id, reach.environ, reach.home))
    needed = (wanted,) if named is None or named.lower() == wanted.lower() else (wanted, named)
    cache = state_dir(Git(top)) / read_cache(owner)
    now = dt.datetime.now(dt.UTC)
    cached = cached_read_token(cache, needed, app_id, now)
    if cached is None:
        covered = _read_set(component, product_home, owner, reach, app_id, path)
        outside = [r for r in needed if r.lower() not in {c.lower() for c in covered}]
        if outside:
            listed = ", ".join(covered) or "none"
            raise ReleaseError(
                f"{what} names {outside[0]}, which isn't {product_home} or a repo its [product] repos lists, save this "
                f"one; the read token for {owner} covers: {listed} (D-84)"
            )
        try:
            cached = mint_read(app_id, covered, path, now, reach.signer, reach.api)
        except NotInstalled as exc:
            raise ReleaseError(f"{exc}; install it with `{cli_command()} app-install {' '.join(covered)}`") from None
        save_product_token(cache, cached)
    # the session's gh helper comes first on PATH and would put the session's token on gh: skip it
    binary = resolve_gh(state_dir(Git(top)) / HELPERS, reach.environ.get("PATH", ""))
    bucket = Bucket.app(app_id, owner).name  # S-155-3: the read token's, the App's on wanted's owner
    env = {**as_app(reach.environ, cached.value, bucket), "GH_REPO": target}
    return reach.runner([str(binary), *gh_args], env)  # `run_gh`: a read through forge.call (S-166-28)


def _gh_default(environ: Mapping[str, str], origin: str | None) -> str | None:
    """The repo gh works on when its arguments name none: GH_REPO's ([HOST/]OWNER/REPO), else
    the checkout's origin; None when neither names one"""
    gh_repo = environ.get("GH_REPO")
    return (named_repo(["-R", gh_repo]) if gh_repo else None) or origin


@dataclass(frozen=True, slots=True)
class _Sent:
    """A write the leak check reads (spec 081): gh's args as gh would get them, the reader of
    the files they name, the stdin a `-` names, the checkout whose untracked .env files hold
    secrets (None outside one git reads), and the repo gh works on when the args name none"""

    gh_args: list[str]
    read: BodyRead
    stdin: TextIO
    top: Path | None
    default: str | None


@dataclass(frozen=True, slots=True)
class _Reach:
    """The gh, its env, and the capture the leak check reads a repo's visibility with, and the
    probe it reads a referenced repo's with, whose 404 is an expected answer (#2067)"""

    binary: Path
    env: Mapping[str, str]
    capture: GhCapture
    probe: GhProbe


def _leak_check(sent: _Sent, reach: _Reach, private_home: Path) -> bytes | None:
    """Spec 081: the bytes the write's args send through stdin (`--body-file -`, `-F key=@-`,
    `--input -`, a gist's `-`), read once here and checked as their UTF-8 decode (a byte that
    doesn't decode read as U+FFFD, so the text around it is still checked), for gh to get
    unchanged on its stdin with its args unchanged; None when they read no stdin. A write (any call `is_read` doesn't
    read as a read) exits 2 before gh runs when the text it sends holds a private term and its
    repo is public, or a secret's exact value or a known token format in any repo; so does a
    private file that doesn't load or a secret file that can't be read, findings or not. The
    repo's visibility is read once, and only when a term is listed (S-081-3, S-081-4). gitleaks
    8.19 or newer on PATH adds its findings (S-081-7); a write that goes on prints its
    high-entropy warnings (S-081-8). To a public repo, a write naming an owner/name the token at
    hand reads as private exits 2 (S-081-18), and so does every write from a checkout with
    [agents] while the private file is missing (S-081-19, D-102); the visibility is then read
    too, each repo once. Nothing turns it off (S-081-16)"""
    if is_read(sent.gh_args):
        return None
    private = Private.load(private_home)
    taken: list[bytes] = []  # stdin, read once however many flags name it

    def read(flag: str, path: str) -> str:
        if path != "-":
            return sent.read(flag, path)
        if not taken:
            taken.append(stdin_bytes(sent.stdin))
        return taken[0].decode("utf-8", errors="replace")

    texts = sent_texts(sent.gh_args, read)
    visibility = functools.cache(functools.partial(_visibility, reach=reach))  # each repo read once
    referenced = functools.cache(functools.partial(_referenced_visibility, reach=reach))
    vet = _Vet(private, sent.top, visibility, reach.env, referenced=referenced, agents=has_agents(sent.top))
    vet.check("shipmill gh", texts, write_repo(sent.gh_args, sent.default))
    return taken[0] if taken else None


def _tee_through(runner: GhRunner) -> GhTee:
    """A tee that runs gh with runner, which takes no stdin and gives no output: for a stand-in
    runner given alone, so a create through it names no item (S-158-37)"""

    def tee(argv: Sequence[str], env: Mapping[str, str], stdin: bytes | None) -> tuple[int, str]:
        return runner(argv, env), ""

    return tee


def _feed_through(runner: GhRunner) -> GhFeed:
    """A feed that runs gh with runner, which takes no stdin: for a stand-in runner given alone"""

    def feed(argv: Sequence[str], env: Mapping[str, str], stdin: bytes) -> int:
        return runner(argv, env)

    return feed


@dataclass(frozen=True, slots=True)
class _GhBudget:
    """Spec 114: the host's ledger and the bucket a `shipmill gh` call spends"""

    ledger: Ledger
    bucket: Bucket


def _gh_budget(environ: Mapping[str, str], home: Path, bucket: Bucket) -> _GhBudget:
    return _GhBudget(Ledger(ledger_dir(environ, home)), bucket)


def _run_checked(
    runner: GhRunner,
    feed: GhFeed,
    argv: list[str],
    env: Mapping[str, str],
    stdin: bytes | None,
    budget: _GhBudget | None = None,
) -> int:
    """gh run with argv as given: fed the stdin the leak check read, else on the terminal's;
    admitted first on budget's bucket when given, a read at the session's priority (S-114-3).
    It admits by the ledger as it stands, reads no rate, and takes no write turn: in a session
    its gh is the session's gh helper, which does both, and the gates' ticks keep the ledger read"""
    if budget is not None:
        priority = priority_of(argv[1:], Priority.SESSION, env)
        refused = admit(budget.ledger, budget.bucket, priority, argv[1:], lambda: None, Clock())
        if refused is not None:
            return refused
    return runner(argv, env) if stdin is None else feed(argv, env, stdin)


def _tracked_dotenvs(top: Path | None) -> list[str]:
    """The `.env` and `.env.*` files in top's root that git tracks, whose values are no secrets"""
    if top is None:
        return []
    names = [entry.name for entry in top.iterdir() if entry.name == ".env" or entry.name.startswith(".env.")]
    if not names:
        return []
    out = Git(top).run("ls-files", "-z", "--", *(f":(literal){name}" for name in names))
    return [name for name in out.split("\0") if name]


def _leaks_push(
    root: Path, args: argparse.Namespace, environ: Mapping[str, str], capture: GhCapture, private_home: Path
) -> int:
    """S-081-9, S-081-10: `leaks push` exits 2 naming each finding in what the push would send,
    its new commits each read by itself and its destination ref names; a term only when the
    remote's repo is public. A check that can't finish exits 2 too, so no push goes unchecked.
    A push that goes on prints its high-entropy warnings (S-081-8)"""
    git = Git(root)
    private = Private.load(private_home)
    sent = outgoing(
        git, Push(args.remote, tuple(args.refspec), all_branches=args.all_branches, tags=args.tags, mirror=args.mirror)
    )
    top = Path(git.run("rev-parse", "--show-toplevel").strip())
    vet = _Vet(private, top, _host_visibility(environ, capture), environ)
    vet.check(LEAK_PUSH, sent.texts, sent.repo, PUSH_FIX, sent.placed)
    return 0


_FIELD = re.compile(r"[A-Za-z0-9_.-]+(?: [A-Za-z0-9_.-]+)*")  # `leaks check --field`'s words


def _leaks_check(
    root: Path,
    args: argparse.Namespace,
    environ: Mapping[str, str],
    capture: GhCapture,
    private_home: Path,
    stdin: TextIO,
) -> int:
    """S-081-13: `leaks check` exits 2 naming each finding a write of FILE's text, or stdin's, to
    --to (else the checkout's origin; a write to no repo without one) would be refused for, as
    `shipmill gh` refuses it; 0 otherwise, after its high-entropy warnings. A malformed --to or
    --field exits 2 before anything is read"""
    if args.to is not None and not is_plain_repo(args.to):
        raise ReleaseError(f"--to needs owner/name of letters, digits, '.', '-', or '_'; got {args.to!r}")
    if args.field is not None and _FIELD.fullmatch(args.field) is None:
        raise ReleaseError(
            f"--field names the text in words of letters, digits, '.', '-', or '_', one space apart; got {args.field!r}"
        )
    if not root.is_dir():
        raise ReleaseError(f"--repo {root} is not a folder")
    private = Private.load(private_home)
    git = Git(root)
    top = Path(git.run("rev-parse", "--show-toplevel").strip()) if git.ok("rev-parse", "--show-toplevel") else None
    repo = args.to if args.to is not None else (_known_origin(top) if top is not None else None)
    source: str | None = args.file
    if source is None or source == "-":
        source, where, raw = None, "the text on stdin", stdin_bytes(stdin)
    else:
        try:
            raw = Path(source).read_bytes()
        except OSError as exc:
            raise ReleaseError(f"{source} can't be read: {exc.strerror}") from None
        where = f"the file {source}"
    if args.field is not None:
        where = f"the {args.field}"
    # as `shipmill gh` reads stdin: a byte that doesn't decode is U+FFFD, the text around it still read
    text = Text(where, raw.decode("utf-8", errors="replace"), source)
    _Vet(private, top, _host_visibility(environ, capture), environ).check("shipmill leaks check", [text], repo)
    return 0


@dataclass(frozen=True, slots=True)
class _Vet:
    """What the leak check reads besides the texts (spec 081): the private file as loaded, the
    checkout whose untracked .env files hold secrets (None outside one), the reader of a repo's
    visibility, and the env gitleaks is looked up in; for `shipmill gh` (D-102), the reader of a
    referenced owner/name's visibility (S-081-18; None: no reference is read) and whether the
    checkout has [agents] (S-081-19)"""

    private: Private
    top: Path | None
    visibility: Callable[[str], Visibility | None]
    environ: Mapping[str, str]
    referenced: Callable[[str], Visibility | None] | None = None
    agents: bool = False

    def check(
        self,
        command: str,
        texts: Sequence[Text],
        repo: str | None,
        fix: str = FIX,
        placed: Callable[[Sequence[Finding]], list[Finding]] = list,
    ) -> None:
        """Exits 2 with command's refusal when texts, sent to repo (None: to no repo), hold a
        private term and the repo is public, or a secret's exact value or a known token format
        in any repo; else prints their high-entropy warnings (S-081-8). The repo's visibility is
        read only when a term is listed, the texts name another repo, or the private file is
        missing in a checkout with [agents] (S-081-3, S-081-4); to a public repo, the latter is
        refused (S-081-19) and each repo named is read once (S-081-18). placed puts each
        finding where its text came from"""
        known = secrets(self.top, _tracked_dotenvs(self.top), self.private)
        referenced = self.referenced
        named = [] if referenced is None else references(texts, repo)
        unguarded = self.agents and not self.private.present
        read = bool(self.private.terms or named or unguarded) and repo is not None
        destination = Destination(repo, self.visibility(repo) if read and repo is not None else None)
        if unguarded and destination.public:
            raise missing_private(command, destination, self.private.path)
        terms = self.private.terms if destination.public else ()
        findings = placed(scan(texts, terms, known, Gitleaks.find(self.environ)))
        if referenced is not None and named and destination.public:
            findings.extend(private_repos(texts, named, referenced, self.private.repos))
        if findings:
            raise refusal(command, destination, findings, fix)
        for line in warning_lines(placed(high_entropy(texts))):
            print(line, file=sys.stderr)


def _host_visibility(environ: Mapping[str, str], capture: GhCapture) -> Callable[[str], Visibility | None]:
    """A repo's visibility as the host's gh reads it; None without gh on PATH (S-081-3)"""

    def read(repo: str) -> Visibility | None:
        binary = shutil.which("gh", path=environ.get("PATH", ""))
        return (
            _visibility(repo, _Reach(Path(binary), as_host(environ), capture, probe_through(capture)))
            if binary
            else None
        )

    return read


def _visibility(repo: str, reach: _Reach) -> Visibility | None:
    """S-081-3: the repo's visibility as `gh api repos/<repo>` reads it; None when the read
    fails or says something else, which the check reads as public"""
    return _visibility_of(*reach.capture([str(reach.binary), "api", f"repos/{repo}", "--jq", ".visibility"], reach.env))


_NOT_FOUND = re.compile(r"\(HTTP 404\)")  # gh api's error for a repo that doesn't exist or the token can't see


def _referenced_visibility(repo: str, reach: _Reach) -> Visibility | None:
    """S-081-18: the visibility of a repo a write's text names, as `_visibility` reads it; None
    when the read fails. A 404 is an expected answer, since a path such as tests/test_x.py reads
    as owner/name, so its stderr is kept out of the output (#2067); any other failure's stderr is
    printed as gh prints it: to file descriptor 2, which gh's own stderr is, after what shipmill
    printed before it"""
    code, out, err = reach.probe([str(reach.binary), "api", f"repos/{repo}", "--jq", ".visibility"], reach.env)
    if err and not (code != 0 and _NOT_FOUND.search(err)):
        sys.stderr.flush()
        with open(2, "w", encoding="utf-8", closefd=False) as terminal:
            terminal.write(err)
    return _visibility_of(code, out)


def _visibility_of(code: int, out: str) -> Visibility | None:
    """The visibility a `gh api repos/<repo> --jq .visibility` that exited code printed out"""
    if code != 0:
        return None
    try:
        return Visibility(out.strip())
    except ValueError:
        return None


@dataclass(frozen=True, slots=True)
class _GhPath:
    """What `shipmill gh` runs with besides its arguments, for a command of shipmill's own whose
    GitHub calls go through it (spec 053)"""

    reach: _GhHub
    environ: Mapping[str, str]
    home: Path
    readers: _GhReaders

    def settle_login(self) -> _SettleLogin:
        """The App bot login the item cache follows this path's writes with (spec 158 section 11)"""
        return _settle_login(self.environ, self.home, self.reach.signer, self.reach.api)


def _spec_open(root: Path, args: argparse.Namespace, path: _GhPath, checkout: spec_open.Checkout | None) -> int:
    """Spec 053: `spec open`, in the checkout's own repo, its GitHub reads and writes through
    `shipmill gh`'s path; prints the pull request's URL"""
    if not root.is_dir():
        raise ReleaseError(f"--repo {root} is not a folder")
    git = Git(root)
    if not git.ok("rev-parse", "--show-toplevel"):
        raise ReleaseError(f"spec open runs in the repo's checkout, and git can't read {root}: `git -C {root} status`")
    top = Path(git.run("rev-parse", "--show-toplevel").strip())
    repo = _origin_repo(top)
    if repo is None:
        raise ReleaseError(f"{top}'s origin isn't a GitHub repo, so spec open has no repo to open the pull request in")
    session = spec_open.SessionFlag.of(args.session, path.environ)  # S-119-5
    request = spec_open.Request(args.path, args.issue, session, tuple(args.with_paths), args.body_file)
    hub = _SpecHub(top, repo, path)
    leaks = _SpecLeaks(top, repo, _through_vet(top, path))
    url = spec_open.open_spec(
        top, repo, request, checkout or spec_open.GitCheckout(top), hub, lambda: _spec_writes(top, path), leaks
    )
    print(url)
    return 0


SPEC_PUSH_FIX = (
    "Rewrite the spec and its --with files in general terms: describe the case by its traits, never\n"
    "by the project, customer, or host it came from, and take the secret out; spec open commits them anew"
)


def _through_vet(top: Path, path: _GhPath) -> _Vet:
    """The leak check of a command of shipmill's own whose GitHub calls go through `shipmill gh`
    (spec 053): the repo's visibility read through it too"""

    def visibility(repo: str) -> Visibility | None:
        return _visibility_of(*_through_gh(top, path, ["api", f"repos/{repo}", "--jq", ".visibility"]))

    return _Vet(Private.load(path.readers.private_home), top, visibility, path.environ)


@dataclass(frozen=True, slots=True)
class _SpecLeaks:
    """S-081-12: spec open's leak check: --body-file's text as the pull request's body to the
    checkout's repo, and the commit it pushes to origin as `leaks push` reads a push, which no
    hook sees"""

    top: Path
    repo: str
    vet: _Vet

    def body(self, text: str) -> None:
        self.vet.check("shipmill spec open", [Text("the body", text)], self.repo)

    def push(self, refspec: str) -> None:
        sent = outgoing(Git(self.top), Push(REMOTE, (refspec,)))
        self.vet.check("shipmill spec open", sent.texts, sent.repo, SPEC_PUSH_FIX, sent.placed)


def _spec_writes(top: Path, path: _GhPath) -> None:
    """S-053-7: what `shipmill gh` checks before a write's token, before spec open's first
    write: with [agents] app_id, the App's key (SHIPMILL_APP_KEY, else the default path);
    without it, the owner's choice for [agents] identity = "none" (S-082-5), and the refusal of
    a write as the host's login unless [agents] identity = "host". The token itself is minted
    by the reads that follow, through `shipmill gh`"""
    identity = gh_identity_of(top)
    if identity.app_id is None:
        if identity.identity is WriteAs.NONE:
            raise _owners_choice(_refused_repo(top, top, _known_origin(top), None))
        if identity.identity is not WriteAs.HOST:
            raise _host_write_refused(top, top, _known_origin(top), identity.config, None)
        return
    require_key(session_key(identity.app_id, path.environ, path.home))


class _SpecHub:
    """spec open's GitHub calls, each one `shipmill gh`'s (`_gh`): as the App with [agents]
    app_id, as the decider for `pr create` with author = "decider" (D-65), and with the agent
    marker on every body it writes (D-62); gh's output read through the capture"""

    def __init__(self, top: Path, repo: str, path: _GhPath) -> None:
        self._top = top
        self._repo = repo
        self._path = path

    def _run(self, gh_args: list[str]) -> tuple[int, str]:
        return _through_gh(self._top, self._path, gh_args)

    def record(self, number: int) -> spec_open.Record | None:
        route = f"repos/{self._repo}/issues/{number}"
        code, out = self._run(["api", route])
        try:
            data = json.loads(out) if out.strip() else None
        except json.JSONDecodeError:
            data = None
        if code != 0:
            if isinstance(data, dict) and data.get("message") == "Not Found":
                return None
            raise ReleaseError(f"gh api {route} exited {code}, so #{number} can't be read")
        if not isinstance(data, dict) or data.get("state") not in ("open", "closed"):
            raise ReleaseError(f"gh api {route} answered no issue's state: {out.strip()[:200]!r}")
        kind = model.Kind.PULL if "pull_request" in data else model.Kind.ISSUE
        return spec_open.Record(kind=kind, open=data["state"] == "open")

    def open_pull(self, title: str, body: str, head: str, base: str) -> str:
        args = ["pr", "create", "-R", self._repo, "--head", head, "--base", base, "--title", title, "--body", body]
        # its `item spec_for=` pair is spec open's own (SPEC_FOR_BY_OPERATION refuses one by hand)
        code, out = _through_gh(self._top, self._path, args, composed_record=True)
        if code != 0:
            raise ReleaseError(f"gh pr create exited {code}")
        lines = [line.strip() for line in out.splitlines() if line.strip()]
        if not lines:
            raise ReleaseError("gh pr create printed no pull request URL")
        return lines[-1]

    def comment(self, number: int, body: str) -> None:
        code, _ = self._run(["issue", "comment", str(number), "-R", self._repo, "--body", body])
        if code != 0:
            raise ReleaseError(f"gh issue comment {number} exited {code}")

    def hold(self, number: int, body: str) -> None:
        argv = ["issue", "comment", str(number), "-R", self._repo, "--body", body]
        code, _ = _through_gh(self._top, self._path, argv, composed_wait=True, composed_pairs=WAIT_PAIRS)
        if code != 0:
            raise ReleaseError(f"gh issue comment {number} exited {code}")


# spec 107: the commands that relay a maintainer's move, by the entity each names
_RELAYS = {
    "decision": answer.Kind.QUESTION,
    "goal-plan": answer.Kind.PLAN,
    "project": answer.Kind.PROJECT,
    "opportunity": answer.Kind.OPPORTUNITY,
}

# S-158-23: every operation the CLI runs, by the name its --json object carries; each one's `Done`
# goes through `_settled`, which refuses a name not listed here
OPERATIONS = frozenset(
    {
        "decision answer",
        "decision note",
        "decision veto",
        "decision ask",
        "decision decide",
        "goal-plan answer",
        "opportunity accept",
        "opportunity decline",
        *(f"project {verb}" for verb in (*moves.Verb, *answer.VERBS[answer.Kind.PROJECT])),
        "triage verdict",
        "progress",
        "wait",
        "readings record",
        "link",
        "unlink",
    }
)


type _SettleLogin = Callable[[Path, item_cache.Cache], str | None]


def _chains_state(command: str, printed: str) -> dict[str, Any]:
    """S-147-9: the link's state chains.py's printed lines say, as its --json reads them"""
    from shipmill.scripts.chains import linked_state

    return linked_state(command, printed)


def _link_wrote(request: link.LinkRequest, state: str) -> tuple[model.Change, ...]:
    """Spec 158 section 11: what a link or unlink wrote, by chains.py's state: a relation it made
    (`linked`) or removed (`not linked`) between two items of the checkout's own repo; `already
    linked` changes nothing, and `text only` or a link through --product names none, so both rows
    are dropped and read again"""
    if request.product or request.no_text or state not in ("linked", "not linked"):
        return ()
    kind = model.LinkKind.CHILD if request.child else model.LinkKind.WAITS_ON
    if request.remove:
        return (model.Unlinked(request.item, request.other, kind),) if state == "not linked" else ()
    return (model.Linked(request.item, request.other, kind),) if state == "linked" else ()


def _settle_login(environ: Mapping[str, str], home: Path, signer: Signer, api: Api) -> _SettleLogin:
    """Spec 158 section 11 (S-158-34): the --bot-login the cache `_settled` opens is read with: the
    checkout's App bot login (#3110, link.app_bot_login), read with the command's own environment,
    home, openssl and REST API (D-208), the App's answer served from the cache's answers as items
    show serves it (`app-login <id>`), so a warm cache asks GitHub nothing; None without the App,
    or when its login can't be read, and the cache's rows of the App's login are then dropped"""

    def login(root: Path, cache: item_cache.Cache) -> str | None:
        stored = item_cache.StoredReads(cache, model.AS_IS)

        def app(app_id: int, key: Path) -> str:
            return stored.kept(f"app-login {app_id}", lambda: app_login(signer, api)(app_id, key))

        try:
            return link.app_bot_login(root, environ, home, app)
        except ReleaseError as error:
            print(f"shipmill: the App's bot login is unknown, so the writes drop their rows: {error}", file=sys.stderr)
            return None

    return login


def _settled(root: Path, operation: str, done: operations.Done, login: _SettleLogin) -> operations.Done:
    """S-158-7, S-158-23: the CLI's shared path after an operation's writes, `operations.settle`
    on the item cache of the clone root is in, which applies the changes the `Done` names and drops
    the rows of the other items it wrote on. Spec 158 section 11 (S-158-34): the cache is opened
    with the checkout's App bot login (`_settle_login`), as items show opens it, so a change
    applies only to a row that login extracted. A cache opened read-only can't drop a row, and its
    rows age out by a reader's max_age as they do for every reader there (S-158-12); outside a git
    checkout there is no cache"""
    if operation not in OPERATIONS:
        raise ReleaseError(f"{operation!r} is no operation the CLI registers (cli.OPERATIONS)")
    return _follow(root, operation, done, login)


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
    """`operations.settle` on the item cache of the clone root is in (`_settled`'s path); then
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


def _settled_partial(root: Path, operation: str, error: ReleaseError | moves.StepFailed, login: _SettleLogin) -> None:
    """#2934: an operation that wrote and then failed (operations.Written, moves.StepFailed)
    settles the items it wrote on, and the writes it made, as a `Done` would, before its failure
    is reported"""
    if isinstance(error, (operations.Written, moves.StepFailed)) and (error.touched or error.wrote):
        done = operations.Done(None, False, False, touched=error.touched, wrote=error.wrote)
        _settled(root, operation, done, login)


def _answer(
    root: Path,
    args: argparse.Namespace,
    path: _GhPath,
    login: Callable[[], str],
    environ: Mapping[str, str],
    say: Callable[[str], None],
) -> operations.Done:
    """Spec 107: `decision answer`, `goal-plan answer`, `project`, and `opportunity accept`, in the
    checkout's own repo, its GitHub reads and writes through
    `shipmill gh`'s path; prints the comment's URL"""
    if not root.is_dir():
        raise ReleaseError(f"--repo {root} is not a folder")
    git = Git(root)
    if not git.ok("rev-parse", "--show-toplevel"):
        raise ReleaseError(
            f"{args.command} runs in the repo's checkout, and git can't read {root}: `git -C {root} status`"
        )
    top = Path(git.run("rev-parse", "--show-toplevel").strip())
    repo = _origin_repo(top)
    if repo is None:
        raise ReleaseError(f"{top}'s origin isn't a GitHub repo, so {args.command} has no item to answer")
    resolved = roles.resolve(roles.configured(top), login, environ.get(roles.GATE_MAINTAINER, ""))
    maintainers = frozenset(str(user).lower() for user in resolved[0].users)
    kind = _RELAYS[args.command]
    request = answer.Request(
        kind,
        args.number,
        args.option if kind is answer.Kind.QUESTION else getattr(args, "verb", args.move),
        args.by.removeprefix("@"),
        own=getattr(args, "own", None),
        only=getattr(args, "only", None),
        excepted=getattr(args, "excepted", None),
        until=getattr(args, "until", None),
        reason=getattr(args, "reason", None),
        goal=getattr(args, "goal", None),
        note=args.note,
        basis=None if getattr(args, "basis", None) is None else answer.Basis(args.basis),
        relayed_by=args.relayed_by,
        dry_run=args.dry_run,
    )
    return answer.run(request, _AnswerHub(top, repo, path), maintainers, lambda: _open_goals(top), say)


def _note(
    root: Path,
    args: argparse.Namespace,
    path: _GhPath,
    login: Callable[[], str],
    environ: Mapping[str, str],
    say: Callable[[str], None],
) -> operations.Done:
    """Spec 144: `decision note`, in the checkout's own repo, through `shipmill gh`'s path as
    spec 107's commands are; prints the comment's URL"""
    if not root.is_dir():
        raise ReleaseError(f"--repo {root} is not a folder")
    git = Git(root)
    if not git.ok("rev-parse", "--show-toplevel"):
        raise ReleaseError(
            f"decision note runs in the repo's checkout, and git can't read {root}: `git -C {root} status`"
        )
    top = Path(git.run("rev-parse", "--show-toplevel").strip())
    repo = _origin_repo(top)
    if repo is None:
        raise ReleaseError(f"{top}'s origin isn't a GitHub repo, so decision note has no item to write on")
    resolved = roles.resolve(roles.configured(top), login, environ.get(roles.GATE_MAINTAINER, ""))
    maintainers = frozenset(str(user).lower() for user in resolved[0].users)
    request = decision_note.NoteRequest(
        args.number, args.by.removeprefix("@"), args.text, args.until, args.relayed_by, args.dry_run
    )
    return decision_note.run(request, _AnswerHub(top, repo, path), maintainers, say)


def _veto(
    root: Path,
    args: argparse.Namespace,
    path: _GhPath,
    login: Callable[[], str],
    environ: Mapping[str, str],
    say: Callable[[str], None],
) -> operations.Done:
    """Spec 143: `decision veto`, in the checkout's own repo, through `shipmill gh`'s path as
    spec 107's commands are; prints the comment's URL"""
    if not root.is_dir():
        raise ReleaseError(f"--repo {root} is not a folder")
    git = Git(root)
    if not git.ok("rev-parse", "--show-toplevel"):
        raise ReleaseError(
            f"decision veto runs in the repo's checkout, and git can't read {root}: `git -C {root} status`"
        )
    top = Path(git.run("rev-parse", "--show-toplevel").strip())
    repo = _origin_repo(top)
    if repo is None:
        raise ReleaseError(f"{top}'s origin isn't a GitHub repo, so decision veto has no item to write on")
    resolved = roles.resolve(roles.configured(top), login, environ.get(roles.GATE_MAINTAINER, ""))
    maintainers = frozenset(str(user).lower() for user in resolved[0].users)
    request = decision_veto.VetoRequest(
        args.number, args.by.removeprefix("@"), args.text, args.note, args.relayed_by, args.dry_run
    )
    return decision_veto.run(request, _AnswerHub(top, repo, path), maintainers, say)


def _pool_direction(top: Path) -> pool_mod.Direction | None:
    """Spec 145: the direction's goals from docs/product.md on the default branch (origin/HEAD,
    else the working tree when the checkout has no remote default), None without the file"""
    git = Git(top)
    at = GitRef.resolve(top, "origin/HEAD") if git.ok("rev-parse", "--verify", "-q", "origin/HEAD") else None
    if at is not None:
        if not git.ok("cat-file", "-e", f"{at.commit}:{DIRECTION}"):
            return None
        text = git.run("show", f"{at.commit}:{DIRECTION}")
    elif (top / DIRECTION).is_file():
        text = (top / DIRECTION).read_text(encoding="utf-8")
    else:
        return None
    goals = read_product(top, at).goals
    return pool_mod.Direction(
        frozenset(str(g.id) for g in goals if isinstance(g.form, product.GoalForm) and g.form.end is None),
        frozenset(str(g.id) for g in goals if isinstance(g.form, product.MeasureForm)),
        hashlib.sha256(text.encode("utf-8")).hexdigest()[:8],
    )


def _pool(
    root: Path,
    args: argparse.Namespace,
    path: _GhPath,
    chains: link.ChainsRunner,
    login: Callable[[], str],
    environ: Mapping[str, str],
    now: dt.datetime | None,
) -> int:
    """Spec 145: `pool review`, `pool propose cluster`, and `pool take`, in the checkout's own
    repo, each GitHub read and write through `shipmill gh`'s path; with --json one JSON object in
    spec 143's shape and exit 2 on a refusal"""
    git = Git(root)
    if not git.ok("rev-parse", "--show-toplevel"):
        raise ReleaseError(f"pool runs in the repo's checkout, and git can't read {root}: `git -C {root} status`")
    top = Path(git.run("rev-parse", "--show-toplevel").strip())
    repo = _origin_repo(top)
    if repo is None:
        raise ReleaseError(f"{top}'s origin isn't a GitHub repo, so pool has no pool to read")
    operation = {"review": "pool review", "propose": "pool propose cluster", "take": "pool take"}[args.pool]
    item = repo if args.pool == "review" else f"{repo}#{args.root}" if args.pool == "propose" else args.id
    try:
        policy = Policy.load(config_path(top))
        product_repos: tuple[str, ...] = ()
        if getattr(args, "product", False):
            if policy.product is None or not policy.product.repos:
                raise ReleaseError(
                    f"pool review --product runs in a product's home, whose {CONFIG_PATH} sets [product] repos"
                )
            product_repos = policy.product.repos
        resolved = roles.resolve(roles.configured(top), login, environ.get(roles.GATE_MAINTAINER, ""))
        maintainers = sorted(str(user) for user in resolved[0].users)
        settings = pool_mod.Settings(
            repo,
            policy.autonomy,
            policy.decisions,
            None if policy.agents is None else policy.agents.projects,
            maintainers[0] if maintainers else None,
            _pool_direction(top),
            _plan_gate().plan_serves,
            now or dt.datetime.now(dt.UTC),
            product_repos,
        )
        hub = _PoolHub(top, repo, path, chains)

        def reader(target: str) -> ItemGraphQL:
            # S-145-17, D-84: a component is read with the product's read token, `shipmill gh --product`
            lead = [] if target.lower() == repo.lower() else ["--product", target]
            return lambda query, variables: _pool_graphql(top, path, query, variables, lead)

        if args.pool == "review":
            result = pool_mod.review(settings, reader, hub, args.dry_run)
        elif args.pool == "propose":
            result = pool_mod.propose_cluster(settings, reader, hub, args.root, args.member, args.case, args.dry_run)
        else:
            result = pool_mod.take(settings, reader, hub, args.id, args.dry_run)
    except ReleaseError as exc:
        if not args.json:
            if isinstance(exc, Refused):
                for line in exc.lines():
                    print(f"shipmill: {line}", file=sys.stderr)
                return 2
            raise
        print(pool_mod.as_json(operation, item, exc))
        return 2
    if args.json:
        print(pool_mod.as_json(operation, item, result))
        return 0
    for line in _pool_text(result):
        print(line)
    return 0


def _pool_text(result: Mapping[str, Any]) -> list[str]:
    """A pool command's result as lines: its proposals, its events, then what it wrote or would"""
    lines: list[str] = []
    found = result.get("proposals", [result["proposal"]] if "proposal" in result else [])
    for p in found:
        lines.append(f"{p['id']} {p['kind']} {', '.join(p['items'])} ({p['state']}, fingerprint {p['fingerprint']})")
    if result.get("unchanged"):
        lines.append("unchanged since the last run: nothing read past the list, nothing written")
    lines += [f"event: {e}" for e in result.get("events", [])]
    if "references" in result:
        lines.append(f"seeds: {len(result['references'])} references, {len(result['near'])} near pairs")
    verb = "would write" if result.get("dry_run") else "wrote"
    lines += [f"{verb}: {w}" for w in result.get("writes", [])]
    return lines


def _pool_graphql(
    top: Path, path: _GhPath, query: str, variables: Mapping[str, str], lead: Sequence[str] = ()
) -> dict[str, Any]:
    """One GraphQL read through `shipmill gh [lead] api graphql`, lead being `--product <repo>` for
    a component; a failure with no GraphQL answer raises"""
    argv = [*lead, "api", "graphql", "-f", f"query={query}"]
    for key, value in variables.items():
        argv += ["-f", f"{key}={value}"]
    code, out = _through_gh(top, path, argv)
    try:
        response = json.loads(out)
    except json.JSONDecodeError:
        response = None
    if isinstance(response, dict) and (code == 0 or response.get("errors")):
        return response
    raise ReleaseError(f"gh api graphql exited {code}: {out.strip()[:200]}")


class _PoolHub:
    """The pool commands' writes, each one `shipmill gh`'s, gh's output read through the capture;
    rest_calls counts the gh calls they made. A link runs chains.py as `shipmill link` does"""

    def __init__(self, top: Path, repo: str, path: _GhPath, chains: link.ChainsRunner) -> None:
        self._top = top
        self._repo = repo
        self._path = path
        self._chains = chains
        self.rest_calls = 0

    def _run(self, gh_args: list[str], what: str) -> str:
        self.rest_calls += 1  # S-150-12: every write the pool makes is one it composed, its decided comment too
        code, out = _through_gh(self._top, self._path, gh_args, composed_record=True, composed_pairs=POOL_PAIRS)
        if code != 0:
            raise ReleaseError(f"gh {what} exited {code}: {out.strip()[:200]}")
        return out

    def _with_file(self, text: str, gh_args: Callable[[str], list[str]], what: str) -> str:
        folder = self._top / "tmp"
        folder.mkdir(exist_ok=True)
        with tempfile.NamedTemporaryFile("w", suffix=".md", dir=folder, delete=False, encoding="utf-8") as file:
            file.write(text)
        written = Path(file.name)
        try:
            return self._run(gh_args(str(written)), what)
        finally:
            written.unlink()

    @staticmethod
    def _last(out: str, what: str) -> str:
        lines = [line.strip() for line in out.splitlines() if line.strip()]
        if not lines:
            raise ReleaseError(f"gh {what} printed no URL")
        return lines[-1]

    def open_issue(self, title: str, text: str, label: str) -> int:
        def argv(file: str) -> list[str]:
            return ["issue", "create", "-R", self._repo, "--title", title, "--body-file", file, "--label", label]

        url = self._last(self._with_file(text, argv, "issue create"), "issue create")
        number = url.rsplit("/", 1)[-1]
        if not number.isdigit():
            raise ReleaseError(f"gh issue create printed {url!r}, which names no issue")
        return int(number)

    def edit_body(self, number: int, text: str) -> None:
        self._with_file(
            text, lambda file: ["issue", "edit", str(number), "-R", self._repo, "--body-file", file], "issue edit"
        )

    def comment(self, number: int, text: str) -> str:
        out = self._with_file(
            text, lambda file: ["issue", "comment", str(number), "-R", self._repo, "--body-file", file], "issue comment"
        )
        return self._last(out, "issue comment")

    def edit_comment(self, comment_id: str, text: str) -> None:
        route = f"repos/{self._repo}/issues/comments/{comment_id}"
        self._with_file(
            text, lambda file: ["api", "--silent", "-X", "PATCH", route, "-F", f"body=@{file}"], "api PATCH"
        )

    def close_duplicate(self, number: int) -> None:
        route = f"repos/{self._repo}/issues/{number}"
        argv = ["api", "--silent", "-X", "PATCH", route, "-f", "state=closed", "-f", "state_reason=duplicate"]
        self._run(argv, f"api PATCH {route}")

    def add_label(self, number: int, label: str) -> None:
        self._run(["issue", "edit", str(number), "-R", self._repo, "--add-label", label], "issue edit")

    def repo_labels(self) -> frozenset[str]:
        out = self._run(["api", "--paginate", f"repos/{self._repo}/labels", "--jq", ".[].name"], "api labels")
        return frozenset(line.strip() for line in out.splitlines() if line.strip())

    def create_label(self, name: str, color: str, description: str) -> None:
        argv = ["label", "create", name, "-R", self._repo, "--color", color, "--description", description]
        self.rest_calls += 1
        code, out = _through_gh(self._top, self._path, argv)
        # a concurrent run's create reads as made, as _MoveHub's does
        if code != 0 and model.LabelName(name) not in model.Labels.of(self.repo_labels()):
            raise ReleaseError(f"gh label create {name} exited {code}: {out.strip()[:200]}; nothing was written")

    def thread(self, number: int) -> str:
        route = f"repos/{self._repo}/issues/{number}"
        body = self._run(["api", route, "--jq", '.body // ""'], f"api {route}")
        comments = self._run(["api", "--paginate", f"{route}/comments", "--jq", '.[] | (.body // "")'], "api comments")
        return body + "\n" + comments

    def link(self, member: model.ItemRef, root: model.ItemRef) -> None:
        pool_mod.chains_link(self._chains, self._top, member, root)


def _open_goals(top: Path) -> frozenset[str]:
    """S-107-7: the direction's goals of kind goal neither met nor dropped"""
    return frozenset(
        str(item.id)
        for item in product.read(top).goals
        if isinstance(item.form, product.GoalForm) and item.form.end is None
    )


def _accept_goals(top: Path) -> frozenset[str]:
    """The goals `opportunity accept` may name: S-107-7's open goals of kind goal, and the
    standing measures the direction lists, whose accept is the measure's plan request (D-152,
    D-173, #2404); a measure never ends, so one the direction no longer lists is gone"""
    return frozenset(
        str(item.id)
        for item in product.read(top).goals
        if isinstance(item.form, product.MeasureForm)
        or (isinstance(item.form, product.GoalForm) and item.form.end is None)
    )


class _AnswerHub:
    """answer's GitHub calls, each one `shipmill gh`'s (`_gh`), gh's output read through the capture"""

    _JQ = (
        '.[] | [(.user.login // "ghost"), (.author_association // "NONE"), (.body // ""), .created_at, '
        '((.id // "") | tostring), (.updated_at // "")] | @json'
    )

    def __init__(self, top: Path, repo: str, path: _GhPath) -> None:
        self._top = top
        self._repo = repo
        self._path = path

    @property
    def repo(self) -> str:
        return self._repo

    def _run(self, gh_args: list[str], what: str) -> str:
        code, out = _through_gh(self._top, self._path, gh_args)
        if code != 0:
            raise ReleaseError(f"gh {what} exited {code}")
        return out

    def viewer(self) -> str:
        out = self._run(["api", "graphql", "-f", "query={viewer{login}}", "--jq", ".data.viewer.login"], "api viewer")
        login = out.strip()
        if not login:
            raise ReleaseError("gh api graphql named no viewer, so whose relay and question are whose can't be read")
        return login

    def item(self, number: int) -> answer.Item:
        route = f"repos/{self._repo}/issues/{number}"
        try:
            data = json.loads(self._run(["api", route], f"api {route}"))
            rows = [
                json.loads(line)
                for line in self._run(
                    ["api", "--paginate", f"{route}/comments", "--jq", self._JQ], "api comments"
                ).splitlines()
                if line.strip()
            ]
        except json.JSONDecodeError:
            raise ReleaseError(f"gh api {route} answered no JSON, so #{number} can't be read") from None
        if not isinstance(data, dict) or data.get("state") not in ("open", "closed"):
            raise ReleaseError(f"gh api {route} answered no issue's state, so #{number} can't be read")
        # #2625: the comment's id, which `decision answer`'s relay names; a row without it names none
        comments = tuple(
            answer.Comment(
                str(r[0]),
                str(r[1]),
                str(r[2]),
                str(r[3]),
                str(r[4]) if len(r) > 4 else "",
                str(r[5]) if len(r) > 5 else "",
            )
            for r in rows
        )
        return answer.Item(
            number,
            model.Kind.PULL if "pull_request" in data else model.Kind.ISSUE,
            data["state"] == "open",
            model.Labels.of(str(label["name"]) for label in data.get("labels") or []),
            str(data.get("body") or ""),
            str(data["created_at"]),
            comments,
            str(data.get("title") or ""),
            self._repo,
            str((data.get("user") or {}).get("login") or ""),
            str(data.get("author_association") or ""),
        )

    def comment(self, item: answer.Item, body: str) -> model.Commented:
        # #1947: the relay answer.compose read back, so shipmill gh reads no question for it
        return _post_comment(
            self._top, self._path, self._repo, item.number, body, composed_relay=True, composed_pairs=RELAY_PAIRS
        )

    def unlabel(self, item: answer.Item) -> model.Labelled:
        group = "pr" if item.kind is model.Kind.PULL else "issue"
        self._run(
            [group, "edit", str(item.number), "-R", self._repo, "--remove-label", answer.DECISION_LABEL],
            f"{group} edit",
        )
        return _labelled(self._repo, item.number, None, answer.DECISION_LABEL)


type _IntakeRunner = Callable[[list[str], Path], subprocess.CompletedProcess[str]]


def _intake_runner(state: StateRunner | None) -> _IntakeRunner:
    """intake_state.py run in the checkout, whose config and product it reads, in this process
    (S-148-6); state, a test's runner, stands in for it"""
    if state is not None:
        return lambda cmd, cwd: state(cmd)

    def run(cmd: list[str], cwd: Path) -> subprocess.CompletedProcess[str]:
        if _runs_intake(cmd):
            return _intake_in_process(cmd, cwd, None)
        return subprocess.run(cmd, capture_output=True, text=True, check=False, cwd=cwd)

    return run


# shipmill.scripts.retro, run in a child process with the read token's environment (spec 112);
# S-148-12 takes the in-process call with the environment passed
_RETRO = (sys.executable, "-P", "-m", "shipmill.scripts.retro")
_INTAKE_STATE = script_commands.COMMANDS[script_commands.STATE]["intake"].parts  # its folders under skills/


def _intake_script() -> Path:
    """The script an intake read's command names, from the command table: _run_read and the
    intake runner run its module in process, and a runner given in its place gets the command
    as it was (S-148-6)"""
    return skills_dir().joinpath(*_INTAKE_STATE)


# (command, cwd, env) -> its run; cwd None: this process's, env None: this process's own
type _ReadRun = Callable[[list[str], Path | None, Mapping[str, str] | None], subprocess.CompletedProcess[str]]
type _CwdRunner = Callable[[list[str], Path | None], subprocess.CompletedProcess[str]]  # (command, cwd)


def _runs_intake(cmd: Sequence[str]) -> bool:
    """S-148-6: the intake_state.py command a read builds (its stand-ins read it as it was), which
    the package runs in process rather than as a child"""
    return len(cmd) >= 2 and cmd[0] == sys.executable and cmd[1] == str(_intake_script())


def _intake_in_process(
    cmd: Sequence[str], cwd: Path | None, env: Mapping[str, str] | None
) -> subprocess.CompletedProcess[str]:
    """S-148-6: shipmill.state.intake's run on the command's arguments, in the folder cwd and with
    env for the children it runs, its output and exit code as the script's process gave them"""
    intake = importlib.import_module("shipmill.state.intake")
    proc: subprocess.CompletedProcess[str] = intake.in_process(list(cmd[2:]), cwd, env)
    return proc


def _run_read(cmd: list[str], cwd: Path | None, env: Mapping[str, str] | None) -> subprocess.CompletedProcess[str]:
    if _runs_intake(cmd):
        return _intake_in_process(cmd, cwd, env)
    return gh_call.run(cmd, cwd, env)


def _reads_github(cmd: Sequence[str]) -> bool:
    """S-112-17: a gh read, or a script the read command runs (each one sys.executable runs),
    takes the read token; any other process (launchctl, sysctl) never sees it"""
    return bool(cmd) and cmd[0] in ("gh", sys.executable)


@dataclasses.dataclass(frozen=True, slots=True)
class _PersonReads:
    """Spec 112, A person's read commands read as the App: with the checkout's [agents] app_id,
    `status`, `queue` without --fleet, `goals report`, and `product plans` give each gh read and
    script they run the App's read token (spec 093's, through tick_read.settle, with the key a
    session uses: SHIPMILL_APP_KEY, else the default path) in that one command's environment,
    never in os.environ; a mint that fails with a shipmill error reads as the host. Settled once
    per command, before any read, with its one `reads as` line on stderr (S-112-20)"""

    run: _ReadRun
    environ: Mapping[str, str]
    home: Path
    api: Api
    signer: Signer

    def env(self, top: Path, repo: str) -> dict[str, str] | None:
        """The read token's environment as the App, None as the host"""
        git = Git(top)
        if git.ok("rev-parse", "--git-common-dir"):
            named = self.environ.get(APP_KEY, "")
            key = Path(named).expanduser() if named else None
            clock = partial(dt.datetime.now, dt.UTC)
            settled = tick_settle(
                top, repo, state_dir(git), key, self.home, clock, self.signer, self.api, write=True, reuse=True
            )
            shim: Callable[[ReadsAs], Path | None] | None = partial(_report_shim, top, repo, self.environ)
        else:
            settled = no_state(top, f"{top} is not a git checkout, so it has no state folder for the read token")
            shim = None
        reads = TickReads(settled, self.environ, shim, partial(_person_bucket, top, repo))  # S-155-3
        env = reads.env()
        found = reads.reads_as
        if found is None:
            raise ReleaseError("the read command's reads were never settled")
        line = reads_line(found, app_id_of(top) if found.identity is ReadIdentity.APP else None)
        if line is not None:
            print(line, file=sys.stderr)
        return env

    def runner(self, top: Path, repo: str) -> _CwdRunner:
        """Each command run in cwd, a GitHub read with the settled environment (S-112-17)"""
        env = self.env(top, repo)
        return lambda cmd, cwd: self.run(cmd, cwd, env if _reads_github(cmd) else None)

    def state_runner(self, top: Path, repo: str) -> StateRunner:
        found = self.runner(top, repo)
        return lambda cmd: found(cmd, None)


def _person_bucket(top: Path, repo: str, found: ReadsAs) -> str:
    """S-155-3: the bucket of a person's read command's App read token, the App's installation on
    the repo's owner, as `_report_shim`'s; the host's when the reads aren't the App's"""
    app_id = app_id_of(top) if found.identity is ReadIdentity.APP else None
    return Bucket.of_gate(app_id, repo).name


def _report_shim(top: Path, repo: str, environ: Mapping[str, str], found: ReadsAs) -> Path | None:
    """#2801 (D-124, S-114-3): a person's read command's `gh` shim, first on its reads' PATH as
    the tick's is, so every gh read the command and its scripts run goes through spec 114's
    budget at `report` priority on the App's installation on the repo's owner; none as the
    host, whose login is the person's own and whose reads keep their environment (S-112-21),
    and none without gh. Kept apart from the tick's, whose priority is `tick`, in the
    checkout's state folder"""
    if found.identity is not ReadIdentity.APP:
        return None
    path = environ.get("PATH", "")
    real = shutil.which(
        "gh", path=os.pathsep.join(p for p in path.split(os.pathsep) if BUDGET_SHIMS not in Path(p).parts)
    )
    if real is None:
        return None
    bucket = Bucket.of_gate(app_id_of(top), repo)
    folder = state_dir(Git(top)) / BUDGET_SHIMS / Priority.REPORT.value / bucket.name
    return write_shim(folder, Path(sys.executable), Path(real), bucket, Priority.REPORT)


def _person_reads(
    state: StateRunner | None,
    read_runner: _ReadRun | None,
    environ: Mapping[str, str],
    home: Path,
    api: Api,
    signer: Signer,
) -> _PersonReads:
    """read_runner, a test's, sees each read's environment; state, a test's runner without
    one, stands in for every run as before"""
    if read_runner is not None:
        return _PersonReads(read_runner, environ, home, api, signer)
    if state is None:
        return _PersonReads(_run_read, environ, home, api, signer)
    legacy = state

    def stand_in(cmd: list[str], cwd: Path | None, env: Mapping[str, str] | None) -> subprocess.CompletedProcess[str]:
        return legacy(cmd)

    return _PersonReads(stand_in, environ, home, api, signer)


def _report_read(args: argparse.Namespace, reads: Callable[[Path, str], _CwdRunner]) -> int:
    """Spec 112: `goals report` runs shipmill.scripts.retro gather --goals (S-112-22), `product
    plans` its intake_state.py --plans --goals in the checkout (S-112-23); each prints the
    script's stdout unchanged, passes its stderr through, and exits with its code. A malformed
    owner/name or a --checkout that isn't a folder exits 2 before the script runs; then reads,
    given the checkout and the repo, settles whose reads the script's are (S-112-17)"""
    repo = RepoName(args.slug).value
    checkout: Path = args.checkout
    if not checkout.is_dir():
        raise ReleaseError(f"--checkout {checkout} is not a folder")
    run = reads(checkout.resolve(), repo)
    if args.command == "goals":
        cmd = [*_RETRO, "gather", repo, "--goals"]
        cmd += ["--checkout", str(checkout), "--json"]
        for bot in args.bot:
            cmd += ["--bot", bot]
        proc = run(cmd, Path("."))
    else:
        cmd = [sys.executable, str(_intake_script()), repo, "--plans", "--goals", "--json"]
        if args.bot_login is not None:
            cmd += ["--bot-login", args.bot_login]
        if args.wip is not None:
            cmd += ["--wip", str(args.wip)]
        proc = run(cmd, checkout)
    sys.stderr.write(proc.stderr)
    sys.stdout.write(proc.stdout)
    return proc.returncode


def _move(
    root: Path,
    args: argparse.Namespace,
    path: _GhPath,
    login: Callable[[], str],
    environ: Mapping[str, str],
    intake: _IntakeRunner,
    say: Callable[[str], None],
) -> operations.Done:
    """Spec 108: `project add`, `focus`, `unfocus`, `hold`, and `resume`, in the checkout's own
    repo: the relay, then the label, through `shipmill gh`'s path; a failed label step exits
    with gh's code, naming the step and the relay's URL"""
    if not root.is_dir():
        raise ReleaseError(f"--repo {root} is not a folder")
    git = Git(root)
    if not git.ok("rev-parse", "--show-toplevel"):
        raise ReleaseError(f"project runs in the repo's checkout, and git can't read {root}: `git -C {root} status`")
    top = Path(git.run("rev-parse", "--show-toplevel").strip())
    repo = _origin_repo(top)
    if repo is None:
        raise ReleaseError(f"{top}'s origin isn't a GitHub repo, so project has no item to move")
    resolved = roles.resolve(roles.configured(top), login, environ.get(roles.GATE_MAINTAINER, ""))
    maintainers = frozenset(str(user).lower() for user in resolved[0].users)
    request = moves.Request(
        moves.Verb(args.move),
        args.number,
        args.by.removeprefix("@"),
        note=args.note,
        relayed_by=args.relayed_by,
        dry_run=args.dry_run,
    )
    hub = _MoveHub(top, repo, path, resolved, intake)
    return moves.run(request, hub, maintainers, say)


def _opportunity(
    root: Path,
    args: argparse.Namespace,
    path: _GhPath,
    login: Callable[[], str],
    environ: Mapping[str, str],
    say: Callable[[str], None],
) -> operations.Done:
    """Specs 107, 108: `opportunity accept` and `decline`: the relay, then `planned` or the close
    as not planned, through `shipmill gh`'s path"""
    if not root.is_dir():
        raise ReleaseError(f"--repo {root} is not a folder")
    git = Git(root)
    if not git.ok("rev-parse", "--show-toplevel"):
        raise ReleaseError(
            f"opportunity runs in the repo's checkout, and git can't read {root}: `git -C {root} status`"
        )
    top = Path(git.run("rev-parse", "--show-toplevel").strip())
    repo = _origin_repo(top)
    if repo is None:
        raise ReleaseError(f"{top}'s origin isn't a GitHub repo, so opportunity has no item to move")
    resolved = roles.resolve(roles.configured(top), login, environ.get(roles.GATE_MAINTAINER, ""))
    maintainers = frozenset(str(user).lower() for user in resolved[0].users)
    request = moves.OpportunityRequest(
        args.move,
        args.number,
        args.by.removeprefix("@"),
        goal=getattr(args, "goal", None),
        reason=getattr(args, "reason", None),
        note=args.note,
        relayed_by=args.relayed_by,
        dry_run=args.dry_run,
    )
    hub = _MoveHub(top, repo, path, resolved, _intake_runner(None))
    return moves.run_opportunity(request, hub, maintainers, lambda: _accept_goals(top), say)


class _MoveHub(_AnswerHub):
    """The moves' GitHub calls: answer's, a label step, and the heads as intake reads them"""

    def __init__(
        self,
        top: Path,
        repo: str,
        path: _GhPath,
        resolved: tuple[roles.ResolvedRole, ...],
        intake: _IntakeRunner,
    ) -> None:
        super().__init__(top, repo, path)
        self._resolved = resolved
        self._intake = intake

    def label(self, item: answer.Item, add: str | None, remove: str | None) -> model.Labelled:
        group = "pr" if item.kind is model.Kind.PULL else "issue"
        edit = ["--add-label", add] if add is not None else ["--remove-label", remove or ""]
        code, out = _through_gh(self._top, self._path, [group, "edit", str(item.number), "-R", self._repo, *edit])
        if code != 0:
            raise moves.StepFailed(f"gh {group} edit exited {code}: {out.strip()[:200]}", code)
        return _labelled(self._repo, item.number, add, None if add is not None else remove or None)

    def close(self, item: answer.Item) -> model.ItemClosed:
        # through `gh issue close`, whose sub-issue hold shipmill gh reads in that form alone (#1313): it
        # prints no closedAt, so the close drops the row and the kept listing (spec 158 section 11)
        argv = ["issue", "close", str(item.number), "-R", self._repo, "--reason", "not planned"]
        code, out = _through_gh(self._top, self._path, argv)
        if code != 0:
            raise moves.StepFailed(f"gh issue close exited {code}: {out.strip()[:200]}", code)
        return model.ItemClosed(model.ItemRef(self._repo, item.number), None, None, model.Closed.NOT_PLANNED)

    def repo_labels(self) -> frozenset[str]:
        route = f"repos/{self._repo}/labels"
        out = self._run(["api", "--paginate", route, "--jq", ".[].name"], f"api {route}")
        return frozenset(line.strip() for line in out.splitlines() if line.strip())

    def create_label(self, name: str, color: str, description: str) -> None:
        argv = ["label", "create", name, "-R", self._repo, "--color", color, "--description", description]
        code, out = _through_gh(self._top, self._path, argv)
        # gh prints a concurrent run's 422 "already exists" on stderr, which the capture doesn't
        # read, so a failed create reads the labels again: one there now counts as made
        if code != 0 and model.LabelName(name) not in model.Labels.of(self.repo_labels()):
            raise ReleaseError(f"gh label create {name} exited {code}: {out.strip()[:200]}; nothing was written")

    def projects(self, bot_login: str) -> moves.Projects:
        cmd = [
            sys.executable,
            str(_intake_script()),
            self._repo,
            "--projects",
            "--json",
            "--bot-login",
            bot_login,
            *roles.arguments(self._resolved),
        ]
        proc = self._intake(cmd, self._top)
        sys.stderr.write(proc.stderr)
        if proc.returncode not in (0, 1) or not proc.stdout.strip():  # 1: an action is due, rows printed
            raise ReleaseError(f"intake_state.py --projects exited {proc.returncode}, so the heads can't be read")
        return moves.read_projects(proc.stdout)


class _CheckHub(_MoveHub):
    """`project check`'s GitHub calls: the moves', an issue's creation, and the link"""

    def __init__(
        self,
        top: Path,
        repo: str,
        path: _GhPath,
        resolved: tuple[roles.ResolvedRole, ...],
        intake: _IntakeRunner,
        chains: link.ChainsRunner,
    ) -> None:
        super().__init__(top, repo, path, resolved, intake)
        self._chains = chains

    def create(self, title: str, body: str) -> str:
        folder = self._top / "tmp"
        folder.mkdir(exist_ok=True)
        with tempfile.NamedTemporaryFile("w", suffix=".md", dir=folder, delete=False, encoding="utf-8") as file:
            file.write(body)
        written = Path(file.name)
        try:
            out = self._run(
                ["issue", "create", "-R", self._repo, "--title", title, "--body-file", str(written)], "issue create"
            )
        finally:
            written.unlink()
        lines = [line.strip() for line in out.splitlines() if line.strip()]
        if not lines:
            raise ReleaseError("gh issue create printed no issue URL")
        return lines[-1]

    def link_child(self, head: int, child: int) -> None:
        request = link.LinkRequest(False, model.ItemRef(self._repo, head), model.ItemRef(self._repo, child), True)
        proc = self._chains(request.command(sys.executable, link.chains_script()), self._top)
        sys.stderr.write(proc.stderr)
        if proc.returncode != 0:
            raise moves.StepFailed(
                f"chains.py link exited {proc.returncode}: {proc.stdout.strip()[:200]}", proc.returncode
            )


def _read_text(flag: str, path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except FileNotFoundError:
        raise ReleaseError(f"{flag} {path} is missing") from None
    except (OSError, UnicodeDecodeError) as exc:
        raise ReleaseError(f"{flag} {path} can't be read as UTF-8 text: {exc}") from None


def _project_check(
    root: Path,
    args: argparse.Namespace,
    path: _GhPath,
    login: Callable[[], str],
    environ: Mapping[str, str],
    reads: tuple[_IntakeRunner, link.ChainsRunner],
) -> int:
    """Spec 108: `project check`, in the checkout's own repo: the check issue through `shipmill
    gh`'s path, then its link as the head's sub-issue as `shipmill link --child` writes it"""
    request = moves.CheckRequest(
        args.number,
        args.title,
        _read_text("--check-file", args.check_file),
        None if args.cleanup_file is None else _read_text("--cleanup-file", args.cleanup_file),
        args.dry_run,
    )
    if not root.is_dir():
        raise ReleaseError(f"--repo {root} is not a folder")
    git = Git(root)
    if not git.ok("rev-parse", "--show-toplevel"):
        raise ReleaseError(f"project runs in the repo's checkout, and git can't read {root}: `git -C {root} status`")
    top = Path(git.run("rev-parse", "--show-toplevel").strip())
    repo = _origin_repo(top)
    if repo is None:
        raise ReleaseError(f"{top}'s origin isn't a GitHub repo, so project has no item to move")
    # the roles intake_state.py counts a relayed stop by, so a head with a stop pending reads it
    resolved = roles.resolve(roles.configured(top), login, environ.get(roles.GATE_MAINTAINER, ""))
    hub = _CheckHub(top, repo, path, resolved, *reads)
    try:
        return moves.run_check(request, hub, print)
    except moves.StepFailed as exc:
        print(f"shipmill: {exc}", file=sys.stderr)
        return exc.code


def _revert_open(root: Path, args: argparse.Namespace, path: _GhPath) -> int:
    """Spec 079: `revert open`, in the checkout's own repo, its GitHub reads and writes through
    `shipmill gh`'s path, as the App only; prints the pull request's URL and each reopened issue"""
    if not root.is_dir():
        raise ReleaseError(f"--repo {root} is not a folder")
    git = Git(root)
    if not git.ok("rev-parse", "--show-toplevel"):
        raise ReleaseError(
            f"revert open runs in the repo's checkout, and git can't read {root}: `git -C {root} status`"
        )
    top = Path(git.run("rev-parse", "--show-toplevel").strip())
    repo = _origin_repo(top)
    if repo is None:
        raise ReleaseError(
            f"{top}'s origin isn't a GitHub repo, so revert open has no repo to open the pull request in"
        )
    request = revert.Request(
        tuple(args.pulls), args.run, spec_open.SessionFlag.of(args.session, path.environ)
    )  # S-119-5
    hub = _RevertHub(top, repo, path)
    leaks = _RevertLeaks(top, repo, _through_vet(top, path))
    opened = revert.open_revert(top, repo, request, hub, hub, lambda: _revert_app(top, path), leaks)
    sys.stdout.write(opened.text())
    return 0


REVERT_PUSH_FIX = "Take the private term or the secret out of the commits the reverts undo, then revert by hand"


def _revert_app(top: Path, path: _GhPath) -> str:
    """S-079-8: the App's bot login, which every revert write is made as (D-54) and the merges it
    reverts must be by; without [agents] app_id, or without the App's key, it exits 2 before any
    GitHub write, whatever [agents] identity says"""
    identity = gh_identity_of(top)
    if identity.app_id is None:
        if identity.identity is WriteAs.NONE:
            raise _owners_choice(_refused_repo(top, top, _known_origin(top), None))
        raise ReleaseError(
            f"the App isn't available: {CONFIG_PATH} sets no [agents] app_id, and revert open writes as the App "
            "alone and reverts only the App's merges (spec 079, D-54); nothing was written"
        )
    key = require_key(session_key(identity.app_id, path.environ, path.home))
    return app_login(path.reach.signer, path.reach.api)(identity.app_id, key)


@dataclass(frozen=True, slots=True)
class _RevertLeaks:
    """spec 081: revert open's leak check, the body to the checkout's repo and the push to origin"""

    top: Path
    repo: str
    vet: _Vet

    def body(self, text: str) -> None:
        self.vet.check("shipmill revert open", [Text("the body", text)], self.repo)

    def push(self, refspec: str) -> None:
        sent = outgoing(Git(self.top), Push(REMOTE, (refspec,)))
        self.vet.check("shipmill revert open", sent.texts, sent.repo, REVERT_PUSH_FIX, sent.placed)


class _RevertHub:
    """revert open's GitHub calls, each one `shipmill gh`'s (`_gh`): its reads and its writes as
    the App, with the agent marker on every body it writes (D-62)"""

    def __init__(self, top: Path, repo: str, path: _GhPath) -> None:
        self._top = top
        self._repo = repo
        self._path = path

    def _write(self, gh_args: list[str], what: str) -> str:
        code, out = _through_gh(self._top, self._path, gh_args)
        if code != 0:
            raise ReleaseError(f"{what} exited {code}")
        return out

    def text(self, args: list[str]) -> str:
        filled = [arg.replace("{owner}/{repo}", self._repo) for arg in args]
        code, out = _through_gh(self._top, self._path, ["api", *filled])
        if code != 0:
            raise ReleaseError(f"gh api {' '.join(filled)[:200]} exited {code}")
        return out

    def create_label(self, name: str, color: str, description: str) -> None:
        args = ["label", "create", name, "-R", self._repo, "--color", color, "--description", description]
        self._write(args, f"gh label create {name}")

    def open_pull(self, title: str, body: str, head: str, base: str, label: str) -> str:
        args = ["pr", "create", "-R", self._repo, "--head", head, "--base", base, "--title", title, "--body", body]
        lines = [line.strip() for line in self._write([*args, "--label", label], "gh pr create").splitlines()]
        found = [line for line in lines if line]
        if not found:
            raise ReleaseError("gh pr create printed no pull request URL")
        return found[-1]

    def comment(self, number: int, body: str) -> None:
        argv = ["issue", "comment", str(number), "-R", self._repo, "--body", body]
        code, out = _through_gh(self._top, self._path, argv, composed_pairs=REVERT_PAIRS)  # its reverted pair
        if code != 0:
            raise ReleaseError(f"gh issue comment {number} exited {code}")

    def reopen(self, number: int) -> None:
        self._write(["issue", "reopen", str(number), "-R", self._repo], f"gh issue reopen {number}")


# S-160-3 (D2): the kinds no session writes that each operation's own route composes, which
# WRITER_BY_OPERATION passes on that route alone; the status comment's is `--status`'s own
POOL_PAIRS = ComposedPairs.of("pool-review", "pool-run", "pool-state", "decided")
RELAY_PAIRS = ComposedPairs.of("relay", "decision-note")  # decision answer, note and veto, and the moves
ASKING_PAIRS = ComposedPairs.of("needs-decision", "relay-refused", "decided")  # decision ask and decide
REVERT_PAIRS = ComposedPairs.of("reverted")
READINGS_PAIRS = ComposedPairs.of("readings", "read")
WAIT_PAIRS = ComposedPairs.of("waits-on")
REVIEW_PAIRS = ComposedPairs.of(*review_marks.KINDS)


def _through_gh(
    top: Path,
    path: _GhPath,
    gh_args: list[str],
    *,
    composed_relay: bool = False,
    composed_wait: bool = False,
    composed_record: bool = False,
    composed_pairs: ComposedPairs = NO_PAIRS,
    ran: list[list[str]] | None = None,
    settles: bool = False,
) -> tuple[int, str]:
    """gh's exit code and output for gh_args, run as `shipmill gh` runs them (`_gh`), its output
    read through the capture. composed_relay: gh_args post the relay a command of specs 107 and
    108 composed and read back against its own reader, which answers a question, a plan, a
    project, or an opportunity, so `_gh` reads no needs-decision question for it (#1947).
    composed_wait: gh_args post the hold `shipmill wait` composed (S-147-10). composed_record:
    gh_args write the question, decided comment, or verdict an operation of spec 150 composed
    (S-150-12). composed_pairs: the kinds no session writes whose pairs gh_args write as the
    operation composed them (S-160-3). ran, when given, gets each argv gh ran, such as a status
    write's create or edit. settles: a status write's route settles its item's row itself, as
    a hand-run `shipmill gh` does; an operation leaves it to its own settle, which names the
    write's change (spec 158 section 11)"""
    said: list[str] = []
    capture = path.readers.current

    def runner(argv: Sequence[str], env: Mapping[str, str]) -> int:
        code, out = capture(argv, env)
        said.append(out)
        if ran is not None:
            ran.append(list(argv))
        return code

    code = _gh(
        top,
        gh_args,
        path.reach,
        path.environ,
        path.home,
        runner,
        path.readers,
        composed_relay=composed_relay,
        composed_wait=composed_wait,
        composed_record=composed_record,
        composed_pairs=composed_pairs,
        settles=settles,
    )
    return code, "".join(said)


def _progress_or_wait(
    root: Path, args: argparse.Namespace, path: _GhPath, chains: link.ChainsRunner, live: _LiveGraph | None = None
) -> int:
    """Spec 147: `shipmill progress` and `shipmill wait`, in the checkout's repo (or -R's), their
    reads and writes through `shipmill gh`'s path; --json prints the operation's one object.
    Spec 161 section 10: `progress --holds` appends the still-open list from live's read of the
    item; without it, progress reads only the status comment it edits"""
    as_json = bool(args.json)
    say: Callable[[str], None] = (lambda _line: None) if as_json else print
    item = f"{args.item_repo or _known_origin(root) or '<repo>'}#{args.number}"
    top: Path | None = None
    try:
        top = _checkout_top(root, args.command)
        repo = args.item_repo or _origin_repo(top)
        if repo is None:
            raise ReleaseError(f"{top}'s origin isn't a GitHub repo; name the item's repo with -R owner/name")
        item = f"{repo}#{args.number}"
        if args.command == "progress":
            written = _progress_request(args)
            if args.holds:
                if live is None:
                    raise ReleaseError("progress --holds has no live read of the item")
                holds = progress_mod.holds_text(live(top, model.ItemRef(repo, args.number), None))
                written = progress_mod.with_holds(written, holds)
            done = progress_mod.run(written, _ProgressHub(top, repo, path), say)
        else:
            request = wait_mod.WaitRequest(args.number, args.on, args.why, args.turn, args.dry_run, args.linked)
            done = wait_mod.run(request, _WaitHub(top, repo, path, chains), say)
        done = _settled(top, args.command, done, path.settle_login())
    except ReleaseError as exc:
        if top is not None:
            _settled_partial(top, args.command, exc, path.settle_login())
        if not as_json:
            raise
        print(operations.as_json(args.command, item, exc))
        return 2
    if as_json:
        print(operations.as_json(args.command, item, done))
    return 0


def _readings(root: Path, args: argparse.Namespace, path: _GhPath) -> int:
    """Spec 160: `shipmill readings record` and `show`, in the checkout's repo (or -R's), their
    reads and writes through `shipmill gh`'s path; --json prints one object"""
    as_json = bool(args.json)
    say: Callable[[str], None] = (lambda _line: None) if as_json else print
    operation = f"readings {args.readings_command}"
    item = f"{args.item_repo or _known_origin(root) or '<repo>'}#{args.number}"
    top: Path | None = None
    try:
        top = _checkout_top(root, operation)
        repo = args.item_repo or _origin_repo(top)
        if repo is None:
            raise ReleaseError(f"{top}'s origin isn't a GitHub repo; name the item's repo with -R owner/name")
        item = f"{repo}#{args.number}"
        hub = _ReadingsHub(top, repo, path)
        if args.readings_command == "show":
            owed = readings_mod.show(args.number, hub)
            if as_json:
                print(json.dumps({"item": item, "texts": readings_mod.as_json(owed)}))
            else:
                for one in owed:
                    print(one.line)
                if not owed:
                    print(f"{item} has no text owed a reading")
            return 0
        request = readings_mod.RecordRequest(args.number, args.of, args.edited, tuple(args.keys), args.dry_run)
        done = _settled(top, operation, readings_mod.record(request, hub, say), path.settle_login())
    except ReleaseError as exc:
        if top is not None:
            _settled_partial(top, operation, exc, path.settle_login())
        if not as_json:
            raise
        print(operations.as_json(operation, item, exc))
        return 2
    if as_json:
        print(operations.as_json(operation, item, done))
    return 0


def _assigned(node: Mapping[str, object]) -> tuple[str, ...]:
    """The logins GitHub's GraphQL node of an issue is assigned to; none for a pull request's,
    read without them. One GitHub gives malformed is refused"""
    if "assignees" not in node:
        return ()
    assigned = node["assignees"]
    nodes = assigned.get("nodes") if isinstance(assigned, Mapping) else None
    if not isinstance(nodes, list) or not all(
        isinstance(n, Mapping) and isinstance(n.get("login"), str) for n in nodes
    ):
        raise ReleaseError(f"an issue's assignees are {{nodes {{login}}}}, got {assigned!r}")
    return tuple(str(n["login"]) for n in nodes)


class _ReadingsHub:
    """readings' GitHub calls, each one `shipmill gh`'s (`_gh`)"""

    _QUERY = (
        "query($owner: String!, $name: String!, $number: Int!, $after: String) { repository(owner: $owner, "
        "name: $name) { issueOrPullRequest(number: $number) { ... on Issue { %s } ... on PullRequest { %s } } } }"
    )
    _TEXT = "body createdAt lastEditedAt author { __typename login } authorAssociation"
    _FIELDS = (
        _TEXT
        + " comments(first: 100, after: $after) { pageInfo { hasNextPage endCursor } nodes { databaseId "
        + _TEXT
        + " } }"
    )
    # spec 160 section 1: an issue's assignees, read in the same query, since their comments after
    # its newest hand-off are owed a reading; a pull request's are no such
    _ISSUE = _FIELDS + " assignees(first: 100) { nodes { login } }"

    def __init__(self, top: Path, repo: str, path: _GhPath) -> None:
        self._top = top
        self._repo = repo
        self._path = path
        self._assignees: dict[int, tuple[str, ...]] = {}

    @property
    def repo(self) -> str:
        return self._repo

    def viewer(self) -> str:
        return _AnswerHub(self._top, self._repo, self._path).viewer()

    def app(self) -> str | None:
        if app_id_of(self._top) is None:
            return None
        login = self.viewer()
        return login if login.endswith("[bot]") else f"{login}[bot]"

    def texts(self, number: int) -> list[readings_mod.Text]:
        owner, name = self._repo.split("/", 1)
        query = self._QUERY % (self._ISSUE, self._FIELDS)
        found: list[readings_mod.Text] = []
        after: str | None = None
        while True:
            argv = ["api", "graphql", "-f", f"query={query}", "-f", f"owner={owner}", "-f", f"name={name}"]
            argv += ["-F", f"number={number}"] + ([] if after is None else ["-f", f"after={after}"])
            code, out = _through_gh(self._top, self._path, argv)
            if code != 0:
                raise ReleaseError(f"{self._repo}#{number}'s texts can't be read (gh api graphql exited {code})")
            try:
                node = json.loads(out)["data"]["repository"]["issueOrPullRequest"]
            except json.JSONDecodeError, KeyError, TypeError:
                raise ReleaseError(f"gh api graphql answered no item for {self._repo}#{number}") from None
            if not isinstance(node, dict) or "comments" not in node:
                raise ReleaseError(f"{self._repo}#{number} is no issue or pull request")
            if after is None:
                found.append(readings_mod.text_of(node, None))
                self._assignees[number] = _assigned(node)
            comments = node["comments"]
            for comment in comments["nodes"]:
                found.append(readings_mod.text_of(comment, comment.get("databaseId")))
            if not comments["pageInfo"]["hasNextPage"]:
                return found
            after = str(comments["pageInfo"]["endCursor"])

    def assignees(self, number: int) -> tuple[str, ...]:
        if number not in self._assignees:
            self.texts(number)
        return self._assignees[number]

    def create(self, number: int, body: str) -> model.Commented:
        return _post_comment(self._top, self._path, self._repo, number, body, composed_pairs=READINGS_PAIRS)

    def edit(self, number: int, comment: int, body: str) -> model.CommentEdited:
        written = _comment_file(self._top, body)
        route = f"repos/{self._repo}/issues/comments/{comment}"
        try:
            argv = ["api", "-X", "PATCH", route, "-F", f"body=@{written}"]
            code, out = _through_gh(self._top, self._path, argv, composed_pairs=READINGS_PAIRS)
        finally:
            written.unlink()
        if code != 0:
            raise ReleaseError(f"gh api -X PATCH {route} exited {code}")
        what = f"gh api -X PATCH {route}"
        ref = model.ItemRef(self._repo, number)
        return _answered(ref, out, what, lambda found: comment_edited(ref, body, found, what))


def _asking(root: Path, args: argparse.Namespace, path: _GhPath) -> int:
    """Spec 150: `decision ask`, `decision decide`, and `triage verdict`, in the checkout's repo (or
    -R's), their reads and writes through `shipmill gh`'s path; --json prints the operation's one
    object, and a write that failed after the record posted names it as `written`"""
    as_json = bool(args.json)
    say: Callable[[str], None] = (lambda _line: None) if as_json else print
    operation = f"{args.command} {args.move}"
    number = "new" if args.number is None else str(args.number)
    item = f"{args.item_repo or _known_origin(root) or '<repo>'}#{number}"
    top: Path | None = None
    try:
        top = _checkout_top(root, operation)
        repo = args.item_repo or _origin_repo(top)
        if repo is None:
            raise ReleaseError(f"{top}'s origin isn't a GitHub repo; name the item's repo with -R owner/name")
        item = f"{repo}#{number}"
        hub = _AskingHub(top, repo, path)
        if args.command == "triage":
            request = asking.VerdictRequest(
                args.number,
                asking.Verdict(args.verdict),
                _record_text(args.plan_file, "--plan-file"),
                tuple(args.files),
                args.to,
                tuple(args.serves),
                args.waits,
                args.when,
                args.dry_run,
            )
            done = asking.verdict(request, hub, say)
        elif args.move == "decide":
            decide_request = asking.DecideRequest(
                args.number, args.to, args.zone, args.text, args.why, args.not_taken, args.dry_run
            )
            done = asking.decide(decide_request, hub, say)
        else:
            ask_request = asking.AskRequest(
                args.number,
                args.to,
                args.question,
                tuple(args.option),
                args.recommended,
                args.zone,
                tuple(args.asked_for),
                "" if args.details_file is None else _record_text(args.details_file, "--details-file"),
                args.new,
                tuple(args.label),
                args.recheck,
                None if args.relay_refused is None else asking.RelayRefused(args.relay_refused),
                None if args.proposal_file is None else _record_text(args.proposal_file, "--proposal-file"),
                args.dry_run,
            )
            done = asking.ask(ask_request, hub, say)
        done = _settled(top, operation, done, path.settle_login())
    except ReleaseError as exc:
        if top is not None:
            _settled_partial(top, operation, exc, path.settle_login())
        if not as_json:
            if isinstance(exc, operations.Written):
                print(f"shipmill: {exc}", file=sys.stderr)
                return 2
            raise
        print(operations.as_json(operation, item, exc))
        return 2
    if as_json:
        print(operations.as_json(operation, item, done))
    return 0


def _pr_open(root: Path, args: argparse.Namespace, path: _GhPath) -> int:
    """Spec 156: `pr open` in the checkout's repo, its reads through git and its write through
    `shipmill gh`'s composed route; --json prints the operation's one object"""
    as_json = bool(args.json)
    say: Callable[[str], None] = (lambda _line: None) if as_json else print
    item = f"{_known_origin(root) or '<repo>'}#new"
    try:
        top = _checkout_top(root, pr_open_mod.WHAT)
        repo = _origin_repo(top)
        if repo is None:
            raise ReleaseError(f"{top}'s origin isn't a GitHub repo, so {pr_open_mod.WHAT} has no repo to open it in")
        item = f"{repo}#new"
        request = pr_open_mod.OpenRequest(
            args.title,
            _record_text(args.body_file, "--body-file"),
            args.serves,
            tuple(args.files or ()),
            args.order,
            args.proof,
            None if args.kind is None else pr_open_mod.PlanKind(args.kind),
            args.tests_changed,
            args.head,
            args.base,
            tuple(args.label),
            args.draft,
            args.session,
            args.as_host,
            args.dry_run,
            args.part_of,
        )
        done = pr_open_mod.run(request, _PrOpenHub(top, repo, path), path.environ, say)
    except ReleaseError as exc:
        if not as_json:
            raise
        print(operations.as_json(pr_open_mod.OPERATION, item, exc))
        return 2
    if as_json:
        print(operations.as_json(pr_open_mod.OPERATION, item, done))
    return 0


class _PrOpenHub:
    """`pr open`'s reads, through git alone (no GitHub read before the write), its leak check
    as `shipmill gh` runs it, and its write on `shipmill gh`'s composed route (`_through_gh`), so
    the identity, the marker, and the checks before gh are the ones `shipmill gh pr create` has"""

    def __init__(self, top: Path, repo: str, path: _GhPath) -> None:
        self._top = top
        self._repo = repo
        self._path = path

    def default_branch(self) -> pr_open_mod.DefaultBranch:
        ref = default_ref(self._top, str(_plan_gate().DIRECTION), pr_open_mod.WHAT)
        git = Git(self._top)
        named = git.run("rev-parse", "--abbrev-ref", ref).strip() if ref == DEFAULT_REF else ref
        branch = named.removeprefix(f"{REMOTE}/")
        if not branch or branch == named:
            raise ReleaseError(f"{pr_open_mod.WHAT} is refused: {ref} names no branch of {REMOTE} ({named!r})")
        return pr_open_mod.DefaultBranch(branch, lambda file: git.show(ref, file))

    def current_branch(self) -> str:
        branch = Git(self._top).run("branch", "--show-current").strip()
        if not branch:
            raise ReleaseError(
                f"{pr_open_mod.WHAT} is refused: the checkout at {self._top} is on no branch (a detached head); "
                "switch to the pull request's branch, or pass --head"
            )
        return branch

    def app(self) -> bool:
        return app_id_of(self._top) is not None

    def leaks(self, texts: Sequence[tuple[str, str]]) -> list[pr_open_mod.Leak]:
        readers = self._path.readers
        reach = _Reach(find_gh(self._path.environ), as_host(self._path.environ), readers.current, readers.probe)
        vet = _Vet(
            Private.load(readers.private_home),
            self._top,
            functools.cache(functools.partial(_visibility, reach=reach)),
            reach.env,
            referenced=functools.cache(functools.partial(_referenced_visibility, reach=reach)),
            agents=has_agents(self._top),
        )
        found: list[Finding] = []
        calls: list[int] = []

        def placed(findings: Sequence[Finding]) -> list[Finding]:
            # the first call places the findings; the next the high-entropy warnings, which
            # shipmill gh prints when it writes, so a refusal's --json leaves stderr empty
            calls.append(1)
            if len(calls) > 1:
                return []
            found.extend(findings)
            return list(findings)

        try:
            vet.check(pr_open_mod.WHAT, [Text(where, text) for where, text in texts], self._repo, placed=placed)
        except LeakRefused as exc:
            if found:
                return [pr_open_mod.Leak(f.where, f.detector.value) for f in dict.fromkeys(found)]
            return [pr_open_mod.Leak("the pull request", kind) for kind in exc.kinds or ("a leak",)]
        return []

    def open_pull(
        self, title: str, body: str, head: str, base: str, labels: Sequence[str], draft: bool, as_host: bool
    ) -> str:
        written = _comment_file(self._top, body)
        argv = [*([AS_HOST] if as_host else []), "pr", "create", "-R", self._repo, "--head", head, "--base", base]
        argv += ["--title", title, "--body-file", str(written)]
        for label in labels:
            argv += ["--label", label]
        if draft:
            argv.append("--draft")
        try:
            code, out = _through_gh(self._top, self._path, argv, composed_record=True)
        finally:
            written.unlink()
        if code != 0:
            raise ReleaseError(f"gh pr create exited {code}: {out.strip()[:200]}")
        found = [line.strip() for line in out.splitlines() if line.strip()]
        if not found:
            raise ReleaseError("gh pr create printed no pull request URL")
        return found[-1]


def _record_text(name: str, flag: str) -> str:
    """A file's text for an operation of spec 150; BAD_ARGUMENTS when it can't be read"""
    try:
        return Path(name).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise operations.refuse(operations.Code.BAD_ARGUMENTS, f"{flag} {name} can't be read: {exc}") from None


# the failed conclusions of a check run and the failed states of a status context (#1028)
_CHECK_FAILED = frozenset({"FAILURE", "CANCELLED", "TIMED_OUT", "ACTION_REQUIRED", "STARTUP_FAILURE", "ERROR"})


class _AskingHub:
    """Spec 150's reads and writes, each one `shipmill gh`'s (`_through_gh`); the records the
    operations compose go on the composed route (S-150-12)"""

    _ROWS_JQ = (
        '.[] | [(.user.login // "ghost"), (.author_association // "NONE"), (.body // ""), (.html_url // ""), .id, '
        "(.created_at // null), (.updated_at // null)] | @json"
    )

    def __init__(self, top: Path, repo: str, path: _GhPath) -> None:
        self._top = top
        self._repo = repo
        self._path = path
        # an item of another listed repo of the product goes through the coordinator's token, as
        # `shipmill gh --product` does (S-038-9); the checkout's own repo through the session's
        origin = _origin_repo(top)
        self._lead = [] if origin is not None and origin.lower() == repo.lower() else ["--product", repo]

    @property
    def repo(self) -> str:
        return self._repo

    def _run(self, gh_args: list[str], what: str, *, composed: bool = False) -> str:
        pairs = ASKING_PAIRS if composed else NO_PAIRS
        code, out = _through_gh(
            self._top, self._path, [*self._lead, *gh_args], composed_record=composed, composed_pairs=pairs
        )
        if code != 0:
            raise ReleaseError(f"gh {what} exited {code}: {out.strip()[:200]}")
        return out

    def _json(self, gh_args: list[str], what: str) -> Any:
        try:
            return json.loads(self._run(gh_args, what))
        except json.JSONDecodeError:
            raise ReleaseError(f"gh {what} answered no JSON") from None

    def facts(self, number: int) -> asking.Facts:
        route = f"repos/{self._repo}/issues/{number}"
        data = self._json(["api", route], f"api {route}")
        if not isinstance(data, dict) or data.get("state") not in ("open", "closed"):
            raise ReleaseError(f"gh api {route} answered no issue's state, so #{number} can't be read")
        pull = "pull_request" in data
        body = str(data.get("body") or "")
        if not pull:
            return asking.Facts(number, model.Kind.ISSUE, data["state"] == "open", body)
        view = self._json(
            ["pr", "view", str(number), "-R", self._repo, "--json", "headRefOid,statusCheckRollup"], "pr view"
        )
        head = view.get("headRefOid") if isinstance(view, dict) else None
        if not isinstance(head, str) or len(head) != 40:
            raise ReleaseError(f"gh pr view {number} named no head, so its question can't name one")
        rollup = view.get("statusCheckRollup") or []
        pending = failed = 0
        for check in rollup:
            if check.get("__typename") == "StatusContext":
                state = str(check.get("state") or "")
                pending += state in ("PENDING", "EXPECTED")
                failed += state in _CHECK_FAILED
            else:
                pending += check.get("status") != "COMPLETED"
                failed += check.get("status") == "COMPLETED" and str(check.get("conclusion") or "") in _CHECK_FAILED
        checks = asking.Checks(len(rollup), pending, failed)
        return asking.Facts(number, model.Kind.PULL, data["state"] == "open", body, head, checks)

    def rows(self, number: int) -> list[asking.Row]:
        route = f"repos/{self._repo}/issues/{number}/comments"
        out = self._run(["api", "--paginate", route, "--jq", self._ROWS_JQ], f"api {route}")
        rows: list[asking.Row] = []
        for line in out.splitlines():
            if not line.strip():
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                raise ReleaseError(f"{self._repo}#{number}'s comments aren't JSON") from None
            if not (
                isinstance(row, list)
                and len(row) == 7
                and all(isinstance(part, str) for part in row[:4])
                and (row[4] is None or type(row[4]) is int)
                and all(part is None or isinstance(part, str) for part in row[5:])
            ):
                raise ReleaseError(f"gh printed {line[:80]!r}, not a comment of {self._repo}#{number}")
            rows.append(asking.Row(row[0], row[1], row[2], row[3], row[4], row[5], row[6]))
        return rows

    def bot_login(self) -> str | None:
        if app_id_of(self._top) is None:
            return None
        login = _AnswerHub(self._top, self._repo, self._path).viewer()
        return login if login.endswith("[bot]") else f"{login}[bot]"

    def agents(self) -> bool:
        return has_agents(self._top)

    def zones(self) -> frozenset[str]:
        return decision_label.known_zones()

    def _policy(self) -> Policy:
        return policy_at(Git(self._top), DEFAULT_REF)

    def level(self, zone: str) -> decide.Level | None:
        rows = decide.levels(self._policy().decisions, self._policy().autonomy)
        found = next((row for row in rows if row.zone.value == zone), None)
        if found is None:
            raise ReleaseError(f"the zone {zone} has no level on {DEFAULT_REF}")
        return found.level

    def veto_hours(self) -> int:
        return int(self._policy().decisions.veto_hours)

    def goals(self) -> frozenset[str]:
        return frozenset(str(item.id) for item in product.read(self._top).goals)

    def vet(self, number: int, pull: bool, body: str) -> list[operations.Refusal]:
        argv = ["pr" if pull else "issue", "comment", str(number), "-R", self._repo, "--body", body]
        return _vetted(self._top, self._path, argv, self._repo, f"the record on {self._repo}#{number}")

    def comment(self, number: int, pull: bool, body: str) -> model.Commented:
        return _post_comment(
            self._top,
            self._path,
            self._repo,
            number,
            body,
            lead=self._lead,
            composed_record=True,
            composed_pairs=ASKING_PAIRS,
        )

    def create_issue(self, title: str, body: str, labels: Sequence[str]) -> model.Created:
        for label in labels:
            self._ensure_label(label)
        written = _comment_file(self._top, body)
        argv = ["issue", "create", "-R", self._repo, "--title", title, "--body-file", str(written)]
        for label in labels:
            argv += ["--label", label]
        try:
            out = self._run(argv, "issue create", composed=True)
        finally:
            written.unlink()
        # through `gh issue create`, which credits the decider under [agents] author = "decider" (spec 051) and
        # prints a URL alone: the change holds no body, author or times, so the issue gets no row and the
        # kept listing is dropped (spec 158 section 11)
        url = _comment_url(out, "gh issue create")
        number = url.rstrip("/").rsplit("/", 1)[-1]
        if not number.isdigit():
            raise ReleaseError(f"gh issue create printed {url!r}, no issue URL")
        ref = model.ItemRef(self._repo, int(number))
        return model.Created(ref, model.Kind.ISSUE, title, url, labels=model.Labels.of(labels))

    def _ensure_label(self, label: str) -> None:
        route = f"repos/{self._repo}/labels"
        out = self._run(["api", "--paginate", route, "--jq", ".[].name"], f"api {route}")
        if label in _listed_labels(out):
            return
        color, description = label_look(label)
        argv = ["label", "create", label, "-R", self._repo, "--color", color, "--description", description]
        code, _ = _through_gh(self._top, self._path, [*self._lead, *argv])
        again = self._run(["api", "--paginate", route, "--jq", ".[].name"], f"api {route}")
        if code != 0 and label not in _listed_labels(again):
            raise ReleaseError(f"gh label create {label} exited {code}")

    def add_label(self, number: int, pull: bool, label: str) -> model.Labelled:
        if label == DECIDED:
            self._ensure_label(label)
        group = "pr" if pull else "issue"
        self._run([group, "edit", str(number), "-R", self._repo, "--add-label", label], f"{group} edit")
        return _labelled(self._repo, number, label, None)


def _checkout_top(root: Path, command: str) -> Path:
    """The checkout's top folder; exit 2 when root is no folder or git can't read it"""
    if not root.is_dir():
        raise ReleaseError(f"--repo {root} is not a folder")
    git = Git(root)
    if not git.ok("rev-parse", "--show-toplevel"):
        raise ReleaseError(f"{command} runs in the repo's checkout, and git can't read {root}: `git -C {root} status`")
    return Path(git.run("rev-parse", "--show-toplevel").strip())


# the checkout and the --bot-login the rules are set with, once they are (D-62) -> what the item
# cache reads GitHub through
type _ItemReads = Callable[[Path, Callable[[], str | None]], item_cache.Reads]
# S-161-28: the checkout -> the direction's reads (its tree and its files) and the release-tag
# and goal-review reads `items show G-n` makes, the latter two given the cache and --fresh
type _GoalReads = Callable[[Path], _GoalRead]
# the checkout, the repo, the item cache and --fresh -> the rules items show derives with
type _ItemRules = Callable[[Path, str, item_cache.Cache, bool], model.Rules]
type _ItemLogin = Callable[[Path, str, item_cache.Cache, bool], str | None]


def _item_graphql(top: Path) -> item_list.GraphQL:
    """Spec 158: a GraphQL read through gh in the checkout, a transient failure run once more
    (gh_call); an answer with errors is the caller's to read, any other failure stops it"""

    def graphql(query: str, variables: Mapping[str, str]) -> dict[str, Any]:
        argv = ["gh", "api", "graphql", "-f", f"query={query}"]
        for name, value in variables.items():
            argv += ["-f", f"{name}={value}"]
        proc = gh_call.run(argv, top)
        try:
            answer: object = json.loads(proc.stdout)
        except ValueError:
            answer = None
        if isinstance(answer, dict) and (proc.returncode == 0 or answer.get("errors")):
            return answer
        said = (proc.stderr or proc.stdout).strip().splitlines()
        raise ReleaseError(f"gh api graphql exited {proc.returncode}: {said[-1] if said else 'no output'}")

    return graphql


def _item_reads(top: Path, bot_login: Callable[[], str | None]) -> item_cache.Reads:
    """The item cache's reads of GitHub, the App's own texts judged by its login (D-62, #2960)"""
    return item_cache.GitHubReads(_item_graphql(top), bot_login=bot_login)


def _checkout_direction(top: Path) -> str:
    """#3096: the checkout's direction as `product show --json --local` records it, read
    in-process at top's origin/HEAD by this shipmill, not by a uvx run in the current folder;
    a failed read is a ReleaseError naming it. Never kept: a read of the checkout (D-196)"""
    found = product.read_checkout(top)
    return json.dumps(found.record(today=dt.datetime.now(dt.UTC).date()), ensure_ascii=False)


def _item_login_of(signer: Signer, api: Api, home: Path) -> _ItemLogin:
    """#3172: the App bot's login `items show`'s rules are set with (status.read_login), the
    App's answer served from the cache's answers as the rules' other reads are, none kept under
    --fresh; read apart from the rules, so the list read the rules' hold read runs has its login
    before the rules are set"""

    def login_of(top: Path, repo: str, cache: item_cache.Cache, fresh: bool) -> str | None:
        stored = item_cache.StoredReads(cache, dt.timedelta(0) if fresh else model.AS_IS)

        def bot_login(app_id: int, key: Path) -> str | None:
            try:
                return stored.kept(f"app-login {app_id}", lambda: app_login(signer, api)(app_id, key))
            except ReleaseError as exc:  # its questions then read unanswered, as status says
                unknown = f"shipmill: the App's bot login is unknown, so its questions read unanswered: {exc}"
                print(unknown, file=sys.stderr)
                return None

        return status.read_login(repo, top, home, sys.platform, bot_login)

    return login_of


def _item_rules_of(
    login: LoginReader,
    maintainer: str,
    signer: Signer,
    api: Api,
    home: Path,
    execute: Callable[[list[str]], subprocess.CompletedProcess[str]] | None = None,
    direction: Callable[[Path], str] = _checkout_direction,
) -> _ItemRules:
    """Spec 158, #2924: the rules `items show` derives with, this version's triage rule over
    facts (`triage.rules_of`), set as `status --item`'s triage read is: the resolved roles, the
    App bot's login when its key is on this host, [agents] parked_days, [product] home, and
    [agents] retry_hours for a hand's retry; the hold read through execute, live; the direction
    read by direction in the checkout `items show` reads (#3096). #3114: an `item_rules.Setup`
    built from those typed values, with no flag strings between"""

    def rules_of(top: Path, repo: str, cache: item_cache.Cache, fresh: bool) -> model.Rules:
        from shipmill import config as reader  # the --home it reads with, without the watch (#3115)
        from shipmill.item_rules import Setup  # the triage rule's settings
        from shipmill.state import triage  # the triage read's adapter: its live reads and roles

        live_execute = execute or triage.capture

        # D-196, D-211: the rules' repo reads (tags, decided pull requests, direction history) and
        # the host's and the App's logins go through the cache's answers, served as they are, none
        # kept under --fresh (#2913)
        stored = item_cache.StoredReads(cache, dt.timedelta(0) if fresh else model.AS_IS)
        resolved = roles.resolve(roles.configured(top), lambda: stored.kept("host-login", login), maintainer)
        try:
            table = triage.roles_table((str(r.name), [str(f) for f in r.fillers]) for r in resolved)
        except ValueError as error:
            raise ReleaseError(f"the triage rules' roles: {error}") from error
        bot = _item_login_of(signer, api, home)(top, repo, cache, fresh)
        retry = dt.timedelta(hours=24)
        land: str | None = None
        home_repo: str | None = None
        parked = 0
        policy = top / CONFIG_PATH
        if policy.is_file():
            text = policy.read_text(encoding="utf-8")
            home_repo = reader.triage_home(text, policy, repo)
            if "agents" in read_config(config_path(top)):
                agents = AgentsConfig.load(top)
                parked = agents.parked_days
                retry = dt.timedelta(hours=agents.retry_hours)
                # D-211: the hold read is live under --fresh, else the kept listing's hold issues
                kept = None if fresh else items_show.held_of(cache.listing(repo, model.AS_IS))
                held = _held(live_execute, repo) if kept is None else bool(kept)
                land = reader.held_land(reader.config(text, policy).land, held)
        setup = Setup(bot_login=bot, home=home_repo, roles=table, parked_days=parked)
        return triage.rules_of(
            setup, top, retry, run=stored.run, execute=stored.execute, land=land, direction=lambda: direction(top)
        )

    return rules_of


@dataclass(frozen=True, slots=True)
class _GoalRead:
    """What `items show G-n` reads past the item cache's rows: the direction (S-161-28), and the
    release tags and the App's goal reviews through `run`, a GraphQL runner the CLI serves from
    the cache's answers (section 4)"""

    direction: model.DirectionReads
    run: Callable[[str, dict[str, str | int]], dict[str, Any]] | None = None


def _goal_reads(top: Path) -> _GoalRead:
    return _GoalRead(item_cache.GitHubDirection(_item_graphql(top)))


def _goal_horizons(
    cache: item_cache.Cache,
    fresh: bool,
    run: Callable[[str, dict[str, str | int]], dict[str, Any]] | None,
    bot: str | None,
) -> tuple[items_show.Tagged, items_show.Reviewed]:
    """S-161 section 8: whether a release horizon is tagged, and whether the App's goal review
    names a goal and horizon, through product intake's own queries (`intake.release_tagged`,
    `intake.reviewed`), their answers served from the cache as they are (D-211), none under
    --fresh"""
    from shipmill.state import intake

    stored = item_cache.StoredReads(cache, dt.timedelta(0) if fresh else model.AS_IS, run=run)

    def tagged(repo: str, release: str) -> bool:
        return release in intake.release_tagged(repo, [release], stored.run)

    def reviewed(repo: str, goal: str, horizon: str) -> bool:
        return (goal, horizon) in intake.reviewed(repo, bot, stored.run)

    return tagged, reviewed


def _rules_login(rules: model.Rules) -> str | None:
    """The --bot-login the triage rules were set with (D-62: its App alone writes shipmill's own
    text); None for rules of another kind"""
    from shipmill.item_rules import TriageRules

    return rules.setup.bot_login if isinstance(rules, TriageRules) else None


def _held(execute: Callable[[list[str]], subprocess.CompletedProcess[str]], repo: str) -> bool:
    """Whether a shipmill-hold issue is open in repo (D-15), which lowers the land level a pull
    request's waiting row reads, as the gate's walk reads it; read live (spec 161 section 3)"""
    cmd = ["gh", "issue", "list", "-R", repo, "--label", HOLD_LABEL, "--state", "open", "--json", "number"]
    proc = execute(cmd)
    if proc.returncode != 0:
        raise ReleaseError(f"the hold read of {repo} failed: {' '.join(proc.stderr.split())}")
    found = json.loads(proc.stdout)
    if not isinstance(found, list):
        raise ReleaseError(f"the hold read of {repo} gave no list: {proc.stdout[:80]!r}")
    return bool(found)


def _verdict_inputs(
    top: Path,
    cache: item_cache.Cache,
    rules: model.Rules,
    own: bool,
    graphql: item_list.GraphQL,
    source: Callable[[], bool] = item_cache.source_checkout,
) -> items_show.VerdictInputs:
    """Spec 159, section 5: what items show builds a pull request's key from beyond its facts, as
    `pr_gate.py` builds its own: the cache as the store (none from a source checkout, S-159-3),
    the base head (the list read's for the default branch, else one read through graphql), the
    policy commit it reads its files at (origin/HEAD, else the base branch at origin; none for
    another repo than the checkout's), this shipmill's rules, the bot login its rules read with as
    its arguments, and the [land.window] at a policy commit"""
    from shipmill import land_window, plugin_pin
    from shipmill.config import Refused as PinRefused  # the plugin pin's refusal, not operations.Refused
    from shipmill.config import loads

    def base(pull: model.ItemRef, branch: str) -> model.BaseHead | None:
        """None when GitHub has no such branch; a read that failed refuses, naming the branch and
        why, never read as no verdict (#3076 F-5)"""
        listed = cache.listed_head(pull.repo)
        if listed is not None and listed.branch == branch:
            return listed
        try:
            return item_list.branch_head(pull.repo, branch, graphql)
        except ReleaseError as exc:
            raise ReleaseError(f"the head of {pull.repo}'s {branch} can't be read: {exc}") from exc

    def git_out(*words: str) -> str | None:
        proc = subprocess.run(["git", "-C", str(top), *words], capture_output=True, text=True, check=False)
        return proc.stdout.strip() if proc.returncode == 0 and proc.stdout.strip() else None

    def policy(branch: str) -> str | None:
        if not own:
            return None
        ref = git_out("symbolic-ref", "--short", "refs/remotes/origin/HEAD") or f"origin/{branch}"
        return git_out("rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}")

    def window(commit: str) -> land_window.LandWindow | None:
        text = git_out("show", f"{commit}:{CONFIG_PATH}")
        where = f"{CONFIG_PATH} at {commit[:7]}"
        return None if text is None else land_window.read(Table(loads(text, where), where))

    try:
        version = importlib.metadata.version("shipmill")
        named: tuple[str, ...] | None = (f"shipmill {version}", " ".join(plugin_pin.shipmill_cli(None)))
    except importlib.metadata.PackageNotFoundError, PinRefused, OSError, ValueError:
        named = None
    bot = getattr(getattr(rules, "setup", None), "bot_login", None)
    words = ("--bot-login", bot) if isinstance(bot, str) else ()
    store = None if named is None or source() else cache
    return items_show.VerdictInputs(store, base, policy, named or ("unnamed",), words, window)


def _start_of(rules: model.Rules) -> items_show.StartOf:
    """Spec 161 section 1: the start record of an open issue by the rules items show derives
    with (`item_rules.TriageRules.start`); rules of another kind give none, so no issue is a candidate"""
    from shipmill.item_rules import TriageRules

    if isinstance(rules, TriageRules):
        return rules.start
    return lambda facts, known, now: None


def _start_limits(top: Path) -> items_show.Limits:
    """Spec 161 section 1: the checkout's [agents] wip and questions, which the start predicate's
    wip and questions clauses read; none without a config or an [agents] section"""
    from shipmill import config as config_mod

    if not (top / config_mod.CONFIG_PATH).is_file() or "agents" not in config_mod.read(config_mod.config_path(top)):
        return items_show.Limits()
    agents = AgentsConfig.load(top)
    return items_show.Limits(agents.wip, agents.questions)


def _items_show(
    root: Path,
    args: argparse.Namespace,
    reads: _ItemReads,
    rules_of: _ItemRules,
    clock: Callable[[], dt.datetime],
    goal_reads: _GoalReads = _goal_reads,
    graphql_of: Callable[[Path], item_list.GraphQL] = _item_graphql,
    login_of: _ItemLogin | None = None,
    permission_of: Callable[[str], author_rules.Permission] = forge_permission.RepoPermission,
) -> int:
    """Spec 158, sections 5 and 6: `items show N` from the item cache in the checkout's state
    folder, for the checkout's repo or -R's; exit 1 when N can't be read or the cache can't open
    at all (section 8), 0 with a link unread. S-161-28, S-161-30: `items show G-n` answers a goal
    of the direction, exit 2 for an id that is no goal of kind goal. D-211: it answers from the
    cache as it is, reading only what the cache doesn't have; D-217: --fresh is a debugging read
    that reads the repo's list, the item, its drill, the open set and the holds from GitHub"""
    top = _checkout_top(root, "items show")
    origin = _origin_repo(top)
    repo = args.item_repo or origin
    if repo is None:
        raise ReleaseError(f"{top}'s origin isn't a GitHub repo; name the item's repo with -R owner/name")
    goal = isinstance(args.number, str)
    ref = model.ItemRef(repo, goal=args.number) if goal else model.ItemRef(repo, args.number)
    folder = item_cache.state_folder(top)
    if folder is None:  # section 8: no cache to open
        print(f"shipmill: items show: cache: read-only: {top} has no git common dir to keep it in", file=sys.stderr)
        return 1
    # D-211: as it is by default; D-217, S-161-40: --fresh is a debugging read that reads
    # everything live, N, its drill and the open set at max_age 0 and every repo they reach listed
    max_age = dt.timedelta(0) if args.fresh else model.AS_IS
    later = max_age
    open_age = max_age
    rules: model.Rules | None = None

    def bot_login() -> str | None:
        """The --bot-login of the rules items show derives with (D-62): an item's read waits on them;
        #3172: while they are being set (the rules' hold read lists the repo), the login they are
        set with, from login_of"""
        if rules is not None:
            return _rules_login(rules)
        if login_of is None:
            raise ReleaseError("items show read an item before its rules were set")
        return login_of(top, repo, cache, args.fresh)

    cache = item_cache.Cache(folder, reads(top, bot_login), clock, login=bot_login)  # S-158-31: as its reads extract
    # D-223: the trust this answer reads asks the repo's permission read of an author whose
    # association reads as an outsider to this token, once each, so a person's token and the
    # gate's read the item alike; nothing of it goes into the cache (D-210)
    trust = contextlib.ExitStack()
    trust.enter_context(author_rules.permissions(permission_of(repo)))
    try:
        if cache.mode is item_cache.Mode.NONE:  # section 8: nothing to read from or write to
            print(f"shipmill: items show: cache: read-only: {cache.why}", file=sys.stderr)
            return 1
        rules = rules_of(top, repo, cache, args.fresh)
        # S-161-40: under --fresh every repo the reads reach is list-read once, N's first
        fresh = items_show.ListedOnce(cache, lambda r: cache.listing(r, max_age)) if args.fresh else None
        source: items_show.ItemStore = cache if fresh is None else fresh
        listed: items_show.Listed = (lambda r: cache.listing(r, max_age)) if fresh is None else fresh.listing
        own = origin is not None and origin.casefold() == repo.casefold()
        gate_state = items_show.gate_record(folder, repo, own)
        verdicts = _verdict_inputs(top, cache, rules, own, graphql_of(top))
        if cache.mode is item_cache.Mode.READ_ONLY:  # D-216: said on stderr, as the answer names no cache
            print(f"shipmill: items show: cache: read-only: {cache.why or 'it opened read-only'}", file=sys.stderr)
        # spec 162: the item graph alone, printed by present by its view, GRAPH (D-201, D-220)
        how = present.chosen(as_json=args.json, as_text=args.text, tty=sys.stdout.isatty())
        if goal:
            read = goal_reads(top)
            tagged, reviewed = _goal_horizons(cache, args.fresh, read.run, _rules_login(rules))
            try:
                goal_found = items_show.goal_graph(
                    source,
                    cache,
                    read.direction,
                    ref,
                    gate_state,
                    rules,
                    clock(),
                    max_age,
                    listed=listed,
                    later=later,
                    open_age=open_age,
                    tagged=tagged,
                    reviewed=reviewed,
                    start_of=_start_of(rules),
                    limits=_start_limits(top),
                    bot_login=_rules_login(rules),
                )
            except items_show.NoGoal as exc:
                print(f"shipmill: items show: {exc}", file=sys.stderr)
                return 2
            except ReleaseError as exc:
                print(f"shipmill: items show: {exc}", file=sys.stderr)
                return 1
            sys.stdout.write(present.render(GRAPH_VIEWS[args.view](goal_found), how, GRAPH_ASKED.get(args.view, ())))
            return 0
        try:
            found = items_show.answer(
                source,
                ref,
                gate_state,
                rules,
                clock(),
                max_age,
                start_of=_start_of(rules),
                listed=listed,
                later=later,
                open_age=open_age,
                limits=_start_limits(top),
                bot_login=_rules_login(rules),
                verdicts=verdicts,
            )
        except ReleaseError as exc:
            print(f"shipmill: items show: {exc}", file=sys.stderr)
            return 1
        sys.stdout.write(present.render(GRAPH_VIEWS[args.view](found), how, GRAPH_ASKED.get(args.view, ())))
        return 0
    finally:
        cache.close()
        trust.close()


def _login_or_none(root: Path) -> str | None:
    """The host's gh login, None when gh can't tell it (D-223's doctor row then checks nothing)"""
    try:
        return host_login(root)
    except ReleaseError:
        return None


def _no_permission(repo: str) -> author_rules.Permission:
    """No permission read for repo: an association alone decides, as before D-223"""
    return author_rules.unread


@dataclass(frozen=True, slots=True)
class _ItemReading:
    """What `items show`'s answer is read through, which `claim N --build` and `progress N
    --holds` read an item's graph live through too (spec 161 section 10)"""

    reads: _ItemReads
    rules_of: _ItemRules
    clock: Callable[[], dt.datetime]
    graphql_of: Callable[[Path], item_list.GraphQL] = _item_graphql
    login_of: _ItemLogin | None = None
    start_of: Callable[[model.Rules], items_show.StartOf] = _start_of
    # D-223: the repo's permission read the answer's trust asks; none (an association alone) unless
    # given, as main gives the real one where it reads GitHub itself
    permission_of: Callable[[str], author_rules.Permission] = _no_permission


def _cache_days(top: Path) -> int:
    """S-158-19: the checkout's [agents] cache_days, 7 without a config or an [agents] section; the
    open set's bound in D-211's read, which `_live_graph` reads by (spec 161 section 10)"""
    from shipmill import config as config_mod

    if not (top / config_mod.CONFIG_PATH).is_file() or "agents" not in config_mod.read(config_mod.config_path(top)):
        return CACHE_DAYS
    return AgentsConfig.load(top).cache_days


def _live_graph(reading: _ItemReading, top: Path, ref: model.ItemRef, claim: Claim | None) -> model.ItemGraph:
    """Spec 161 section 10 (D-217): ref's graph read live at a write, as `items show --fresh`
    read it under D-211 (not S-161-40's debugging read, which reads the open set at max_age 0 and
    lists every repo the drill reaches): ref's repo's list read, ref and its drill with `max_age` 0, the open set
    within `cache_days` and the hold live, through the checkout's item cache, so the rows and the
    listing it read are written to it. claim: another holder's live claim on ref, which holds its
    start by the claim clause. A cache that can't open at all is a ReleaseError"""
    folder = item_cache.state_folder(top)
    if folder is None:
        raise ReleaseError(f"{top} has no git common dir to keep the item cache in, so {ref} can't be read live")
    rules: model.Rules | None = None

    def bot_login() -> str | None:
        """The rules' --bot-login (D-62), or while they are being set, the login they are set with
        (#3172), as `items show` reads it"""
        if rules is not None:
            return _rules_login(rules)
        if reading.login_of is None:
            raise ReleaseError(f"{ref} was read before its rules were set")
        return reading.login_of(top, ref.repo, cache, True)

    cache = item_cache.Cache(folder, reading.reads(top, bot_login), reading.clock, login=bot_login)
    try:
        if cache.mode is item_cache.Mode.NONE:
            raise ReleaseError(f"{ref} can't be read live: the item cache can't open: {cache.why}")
        if cache.mode is item_cache.Mode.READ_ONLY:
            print(f"shipmill: cache: read-only: {cache.why or 'it opened read-only'}", file=sys.stderr)
        rules = reading.rules_of(top, ref.repo, cache, True)
        origin = _origin_repo(top)
        own = origin is not None and origin.casefold() == ref.repo.casefold()
        bot = _rules_login(rules)
        return items_show.answer(
            cache,
            ref,
            items_show.gate_record(folder, ref.repo, own),
            rules,
            reading.clock(),
            dt.timedelta(0),
            start_of=reading.start_of(rules),
            listed=lambda repo: cache.listing(repo, dt.timedelta(0)),
            later=item_cache.ANSWER_AGE,
            open_age=dt.timedelta(days=_cache_days(top)),
            limits=_start_limits(top),
            bot_login=bot,
            verdicts=_verdict_inputs(top, cache, rules, own, reading.graphql_of(top)),
            claim=claim,
        )
    finally:
        cache.close()


def _progress_request(args: argparse.Namespace) -> progress_mod.ProgressRequest:
    """S-147-2: the text from --text or --body-file, one of them; BAD_ARGUMENTS for none, both,
    an empty text, or --product"""
    if args.product:
        raise operations.refuse(
            operations.Code.BAD_ARGUMENTS,
            "shipmill progress is refused with --product: a status comment is written on the session's own repo's "
            "items (spec 090)",
            rule="S-147-2",
        )
    if (args.text is None) == (args.body_file is None):
        given = "both --text and --body-file" if args.text is not None else "neither --text nor --body-file"
        raise operations.refuse(
            operations.Code.BAD_ARGUMENTS,
            f"shipmill progress takes its text from --text or --body-file, one of them; got {given}",
            rule="S-147-2",
        )
    if args.text is not None:
        text = args.text
    else:
        try:
            text = Path(args.body_file).read_text(encoding="utf-8")
        except OSError as exc:
            raise operations.refuse(
                operations.Code.BAD_ARGUMENTS, f"--body-file {args.body_file} can't be read: {exc.strerror}"
            ) from None
    if not text.strip():
        raise operations.refuse(
            operations.Code.BAD_ARGUMENTS, "shipmill progress's text is empty; give the progress to write"
        )
    return progress_mod.ProgressRequest(args.number, text, args.dry_run)


def _post_comment(
    top: Path,
    path: _GhPath,
    repo: str,
    number: int,
    body: str,
    *,
    lead: Sequence[str] = (),
    composed_relay: bool = False,
    composed_wait: bool = False,
    composed_record: bool = False,
    composed_pairs: ComposedPairs = NO_PAIRS,
) -> model.Commented:
    """Spec 158 section 11: post body on repo#number through `shipmill gh api`'s create, which
    `shipmill gh` vets as it vets `issue comment` (it marks the body, then runs its holds), and the
    comment as GitHub's JSON answer gives it, with no second request"""
    written = _comment_file(top, body)
    route = f"repos/{repo}/issues/{number}/comments"
    argv = [*lead, "api", route, "-F", f"body=@{written}"]
    try:
        code, out = _through_gh(
            top,
            path,
            argv,
            composed_relay=composed_relay,
            composed_wait=composed_wait,
            composed_record=composed_record,
            composed_pairs=composed_pairs,
        )
    finally:
        written.unlink()
    if code != 0:
        raise ReleaseError(f"gh api {route} exited {code}: {out.strip()[:200]}")
    what = f"gh api {route}"
    ref = model.ItemRef(repo, number)
    return _answered(ref, out, what, lambda found: commented(ref, body, found, what))


def _answered[C: model.Change](ref: model.ItemRef, out: str, what: str, change: Callable[[Mapping[str, Any]], C]) -> C:
    """Spec 158 section 11: the change a write that went through (exit 0) names, from GitHub's
    JSON answer; one that can't be read raises `operations.Written` naming the item, so the
    adapter's settle drops its row as it drops a row no change names (review F-1)"""
    try:
        return change(write_answer(out, what))
    except ReleaseError as error:
        if isinstance(error, operations.Written):
            raise
        url = f"https://github.com/{ref.repo}/issues/{ref.number}"
        raise operations.Written(f"{what} wrote, but {error}", url, touched=(ref,)) from error


def _labelled(repo: str, number: int, add: str | None, remove: str | None) -> model.Labelled:
    """Spec 158 section 11: a label edit through `gh issue|pr edit`, which prints no labels, as its
    arguments name it; the row's labels then move by it (shipmill gh's needs-decision hold reads
    that form alone, #1312)"""
    return model.Labelled(
        model.ItemRef(repo, number),
        () if add is None else (model.LabelName(add),),
        () if remove is None else (model.LabelName(remove),),
    )


def _comment_file(top: Path, body: str) -> Path:
    """body in a new file under the checkout's tmp/, for gh's --body-file"""
    folder = top / "tmp"
    folder.mkdir(exist_ok=True)
    with tempfile.NamedTemporaryFile("w", suffix=".md", dir=folder, delete=False, encoding="utf-8") as file:
        file.write(body)
    return Path(file.name)


def _comment_url(out: str, what: str) -> str:
    """The URL a comment write printed: gh's last line, or gh api's `html_url`"""
    lines = [line.strip() for line in out.splitlines() if line.strip()]
    if not lines:
        raise ReleaseError(f"{what} printed no comment URL")
    try:
        found = json.loads("".join(lines))
    except json.JSONDecodeError:
        return lines[-1]
    url = found.get("html_url") if isinstance(found, dict) else None
    if not isinstance(url, str) or not url:
        raise ReleaseError(f"{what} answered no comment URL")
    return url


class _ProgressHub:
    """progress's GitHub calls, each one `shipmill gh`'s (`_gh`); settles: its status write's route
    settles the row itself, for a caller that runs no `_settled` after it (a gate tick's limit report)"""

    def __init__(self, top: Path, repo: str, path: _GhPath, settles: bool = False) -> None:
        self._top = top
        self._repo = repo
        self._path = path
        self._settles = settles

    @property
    def repo(self) -> str:
        return self._repo

    def write(self, number: int, text: str) -> model.Commented | model.CommentEdited:
        written = _comment_file(self._top, text)
        argv = ["issue", "comment", str(number), "-R", self._repo, "--status", "--body-file", str(written)]
        ran: list[list[str]] = []
        try:
            code, out = _through_gh(self._top, self._path, argv, ran=ran, settles=self._settles)
        finally:
            written.unlink()
        if code != 0 or not ran:
            raise ReleaseError(f"gh issue comment {number} --status exited {code}")
        # spec 090's route runs `gh api`'s create or PATCH, whose JSON answer names the write (spec 158 section 11)
        what = f"gh issue comment {number} --status"
        ref = model.ItemRef(self._repo, number)
        edit = "PATCH" in ran[-1]

        def change(found: Mapping[str, Any]) -> model.Commented | model.CommentEdited:
            return comment_edited(ref, text, found, what) if edit else commented(ref, text, found, what)

        return _answered(ref, out, what, change)

    def viewer(self) -> str:
        return _AnswerHub(self._top, self._repo, self._path).viewer()

    def vet(self, number: int, body: str) -> list[operations.Refusal]:
        argv = ["issue", "comment", str(number), "-R", self._repo, "--body", body]
        return _vetted(self._top, self._path, argv, self._repo, f"shipmill progress {number}")

    def comments(self, number: int) -> list[tuple[int, str, str]]:
        path = f"repos/{self._repo}/issues/{number}/comments"
        jq = '.[] | [.id, (.user.login // "ghost"), (.body // "")] | @json'
        code, out = _through_gh(self._top, self._path, ["api", "--paginate", path, "--jq", jq])
        if code != 0:
            raise ReleaseError(f"{self._repo}#{number}'s comments can't be read (gh api {path} exited {code})")
        found: list[tuple[int, str, str]] = []
        for line in out.splitlines():
            if not line.strip():
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                raise ReleaseError(f"{self._repo}#{number}'s comments aren't JSON") from None
            if not (isinstance(row, list) and len(row) == 3 and isinstance(row[0], int)):
                raise ReleaseError(f"gh printed {line[:80]!r}, not a comment of {self._repo}#{number}")
            found.append((row[0], str(row[1]), str(row[2])))
        return found


def _bot_login(environ: Mapping[str, str], home: Path, signer: Signer, api: Api) -> link.BotLogin:
    """#3110: the App bot login chains.py's link takes as --bot-login, read with the command's own
    environment, home, openssl and REST API (D-208), as its `shipmill gh` reads the key"""
    return lambda root: link.app_bot_login(root, environ, home, app_login(signer, api))


class _WaitHub:
    """wait's GitHub calls, each one `shipmill gh`'s (`_gh`), and its link chains.py's"""

    def __init__(self, top: Path, repo: str, path: _GhPath, chains: link.ChainsRunner) -> None:
        self._top = top
        self._repo = repo
        self._path = path
        self._chains = chains

    @property
    def repo(self) -> str:
        return self._repo

    def home(self) -> str | None:
        product = ProductConfig.load(self._top)
        return None if product is None else product.home

    def _read(self, gh_args: list[str], what: str) -> str:
        code, out = _through_gh(self._top, self._path, gh_args)
        if code != 0:
            raise ReleaseError(f"{what} can't be read (gh exited {code})")
        return out

    def facts(self, repo: str, number: int) -> wait_mod.Facts:
        what = f"{repo}#{number}"
        try:
            data = json.loads(self._read(["api", f"repos/{repo}/issues/{number}"], what))
            spelled = json.loads(self._read(["api", f"repos/{repo}"], f"{repo}")).get("full_name")
        except json.JSONDecodeError:
            raise ReleaseError(f"gh api answered no JSON for {what}") from None
        if not isinstance(data, dict) or data.get("state") not in ("open", "closed") or not isinstance(spelled, str):
            raise ReleaseError(f"gh api answered no state and repo for {what}")
        kind = model.Kind.PULL if "pull_request" in data else model.Kind.ISSUE
        return wait_mod.Facts(spelled, number, data["state"] == "open", kind)

    def vet(self, subject: wait_mod.Facts, body: str) -> list[operations.Refusal]:
        argv = [
            "pr" if subject.kind is model.Kind.PULL else "issue",
            "comment",
            str(subject.number),
            "-R",
            self._repo,
            "--body",
            body,
        ]
        return _vetted(self._top, self._path, argv, self._repo, f"shipmill wait {subject.number}")

    def link(self, subject: str, on: str) -> str:
        # S-160-23: wait posts the waits-on comment itself, so chains.py link posts none (--by-wait)
        request = link.LinkRequest(False, link.parse(subject, None), link.parse(on, None), False, by_wait=True)
        path = self._path
        bot = _bot_login(path.environ, path.home, path.reach.signer, path.reach.api)  # #3110, D-208
        state, _ = link.run_json(request, self._top, self._chains, bot)
        return state

    def comment(self, subject: wait_mod.Facts, body: str) -> model.Commented:
        return _post_comment(
            self._top, self._path, self._repo, subject.number, body, composed_wait=True, composed_pairs=WAIT_PAIRS
        )


# What `claim` reads and writes the claim refs through, given the checkout, its repo, and whether
# the call writes (spec 102)
type _ClaimsOf = Callable[[Path, str, bool], ClaimsHub]
# Spec 161 section 10: the checkout, the item, and another holder's live claim on it -> the item's
# graph read live, as `claim N --build` and `progress N --holds` read it (`_live_graph`)
type _LiveGraph = Callable[[Path, model.ItemRef, Claim | None], model.ItemGraph]


def _claim(
    root: Path,
    args: argparse.Namespace,
    environ: Mapping[str, str],
    now: dt.datetime,
    hub_of: _ClaimsOf,
    live: _LiveGraph | None = None,
) -> int:
    """Spec 102: `claim <N>` takes, takes over, or renews #N's claim, `--release` releases it,
    and `--list` prints the live and unreadable claims; exit 1 when another holder's live claim
    stops it. Every flag, the number, and the holder are checked before any read or write
    (S-102-14). Spec 161 section 10 (D-217): `--build` reads N's start live (live) before the
    claim and takes it only when the take is yes with the action build, else exits 1 printing
    the take; without it, no start is read"""
    number: ClaimNumber | None = args.number
    if args.list:
        given = [
            flag
            for flag, set_ in (
                ("a number", number is not None),
                ("--holder", args.holder is not None),
                ("--minutes", args.minutes is not None),
                ("--release", args.release),
                ("--build", args.build),
            )
            if set_
        ]
        if given:
            raise ReleaseError(f"claim --list takes no {', '.join(given)}: it lists every claim and writes none")
    elif number is None:
        raise ReleaseError("claim needs the issue or pull request number, or --list")
    elif args.release and args.build:
        raise ReleaseError("claim --release takes no --build: a release reads no start; nothing was read or written")
    elif args.json and not args.build:
        raise ReleaseError("claim takes --json with --list or --build alone")
    elif args.release and args.minutes is not None:
        raise ReleaseError("claim --release takes no --minutes: a release ends the claim now")
    named: str | None = args.holder if args.holder is not None else environ.get(HOLDER_ENV)
    if args.release and named is None:
        raise ReleaseError(
            f"claim --release needs the holder whose claim it releases: --holder <id>, or {HOLDER_ENV} in the "
            "environment; nothing was written"
        )
    holder = None if args.list else Holder(named if named is not None else str(uuid.uuid4()))
    top, repo = _claim_checkout(root)
    minutes: int = args.minutes if args.minutes is not None else gh_identity_of(top).claim_minutes
    hub = hub_of(top, repo, not args.list)
    if number is None or holder is None:  # --list
        found = claims_mod.listed(claims_mod.read_claims(hub), now)
        if args.json:
            print(json.dumps([claims_mod.list_record(r) for r in found], indent=2))
        else:
            for read in found:
                print(claims_mod.list_line(read))
        return 0
    if args.release:
        answer = claims_mod.release_claim(hub, number, holder, now)
        print(answer.line())
        return answer.code
    take: model.Take | None = None
    item = model.ItemRef(repo, number.value)
    if args.build:
        if live is None:
            raise ReleaseError("claim --build has no live read of the item's start")
        take = _build_take(top, item, holder, now, hub, live)
        if not (take.answer is model.Answer.YES and take.action is model.Action.BUILD):
            _print_take(item, take, None, args.json)
            return 1
    until = Until.at(now + dt.timedelta(minutes=minutes))
    answer = claims_mod.claim(hub, Claim(number, holder, until), now)
    if take is not None and args.json:
        _print_take(item, take, answer, True)
    else:
        print(answer.line())
    return answer.code


def _build_take(
    top: Path, item: model.ItemRef, holder: Holder, now: dt.datetime, hub: claims_mod.ClaimsHub, live: _LiveGraph
) -> model.Take:
    """Spec 161 section 10 (D-217): N's start take for `claim N --build`, read live: N's claim
    refs without holder's own claim (so a renewal is not held by itself), then N's graph from the
    live read, which writes the rows and the listing it read to the item cache. A pull request
    exits 2 after the read of N, writing no claim"""
    other = claims_mod.others(claims_mod.read_claims(hub), (holder,), now).get(item.number)
    found = live(top, item, other)
    node = found.nodes[found.root]
    if node.kind is not model.Kind.ISSUE:
        kind = "an unread item" if node.kind is None else f"a {node.kind.value}"
        raise ReleaseError(f"claim --build takes an issue, and {item} is {kind}; no claim was written")
    if node.take is None:
        raise ReleaseError(f"{item}'s graph gave its root no take; no claim was written")
    return node.take


def _print_take(item: model.ItemRef, take: model.Take, answer: claims_mod.Answer | None, as_json: bool) -> None:
    """S-161-37: the take `claim N --build` read, as `items show`'s text prints a take (each
    `because` with its clause, item, why, clears and who), or with --json one object: the item,
    the take, and the claim line when it took the claim (null when the take held it)"""
    if as_json:
        claimed = None if answer is None else answer.line()
        print(json.dumps({"item": str(item), "take": present.plain(take), "claim": claimed}, indent=2))
        return
    print(f"{item} is not claimed to build: its start's take is {take.answer.value}/{take.action.value}")
    sys.stdout.write(present.printed(graph_view.take_lines(take, item)))


def _claim_checkout(root: Path) -> tuple[Path, str]:
    """The checkout `claim` runs in and its origin's owner/name, whose claim refs it reads"""
    if not root.is_dir():
        raise ReleaseError(f"--repo {root} is not a folder")
    git = Git(root)
    if not git.ok("rev-parse", "--show-toplevel"):
        raise ReleaseError(f"claim runs in the repo's checkout, and git can't read {root}: `git -C {root} status`")
    top = Path(git.run("rev-parse", "--show-toplevel").strip())
    repo = _origin_repo(top)
    if repo is None:
        raise ReleaseError(f"{top}'s origin isn't a GitHub repo, so claim has no repo to read the claims of")
    return top, repo


def _claims_gh(top: Path, repo: str, writes: bool, *, environ: Mapping[str, str], home: Path, hub: _GhHub) -> GhCli:
    """D-14, D-54: gh on repo as `shipmill gh` writes: as the App where [agents] app_id is set,
    its key missing or its token not had exiting 2 before any call; without app_id a write only
    where [agents] identity = "host", as the host's login, and a read as the host's login"""
    identity = gh_identity_of(top)
    if identity.app_id is None:
        if writes and identity.identity is WriteAs.NONE:
            raise _owners_choice(repo)
        if writes and identity.identity is not WriteAs.HOST:
            raise _host_write_refused(top, top, repo, identity.config, None)
        return GhCli(top, env={**as_host(environ), "GH_REPO": repo})
    key = require_key(session_key(identity.app_id, environ, home))
    token = _gh_token(state_dir(Git(top)) / CACHE, repo, identity.app_id, key, hub)
    bucket = Bucket.app(identity.app_id, repo.partition("/")[0])  # S-155-3: named beside the App's token
    return GhCli(top, env={**as_app(environ, token, bucket.name), "GH_REPO": repo})


# What `decide classify --pr` reads in a checkout: the pull request, the production record, and
# the branch rules (spec 083); review record builds them only once its own checks pass
type _PullReads = Callable[[Path], tuple[Pulls, area_record.Reads, RulesReader | None]]


def _review_record(root: Path, args: argparse.Namespace, path: _GhPath, classify: _PullReads) -> int:
    """S-055-16: `review record`, in the checkout's own repo, its GitHub read and write through
    `shipmill gh`'s path, as the App only; prints what it recorded. S-083-11: the review holds
    `decide classify --pr N`'s landing level and evidence, by the levels at origin/HEAD and read
    as that command reads them, at the recorded head only"""
    if not root.is_dir():
        raise ReleaseError(f"--repo {root} is not a folder")
    git = Git(root)
    if not git.ok("rev-parse", "--show-toplevel"):
        raise ReleaseError(
            f"review record runs in the repo's checkout, and git can't read {root}: `git -C {root} status`"
        )
    top = Path(git.run("rev-parse", "--show-toplevel").strip())
    repo = _origin_repo(top)
    if repo is None:
        raise ReleaseError(f"{top}'s origin isn't a GitHub repo, so review record has no pull request to review")
    request = review_record.Request(
        args.number, args.head, review_record.Verdict(args.verdict), args.body_file, args.writer, args.findings
    )
    vet = _through_vet(top, path)

    def leaks(report: str) -> None:  # S-081-12: the report, as the review's body
        vet.check("shipmill review record", [Text("the body", report)], repo)

    def landing(head: review_record.Head) -> list[str]:  # S-083-11
        pulls, reads, rules = classify(top)
        _, change, _, landed = _classify_pull(top, DEFAULT_REF, args.number, pulls, reads, rules)
        if change.head != head.sha:
            raise ReleaseError(
                f"decide classify read #{args.number} at {change.head}, not the recorded head {head}: the pull "
                "request moved since the review, so review its current head and record that; nothing was written"
            )
        return landed.lines()

    hub = _ReviewHub(top, repo, path)
    print(review_record.record(request, hub, lambda: _review_writes(top, path), leaks, landing))
    return 0


def _review_writes(top: Path, path: _GhPath) -> None:
    """S-055-16: a review record is the App's, so without [agents] app_id, or without the App's key
    (SHIPMILL_APP_KEY, else the default path), it exits 2 before any GitHub call"""
    app_id = gh_identity_of(top).app_id
    if app_id is None:
        raise ReleaseError(
            f"review record posts as the App, and {CONFIG_PATH} sets no [agents] app_id: a review record is "
            "the App's (spec 055); nothing was written"
        )
    require_key(session_key(app_id, path.environ, path.home))


class _ReviewHub:
    """review record's GitHub calls, each one `shipmill gh`'s (`_gh`), as the App"""

    def __init__(self, top: Path, repo: str, path: _GhPath) -> None:
        self._top = top
        self._repo = repo
        self._path = path

    def head(self, number: int) -> str:
        route = f"repos/{self._repo}/pulls/{number}"
        code, out = _through_gh(self._top, self._path, ["api", route])
        if code != 0:
            raise ReleaseError(f"gh api {route} exited {code}, so #{number}'s head can't be read; nothing was written")
        try:
            data = json.loads(out)
        except json.JSONDecodeError:
            data = None
        head = data.get("head") if isinstance(data, dict) else None
        sha = head.get("sha") if isinstance(head, dict) else None
        if not isinstance(sha, str):
            raise ReleaseError(f"gh api {route} answered no pull request's head: {out.strip()[:200]!r}")
        return sha

    def commits(self, number: int) -> list[review_record.Commit]:
        """S-118-7: every page of the pull request's commits, each its SHA and message"""
        route = f"repos/{self._repo}/pulls/{number}/commits?per_page=100"
        jq = ".[] | {sha: .sha, message: .commit.message}"
        code, out = _through_gh(self._top, self._path, ["api", "--paginate", route, "--jq", jq])
        if code != 0:
            raise ReleaseError(
                f"gh api {route} exited {code}, so #{number}'s commits can't be read to show the writer pushed none "
                "of them; nothing was written"
            )
        found = []
        for line in out.splitlines():
            if not line.strip():
                continue
            try:
                item = json.loads(line)
            except json.JSONDecodeError:
                item = None
            sha = item.get("sha") if isinstance(item, dict) else None
            message = item.get("message") if isinstance(item, dict) else None
            if not isinstance(sha, str) or not isinstance(message, str):
                raise ReleaseError(f"gh api {route} answered no commit: {line.strip()[:200]!r}; nothing was written")
            found.append(review_record.Commit(sha, message))
        return found

    def post(self, number: int, head: review_record.Head, body: str) -> None:
        route = f"repos/{self._repo}/pulls/{number}/reviews"
        fields = ["-f", "event=COMMENT", "-f", f"commit_id={head}", "-f", f"body={body}"]
        code, _ = _through_gh(self._top, self._path, ["api", "-X", "POST", route, *fields], composed_pairs=REVIEW_PAIRS)
        if code != 0:
            raise ReleaseError(f"gh api -X POST {route} exited {code}, so no review was recorded")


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


def _status(
    root: Path,
    args: argparse.Namespace,
    run: StateRunner,
    api: Api,
    signer: Signer,
    login: LoginReader,
    home: Path | None = None,
    platform: str = sys.platform,
    now: dt.datetime | None = None,
    gate_maintainer: str = "",
    reads: Callable[[Path, str], StateRunner] | None = None,
    git_env: Mapping[str, str] | None = None,
) -> int:
    """Specs 008 and 009: the factory's picture for the checkout's repo, or with --rows or
    --json github-ship-watch's report passed through; exit 1 when a row needs action, 2 when
    the script failed rather than reported. Both reads pass the resolved roles as the gate's
    do (S-036-5), the maintainer, when the config lists nobody, the gate's SHIPMILL_MAINTAINER
    (gate_maintainer) when non-empty, else the host's login (login, #1314); a malformed
    [agents.roles], a malformed gate_maintainer, or an unreadable login needed for it exits 2
    before any read. reads, given the checkout and the repo, settles whose reads every form's
    are and replaces run (spec 112); the host's login is read apart, never with its token.
    git_env is the environment the checkout's git runs with over this process's, such as a
    test's GIT_CONFIG_* that keep the host's URL rewrite out (#833, D-208)"""
    git = _git(root, git_env)
    if not git.ok("rev-parse", "--show-toplevel"):  # S-008-9: first, before any other git call
        raise ReleaseError(f"{root} is not a git checkout; run status in a checkout of the repo, or pass --repo PATH")
    top = Path(git.run("rev-parse", "--show-toplevel").strip())
    slug: str | None = args.slug
    if slug is None:
        slug = _origin_repo(top, git_env)
        if slug is None:
            raise ReleaseError(f"{top}'s origin isn't a GitHub repo; name the repo, such as owner/name")
    else:
        check_checkout(_git(top, git_env), slug)
    picture = not (args.rows or args.json)
    resolved = roles.resolve(roles.configured(top), login, gate_maintainer)
    # S-040-10: the picture and --json show the levels; a malformed [autonomy] exits 2 first
    autonomy, environments = status.read_autonomy(top) if not args.rows else (AutonomyPolicy(), ())
    if reads is not None:  # S-112-17: after every check that exits before a read
        run = reads(top, slug)
    home = home if home is not None else Path.home()
    when = now if now is not None else dt.datetime.now(dt.UTC)

    def check(app_id: int, key: Path) -> Identity:
        bots = BotIds(state_dir(_git(top, git_env)) / BOT_IDS, write=False)  # #1034: status reads the gate's cache
        return app_check(slug, key, home, signer, api, bots=bots)(app_id)  # signed at the call (#694)

    def bot_login(app_id: int, key: Path) -> str | None:
        try:
            return app_login(signer, api)(app_id, key)
        except ReleaseError as exc:  # the picture shows the App check's own failure instead
            if not picture:
                print(
                    f"shipmill: the App's bot login is unknown, so its questions read unanswered: {exc}",
                    file=sys.stderr,
                )
            return None

    # the picture reads as the gate's App, whose needs-decision questions are its own (spec 005)
    gate = status.read_gate(slug, top, home, platform, run, check, os.getuid()) if picture else None
    if gate is not None:  # S-031-17: the gate's own CLI against the latest release
        try:
            gate = dataclasses.replace(gate, cli=_gate_cli(top, slug, home))
        except status.CHECK_FAILURES as exc:  # S-044-4: the shipmill check's error, not the report's end
            gate = dataclasses.replace(gate, cli_error=status.first_line(exc))
        try:  # S-045-11: the gate's last prune, counted on the factory line
            gate = dataclasses.replace(gate, prune=load_prune(state_dir(_git(top, git_env)) / PRUNE))
        except status.CHECK_FAILURES as exc:
            gate = dataclasses.replace(gate, prune_error=status.first_line(exc))
        gate = _with_tick(gate, _git(top, git_env))  # S-048-13: the gate check's record, as factory reads it
    bot = None if gate is None else gate.login
    if bot is None:  # #311: --rows, --json, or a failed check still count the App's questions
        bot = status.read_login(slug, top, home, platform, bot_login)
    read = StateRead(bot_login=bot, roles=resolved)
    # #745: the picture reads the host's sections on their own, as factory does, so a failing
    # claude or marketplace read is its check's error; --rows and --json keep the full run
    proc = run(watch_command(slug, top, read, json=not args.rows, host=gate is None))
    sys.stderr.write(proc.stderr)  # S-008-10: warnings on 0 and 1, the whole traceback on a failure
    if state_failed(proc):
        print(f"shipmill: watch_state.py failed (exit {proc.returncode})", file=sys.stderr)
        return 2
    if gate is None:
        sys.stdout.write(proc.stdout)
        if args.json:  # S-040-10: one more line, after watch_state.py's, its hold from their HOLD rows
            rows = status.parse_rows(proc.stdout)
            record = status.autonomy_record(slug, autonomy, environments, rows, cli_command())
            sys.stdout.write(json.dumps(record) + "\n")
        return proc.returncode
    rows = status.parse_rows(proc.stdout)  # spec 022's milestone rows among them (#475)
    code = proc.returncode
    failed: dict[str, str] = {}
    for section in ("sessions", "shipmill"):  # S-044-4: a section that fails to run is its check's error
        try:
            found = factory.read_section(slug, top, section, run, wide=False)  # the repo's shadowing row (#764)
        except status.CHECK_FAILURES as exc:
            failed[section] = status.first_line(exc)
            continue
        rows += found.rows
        code = max(code, found.code)  # spec 008: 1 when a row needs action, theirs as before
    gate = dataclasses.replace(gate, sessions_error=failed.get("sessions"), shipmill_error=failed.get("shipmill"))
    # S-012-7, S-012-8: read only when agents write as an App
    app_id = None if gate.agents is None else gate.agents.app_id
    people = None if app_id is None else agent_as_person.read(slug, run, when, app_id)
    git = _git(top, git_env)
    main = status.read_main(git, status.landing_branch(slug, top, run))
    facts = status.Facts(
        repo=slug,
        rows=rows,
        issues=status.read_issues(slug, run, bot, resolved),
        pulls=status.read_pulls(slug, run),
        main=main,
        version=status.describe(git, main.remote),
        gate=gate,
        cli=importlib.metadata.version("shipmill"),
        now=when,
        checkout=top,
        command=cli_command(),
        agent_as_person=people,
        upgrades=status.read_upgrades(slug, top, run),
        autonomy=autonomy,
        environments=environments,
        refused=refused.in_checkout(top),  # S-052-9
        maintainer=status.maintainer_of(resolved),
    )
    sys.stdout.write(status.report(facts).text(slug))
    return code  # S-009-14: spec 008's code, whatever the verdict


def _listed_labels(out: str) -> model.Labels:
    """The labels a `--jq '.[].name'` read printed, one name a line (spec 151)"""
    return model.Labels.of(line.strip() for line in out.splitlines() if line.strip())


def _gate_writes(path: _GhPath, app_key: Path | None) -> _GhPath:
    """`shipmill gh`'s path for a gate's own writes: the key `--app-key` names is the one it
    writes with, as a session of that gate does"""
    if app_key is None:
        return path
    return dataclasses.replace(path, environ={**path.environ, APP_KEY: str(app_key.expanduser())})


def _gate_claims(
    top: Path, repo: str, path: _GhPath, dry_run: bool, reads_env: Callable[[], Mapping[str, str] | None]
) -> Callable[[], ClaimsHub | None]:
    """Spec 102: what a gate tick reads and writes the claim refs through, made at the tick's
    first use from the config as its refresh left it, as `shipmill claim` writes them: as the App
    where [agents] app_id is set, else the host's login where [agents] identity = "host" (D-14,
    D-54). A repo with neither has no writer of claims, so the factory gives None and the tick
    reads and writes none, as before spec 102. The claims are read as the tick's reads go (spec
    093); a real tick's writer is made at its first claim write (#2201), so a tick that writes
    no claim, a dry run's included, mints no write token"""

    def made() -> ClaimsHub | None:
        identity = gh_identity_of(top)
        if identity.app_id is None and identity.identity is not WriteAs.HOST:
            return None
        reader = GhCli(top, env=reads_env())
        if dry_run:
            return reader
        return SplitHub(
            reader, lambda: _claims_gh(top, repo, True, environ=path.environ, home=path.home, hub=path.reach)
        )

    return made


def _gate_progress(top: Path, repo: str, path: _GhPath) -> Callable[[], progress_mod.ProgressHub | None]:
    """Spec 157 (S-157-6): what a gate tick writes a limit end's status comments through, spec
    147's `shipmill progress` path as `shipmill gh` writes it: as the App where [agents] app_id
    is set, else the host's login where [agents] identity = "host" (D-14, D-54). A repo with
    neither gives None, and the tick writes no comment. Made at the tick's first status write,
    from the config as its refresh left it"""

    def made() -> progress_mod.ProgressHub | None:
        identity = gh_identity_of(top)
        if identity.app_id is None and identity.identity is not WriteAs.HOST:
            return None
        return _ProgressHub(top, repo, path, settles=True)

    return made


def _history(
    root: Path,
    args: argparse.Namespace,
    home: Path,
    now: dt.datetime,
    job_loaded: Callable[[str], bool],
    environ: Mapping[str, str],
    pace: history_mod.Pace,
) -> int:
    """Spec 113: the gate's journal since --since, read from the checkout's state folder; with
    --fleet, every gate job's on this host, in plist order, each from its job's WorkingDirectory.
    It reads no GitHub and writes nothing. Spec 115: --chart FILE writes the same journals as an
    SVG instead, asking launchd with --fleet whether each job is loaded; every form reads the
    host's pause journal beside them, the pauses that hold the gate (S-115-10, S-115-11). Spec
    136: --until ends the window of the tick lines and of --waits, which prints each gate's waits
    and sessions at once instead. Spec 138: --follow then prints what the journals gain at pace,
    and every time printed is UTC, `today` and a date UTC midnight, but the chart's"""
    if args.follow:
        others = (("--chart", args.chart is not None), ("--waits", args.waits), ("--until", args.until is not None))
        for flag, on in others:
            if on:
                raise ReleaseError(f"--follow prints up to now as it goes and takes no {flag}: pass one of them")
        return _history_follow(root, args, home, now, environ, pace)
    if args.chart is not None:
        for flag, given in (("--until", args.until is not None), ("--waits", args.waits)):
            if given:
                raise ReleaseError(f"--chart draws up to now and takes no {flag}: pass --chart without it")
    since = history_mod.since_of(args.since, now, local=args.chart is not None)
    until = now if args.until is None else history_mod.since_of(args.until, now, "--until")
    if args.until is not None and until <= since:
        raise ReleaseError(f"--until {until.isoformat()} is not after --since {since.isoformat()}")
    if args.chart is not None and args.json:
        raise ReleaseError("--chart writes an SVG and --json prints JSON: pass one of them")
    window = {"since": since.isoformat(), "until": until.isoformat()}
    paused = history_mod.load_pauses(host_dir(environ, home) / history_mod.PAUSES)
    if not args.fleet:
        git = Git(root)
        if not git.ok("rev-parse", "--show-toplevel"):
            raise ReleaseError(f"{root} is not a git checkout; run history in the gate's checkout, or pass --repo PATH")
        if args.waits:
            report = _waits_report(state_dir(git), since, until)
            if args.json:
                print(json.dumps(window | report.record()))
            else:
                sys.stdout.write(report.text())
            return 0
        origin = _origin_repo(git.root) if git.ok("remote", "get-url", "origin") else None
        owner = None if origin is None else origin.partition("/")[0]  # None: only disk and host pauses hold it
        if args.chart is not None:
            state = state_dir(git)
            ticks = history_mod.load_ticks(state / history_mod.TICKS)
            ends = history_mod.load_sessions(state / history_mod.SESSIONS_JOURNAL)
            spans = _held_spans(paused, owner)
            gate = history_chart.Gate(git.root.name, ticks, ends, pauses=spans)
            return _chart(args.chart, [gate], since, now, fleet=False)
        entries = history_mod.read(state_dir(git), since, until)
        held = history_mod.held_pauses(paused, owner, since, until)
        if args.json:
            record = {"since": since.isoformat(), "ticks": [e.record() for e in entries]}
            print(json.dumps(record | {"pauses": [p.record() for p in held]}))
        else:
            sys.stdout.write(history_mod.text(entries, pauses=held))
        return 0
    repos: list[dict[str, object]] = []
    gates: list[history_chart.Gate] = []
    out = []
    for repo in gate_repos(home):
        job = read_job(repo, home)
        checkout = None if job is None else job.get("WorkingDirectory")
        if not isinstance(checkout, str):
            raise ReleaseError(f"the launchd job for {repo} has no WorkingDirectory")
        state = state_dir(Git(Path(checkout)))
        owner = repo.partition("/")[0]
        if args.waits:
            report = _waits_report(state, since, until)
            repos.append({"repo": repo} | report.record())
            out.append(report.text(repo))
            continue
        if args.chart is not None:
            ticks = history_mod.load_ticks(state / history_mod.TICKS)
            ends = history_mod.load_sessions(state / history_mod.SESSIONS_JOURNAL)
            spans = _held_spans(paused, owner)
            gates.append(history_chart.Gate(repo, ticks, ends, job_loaded(repo), spans))
            continue
        entries = history_mod.read(state, since, until)
        held = history_mod.held_pauses(paused, owner, since, until)
        repos.append({"repo": repo, "ticks": [e.record() for e in entries], "pauses": [p.record() for p in held]})
        out.append(history_mod.text(entries, repo, held))
    if args.chart is not None:
        if not gates:
            raise ReleaseError("--fleet found no gate job on this host to chart")
        return _chart(args.chart, gates, since, now, fleet=True)
    if args.json:
        print(json.dumps((window if args.waits else {"since": since.isoformat()}) | {"repos": repos}))
    else:
        sys.stdout.write("".join(out))
    return 0


def _history_follow(
    root: Path,
    args: argparse.Namespace,
    home: Path,
    now: dt.datetime,
    environ: Mapping[str, str],
    pace: history_mod.Pace,
) -> int:
    """S-138-7: the history since --since as `shipmill history` prints it (one object per line
    with --json), then each tick and session end the journals gain, each once, every gate job's
    with --fleet, each line starting with its repo; it reads no GitHub, writes nothing, and ends
    0 once SIGINT or SIGTERM asks pace's stop"""
    since = history_mod.since_of(args.since, now)
    paused = history_mod.load_pauses(host_dir(environ, home) / history_mod.PAUSES)
    gates: list[tuple[history_mod.Journals, str | None]] = []  # each with its owner, whose pauses hold it
    if not args.fleet:
        git = Git(root)
        if not git.ok("rev-parse", "--show-toplevel"):
            raise ReleaseError(f"{root} is not a git checkout; run history in the gate's checkout, or pass --repo PATH")
        origin = _origin_repo(git.root) if git.ok("remote", "get-url", "origin") else None
        gates.append((history_mod.Journals(state_dir(git)), None if origin is None else origin.partition("/")[0]))
    else:
        for repo in gate_repos(home):
            job = read_job(repo, home)
            checkout = None if job is None else job.get("WorkingDirectory")
            if not isinstance(checkout, str):
                raise ReleaseError(f"the launchd job for {repo} has no WorkingDirectory")
            gates.append((history_mod.Journals(state_dir(Git(Path(checkout))), repo), repo.partition("/")[0]))
        if not gates:  # else it would wait for SIGINT printing nothing, as no journal can gain a line
            raise ReleaseError("--fleet found no gate job on this host to follow")

    def write(text: str) -> None:
        sys.stdout.write(text)
        sys.stdout.flush()  # a reader on a pipe sees each line as it comes

    with history_mod.trapped(pace.stop):
        for journals, owner in gates:
            held = history_mod.held_pauses(paused, owner, since)
            write(history_mod.begun(journals.begin(since), held, journals.repo, args.json))
        return history_mod.follow([j for j, _ in gates], args.json, write, pace)


def _waits_report(state: Path, since: dt.datetime, until: dt.datetime) -> history_mod.WaitReport:
    """S-136-8, S-136-9: the waits and sessions at once of the gate whose state folder is state"""
    ticks = history_mod.load_ticks(state / history_mod.TICKS)
    ends = history_mod.load_sessions(state / history_mod.SESSIONS_JOURNAL)
    return history_mod.waits_report(ticks, ends, since, until)


def _held_spans(lines: Sequence[history_mod.PauseLine], owner: str | None) -> list[history_mod.PauseSpan]:
    """The journalled pauses that hold a gate whose repo's owner is owner (S-115-10)"""
    return history_mod.pause_spans([p for p in lines if p.holds(owner)])


def _chart(path: Path, gates: list[history_chart.Gate], since: dt.datetime, now: dt.datetime, fleet: bool) -> int:
    """S-115-1: the SVG of the gates over since to now, in the host's local zone at each instant,
    so a window across a change of the clock keeps each time's own offset, written to path"""
    if since >= now:
        raise ReleaseError(f"--since {since.isoformat()} is not before now; a chart needs a span")
    window = history_chart.Window(since, now, None)
    path.write_text(history_chart.svg(gates, window, fleet), encoding="utf-8")
    print(f"wrote {path}")
    return 0


def _with_tick(gate: status.Gate, git: Git) -> status.Gate:
    """Spec 048: the gate's last real tick, tick.json in its state directory, and spec 047:
    its last sweep's config-upgrade proposal, from sweep.json, for the gate check; one that
    can't be read is that check's error, never the report's end (D-55)"""
    try:
        gate = dataclasses.replace(gate, tick=load_tick(state_dir(git) / TICK))
    except status.CHECK_FAILURES as exc:
        gate = dataclasses.replace(gate, tick_error=status.first_line(exc))
    try:
        swept = Swept.load(state_dir(git) / SWEEP)
    except status.CHECK_FAILURES as exc:
        return dataclasses.replace(gate, sweep_error=status.first_line(exc))
    return dataclasses.replace(gate, upgrades=None if swept is None else swept.upgrades)


def _checkout(root: Path, slug: str | None, command: str) -> tuple[Path, str]:
    """The checkout's top level and its repo: origin's, or slug checked against it (S-008-9)"""
    git = Git(root)
    if not git.ok("rev-parse", "--show-toplevel"):
        where = "in a checkout of the repo, or pass --repo PATH"
        raise ReleaseError(f"{root} is not a git checkout; run {command} {where}")
    top = Path(git.run("rev-parse", "--show-toplevel").strip())
    if slug is None:
        slug = _origin_repo(top)
        if slug is None:
            raise ReleaseError(f"{top}'s origin isn't a GitHub repo; name the repo, such as owner/name")
    else:
        check_checkout(Git(top), slug)
    return top, slug


def _factory(
    root: Path,
    args: argparse.Namespace,
    run: StateRunner,
    api: Api,
    signer: Signer,
    github: GitHub | None,
    sessions: Sessions | None,
    home: Path,
    platform: str = sys.platform,
    now: dt.datetime | None = None,
) -> int:
    """Spec 044: this host's machinery for the checkout's repo, each check read on its own;
    exit 0 when every check passes, 1 when one finds a problem or fails to run. --only runs one
    check, and the App check, which asks GitHub, only for the github app check (#2592)"""
    top, slug = _checkout(root, args.slug, "factory")
    when = now if now is not None else dt.datetime.now(dt.UTC)
    git = Git(top)
    only = None if args.only is None else factory.CheckName(args.only)

    def check(app_id: int, key: Path) -> Identity:
        bots = BotIds(state_dir(git) / BOT_IDS, write=False)  # #1034: factory reads the gate's cache
        return app_check(slug, key, home, signer, api, bots=bots)(app_id)

    def main_branch() -> status.Main:
        branch = status.landing_branch(slug, top, run)
        git.run("fetch", "-q", "origin", f"+refs/heads/{branch}:refs/remotes/origin/{branch}")
        return status.read_main(git, branch)

    def worktrees() -> factory.Worktrees:
        judged = judge(git, github or GhCli(top), sessions or ClaudeSessions(top), when)
        return factory.Worktrees(judged, judged[0].worktree.path.resolve(), git.landing_branch())

    app = check if only is None or only.reads_app else None
    host = factory.Host(
        gate=lambda: _with_tick(status.read_gate(slug, top, home, platform, run, app, os.getuid()), git),
        gate_cli=lambda: _gate_cli(top, slug, home),
        rows=lambda section: factory.read_rows(slug, top, section, run, wide=True),  # the host's (#764)
        main=main_branch,
        worktrees=worktrees,
        prune=lambda: load_prune(state_dir(git) / PRUNE),
    )
    found = factory.checks(slug, host, importlib.metadata.version("shipmill"), top, when, cli_command(), only)
    sys.stdout.write(factory.as_json(found, _refused_or_none(top)) if args.json else factory.text(found))
    return factory.exit_code(found)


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


def _usage(root: Path, as_json: bool, environ: Mapping[str, str], run: EnvAuthRunner) -> int:
    """Spec 157: `claude -p "/usage"` in this process's env, the one a session's tools get, read
    by the gate's own parser (spec 089), against [agents] fanout_usage, read before the probe so a
    refused value stops it. Exit 2 only when claude isn't on PATH; a probe that fails or names no
    window, as with an API key, reads as no window and exits 0 (S-157-9)"""
    threshold = gh_identity_of(root).fanout_usage
    program = shutil.which("claude", path=environ.get("PATH", ""))
    if program is None:
        print(
            "shipmill: usage runs `claude -p /usage`, and claude isn't on PATH; fix: put claude on PATH",
            file=sys.stderr,
        )
        return 2
    text = usage_text(environ, program, None, run)
    found = Fanout(usage_windows(text or ""), threshold)
    print(json.dumps(found.record()) if as_json else "\n".join(found.lines()))
    return 0


def _states(args: argparse.Namespace, home: Path, now: dt.datetime) -> int:
    """Spec 129: how often each triage state was handed and read over --since, ending now. The
    repos are --repo's and --fleet's, with this host's gate jobs' under --host, else the gate
    jobs' alone, as `deprecations` reaches them; each is read from its gate's state directory on
    this host. Each --add file's hosts are summed in (S-129-10), and --json prints each host's
    counts apart (S-129-9). It reads no GitHub and writes nothing; a window out of range, a
    malformed journal line, an --add file that isn't --json output, or no repo to read raises
    (exit 2) before any table prints"""
    window = state_counts.Window.parse(args.since)
    added = [(path, state_counts.load(path)) for path in args.added]
    named = [RepoName(r) for r in args.repos]
    if args.fleet is not None:
        named += deprecations_report.fleet_repos(args.fleet)
    if args.host or not named:
        named += [RepoName(r) for r in gate_repos(home)]
    repos = deprecations_report.unique(named)
    if not repos and not added:
        raise ReleaseError(
            "no repo to read: this host has no gate job; name one with --repo owner/name or --fleet FILE"
        )
    found = state_counts.report(window, now, [(repo, _gate_state(repo, home)) for repo in repos])
    for path, sources in added:
        found = found.adding(path, sources)
    sys.stdout.write(found.json() if args.json else found.text())
    return 0


def _gate_state(repo: RepoName, home: Path) -> Path | None:
    """S-129-7: the state directory of repo's gate on this host, from its launchd job's
    WorkingDirectory; None when this host has no gate job for it, its checkout is gone or is no
    git checkout, or its state directory is gone"""
    job = read_job(str(repo), home)
    if job is None:
        return None
    checkout = job.get("WorkingDirectory")
    if not isinstance(checkout, str):
        raise ReleaseError(f"the launchd job for {repo} has no WorkingDirectory")
    git = Git(Path(checkout))
    if not Path(checkout).is_dir() or not git.ok("rev-parse", "--git-common-dir"):
        return None
    state = state_dir(git)
    return state if state.is_dir() else None


def _refused_or_none(root: Path) -> tuple[refused.Refusal, ...]:
    """S-052-11: the checkout config's refused keys, for the --json of a command that reports a
    config it can't read in its own record (factory's gate check, the gate's tick): none then,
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


def _land_app(root: Path, key: Path, environ: Mapping[str, str], api: Api | None, signer: Signer | None) -> AppPush:
    """`land --app-key`: the App's token for the protected branches' pushes (spec 054). The App
    is [agents] app_id, and the repository the one the Actions job runs for, else origin's"""
    app_id = app_id_of(root)
    if app_id is None:  # S-054-4
        raise ReleaseError(
            f"--app-key names an App's key, but [agents] in {CONFIG_PATH} sets no app_id; set [agents] app_id"
            f" in {CONFIG_PATH}, or drop --app-key; nothing was pushed"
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


def _decide(
    root: Path, args: argparse.Namespace, pulls: Pulls, reads: area_record.Reads, rules: RulesReader | None
) -> int:
    """Spec 030: `decide levels` from the working tree's config or --ref's; `decide classify`
    by the levels at --ref, never the change's own, with the production record when the
    levels there ask for it (spec 083); a pull request's with its landing level and evidence,
    the required checks read through rules only when --ref has [decisions.earned]"""
    git = Git(root)
    if args.decide == "levels":
        policy = Policy.load(config_path(root)) if args.ref is None else policy_at(git, args.ref)
        rows = decide.levels(policy.decisions, policy.autonomy)
        if args.json:
            record = {
                "veto_hours": int(policy.decisions.veto_hours),
                "zones": [r.record() for r in rows],
                "refused": refused.records(policy.refused),  # S-052-11
            }
            print(json.dumps(record, indent=2))
        else:
            print(f"veto_hours: {int(policy.decisions.veto_hours)}")
            for row in rows:
                print(row.text())
        return 0
    if args.pr is not None and args.pr < 1:
        raise ReleaseError(f"--pr is a pull request's number, got {args.pr}")
    landed: earned.Landing | None = None  # a change given as --files has no evidence, and earns nothing
    if args.pr is not None:
        base, _, found, landed = _classify_pull(root, args.ref, args.pr, pulls, reads, rules)
    else:
        base = Base.read(git, args.ref).with_record(git, reads)
        found = classify_paths(base, [RepoPath.given(p) for p in args.files])
    if args.json:  # S-052-11: the refused keys of the config at --ref, whose levels it read
        record = found.record() if landed is None else landed.classified(found)
        sys.stdout.write(json.dumps(record | {"refused": refused.records(base.policy.refused)}, indent=2) + "\n")
    else:
        sys.stdout.write(found.text() if landed is None else landed.text(found))
    return 0


def _classify_pull(
    root: Path, ref: str, number: int, pulls: Pulls, reads: area_record.Reads, rules: RulesReader | None
) -> tuple[Base, PullChange, Classification, earned.Landing]:
    """`decide classify --pr N` by the levels at ref (D-48): the base, the pull request's
    change as GitHub gives it now, its zones, and its landing level and evidence (spec 083)"""
    git = Git(root)
    base = Base.read(git, ref).with_record(git, reads)
    change = pulls.pull_change(number)
    found = classify_change(base, pulls, change)
    return base, change, found, _landing(root, base, change, found, rules)


def _landing(
    root: Path, base: Base, change: PullChange, found: Classification, rules: RulesReader | None
) -> earned.Landing:
    """Spec 083: the pull request's landing level by the base's [decisions] alone (D-48, D-101).
    The required checks are read only when the base has [decisions.earned], and the raised
    areas count only when with_record read them; what wasn't read holds nothing"""
    decisions = base.policy.decisions
    raised = frozenset(base.raised) if base.record_reason() is not None else None
    proof = None if decisions.earned is None else _proof(root, base.policy, change, rules)
    changed, unmeasured = earned.changed_of(change)
    return earned.landing(found, changed, decisions, raised, proof, unmeasured)


def _proof(root: Path, policy: Policy, change: PullChange, rules: RulesReader | None) -> earned.Proof:
    """Whether the base's branch requires a check that proves, by merge_checks.py's reading
    (spec 080) of the base repo's rules; a reading that fails holds nothing, never stops it"""
    land = policy.autonomy.configured(Stage(StageKind.LAND))
    try:
        found = merge_checks.report(root, change.repo or _known_origin(root), policy.branch, land, rules)
    except ReleaseError as exc:  # a workflow or package.json the reading can't read
        return earned.Proof(None, f"the required checks can't be read: {exc}")
    return earned.proof_of(found)


def _decide_record(root: Path, as_json: bool, reads: area_record.Reads) -> int:
    """Spec 083: the production record of each area a failed release touched, by the working
    tree's [operate] incident_label and [decisions] clean_releases; printed only once every
    read is done, so a read that fails prints no area"""
    policy = Policy.load(config_path(root))
    found = area_record.read(Git(root), reads, policy.operate.incident_label, policy.decisions.clean_releases)
    if as_json:
        print(json.dumps(found.record(), indent=2))
    else:
        sys.stdout.write(found.text())
    return 0


def _autonomy(root: Path, ref: str, as_json: bool, github: GitHub) -> int:
    """Spec 040: every stage's level at ref, never the working tree's, so a change that raises
    a level is read by the level it would replace; the hold read through gh, which stops it
    when it can't be read, as a level under an unknown hold is unknown"""
    policy = policy_at(Git(root), ref)
    hold = Hold.read(github)
    rows = policy.autonomy.levels(hold, [EnvironmentName(name) for name in policy.environments])
    if as_json:
        record = {
            "hold": list(hold.issues),
            "stages": [row.record() for row in rows],
            "refused": refused.records(policy.refused),  # S-052-11: the config's at ref
        }
        print(json.dumps(record, indent=2))
        return 0
    for issue in hold.issues:
        print(f"hold: {issue}")
    width = max(18, *(len(row.stage) for row in rows))
    for row in rows:
        print(row.text(width))
    return 0


def _window(root: Path, ref: str, as_json: bool, graphql: Callable[[], land_window.Graphql], now: dt.datetime) -> int:
    """Spec 056: the land window at ref, never the working tree's, as `autonomy` reads its
    levels; GitHub is asked for the last held merge only when the config has the section"""
    window = policy_at(Git(root), ref).land_window
    last = None if window is None else land_window.last_held_merge(graphql(), window.labels)
    record = land_window.record(window, now, last)
    if as_json:
        print(json.dumps(record, indent=2))
        return 0
    for key, value in record.items():
        shown = ", ".join(value) if isinstance(value, list) else json.dumps(value).strip('"')
        print(f"{key}: {shown}")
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


def _review_history(
    root: Path, args: argparse.Namespace, reads: Callable[[Path], review_history.Reads], now: dt.datetime
) -> int:
    """Spec 073: the history pack of the files pull request N touches, in the checkout's repo;
    printed only once every read is done, so a failure prints nothing (S-073-8)"""
    if not root.is_dir():
        raise ReleaseError(f"--repo {root} is not a folder")
    git = Git(root)
    if not git.ok("rev-parse", "--show-toplevel"):
        raise ReleaseError(
            f"review history runs in the repo's checkout, and git can't read {root}: `git -C {root} status`"
        )
    top = Path(git.run("rev-parse", "--show-toplevel").strip())
    checkout = Git(top)
    app_id = gh_identity_of(top).app_id
    label = review_history.incident_label(top)
    text = review_history.history(
        checkout, lambda: reads(top), args.number, args.days, args.limit, args.before, app_id, label, now, args.json
    )
    sys.stdout.write(text)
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


def _evals(root: Path, resolves: evals.Resolves | None = None, gate: bool = False) -> int:
    """Spec 025: one line per violation, exit 1 when any; a repository without evals/ passes,
    so CI runs the check before the suite exists. With gate, also exit 1 naming each kind
    short of the first suite's counts (S-025-16), an empty suite short of all"""
    report = evals.check(root, resolves)
    if report is None:
        print(f"no case under {evals.SUITE}/: nothing to check")
    else:
        for violation in report.violations:
            print(violation)
        if report.violations:
            return 1
        print(f"{evals.MANIFEST}: well formed, {report.cases} cases")
    if not gate:
        return 0
    short = evals.gate_short(report.entries if report is not None else ())
    if short:
        print(f"gate off: short of the first suite's counts, {', '.join(str(s) for s in short)}")
        return 1
    print("gate on: " + ", ".join(f"{need} {kind}" for kind, need in evals.GATE.items()) + " cases at least")
    return 0


def _tolerance(text: str) -> Fraction:
    if not re.fullmatch(r"0(\.[0-9]+)?|1(\.0+)?", text):
        raise argparse.ArgumentTypeError(f"a decimal from 0 to 1, such as 0.05; got {text!r}")
    return Fraction(text)


def _every(text: str) -> Every:
    """S-103-9: `shipmill gate --every`, whole minutes within 5..1440"""
    if not re.fullmatch(r"[0-9]+", text):
        raise argparse.ArgumentTypeError(f"whole minutes, {EVERY_MIN}..{EVERY_MAX}; got {text!r}")
    try:
        return Every(int(text))
    except ValueError as exc:
        raise argparse.ArgumentTypeError(str(exc)) from None


def _item_number(text: str) -> int:
    """Spec 147: an issue or pull request number, a positive whole number"""
    if not re.fullmatch(r"[1-9][0-9]*", text, re.ASCII):
        raise argparse.ArgumentTypeError(f"an issue or pull request number, such as 12; got {text!r}")
    return int(text)


def _dropped(args: argparse.Namespace) -> str | None:
    """S-161-17, D-205: the refusal of a dropped command, naming what to run instead; None for any
    other command"""
    cmd = cli_command()
    if args.command != "status":
        return None
    named = "" if args.slug is None else f" -R {args.slug}"
    if args.item is not None:
        goal = re.fullmatch(r"G-[1-9][0-9]*", args.item.strip(), re.ASCII)
        number = re.search(r"([1-9][0-9]*)/?$", args.item.strip(), re.ASCII)
        item = args.item.strip() if goal else (number.group(1) if number else "N")
        return f"status --item is dropped (spec 161): run `{cmd} items show {item}{named}`"
    if args.summary or args.full:
        return f"status --summary is dropped (spec 161): run `{cmd} status`, whose verdict and summary say it"
    return None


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


def _item_or_goal(text: str) -> int | str:
    """S-161-27: `items show`'s item, an issue or pull request number or a goal's id, G-n"""
    if re.fullmatch(r"G-[1-9][0-9]*", text, re.ASCII):
        return text
    if not re.fullmatch(r"[1-9][0-9]*", text, re.ASCII):
        raise argparse.ArgumentTypeError(
            f"an issue or pull request number, such as 12, or a goal, such as G-3; got {text!r}"
        )
    return int(text)


def _claim_number(text: str) -> ClaimNumber:
    """S-102-14: `shipmill claim`'s number, a positive whole number"""
    if not re.fullmatch(r"[1-9][0-9]*", text, re.ASCII):
        raise argparse.ArgumentTypeError(f"an issue or pull request number, such as 12; got {text!r}")
    return ClaimNumber(int(text))


def _session_id(text: str) -> review_record.SessionId:
    """S-118-6: `review record --writer`, a session id, checked with the other arguments"""
    try:
        return review_record.SessionId.parse(text)
    except ReleaseError as exc:
        raise argparse.ArgumentTypeError(str(exc)) from None


def _claim_minutes(text: str) -> int:
    """S-102-14: `shipmill claim --minutes`, whole minutes within 15..1440"""
    if not re.fullmatch(r"[0-9]+", text, re.ASCII) or not MINUTES_MIN <= int(text) <= MINUTES_MAX:
        raise argparse.ArgumentTypeError(f"whole minutes, {MINUTES_MIN}..{MINUTES_MAX}; got {text!r}")
    return int(text)


def _case_path(text: str) -> PurePosixPath:
    if not evals.case_path_ok(text):
        raise argparse.ArgumentTypeError(f"a case's path relative to evals/, such as <skill>/<case>; got {text!r}")
    return PurePosixPath(text)


def _evals_compare(base_file: Path, head_file: Path, changed: frozenset[PurePosixPath], tolerance: Fraction) -> int:
    """Spec 025, D-37: one line per case that moved, then both pass rates; exit 1 on a
    regression or on a run stopped at its budget, 2 on a missing or malformed result"""
    base, head = evals.read_result(base_file), evals.read_result(head_file)
    # the budget first: a run it stopped compares nothing, and a changed case it never
    # reached holds no runs, so naming that case would hide the budget line (S-025-14)
    stopped = evals.budget_reached(base, head)
    if stopped is not None:
        print(stopped)
        return 1
    unknown = sorted(changed - set(head.cases))
    if unknown:
        named = ", ".join(str(p) for p in unknown)
        raise ReleaseError(f"--changed {named}: {head_file} holds no such case")
    result = evals.compare(base, head, changed, tolerance)
    for moved in result.moved:
        print(moved)
    if result.suite_worse:
        print(f"suite got worse: the head's pass rate is more than {float(tolerance):g} below the base's")
    for side, rate in (("base", result.base), ("head", result.head)):
        shown = f"{float(rate.value):.3f}" if rate.runs else "none"
        print(f"{side} pass rate: {shown} ({rate} runs)")
    return 1 if result.failed else 0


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
    """Spec 024: check exits 1 naming each broken rule; show and ids refuse a broken direction.
    Spec 071: in a component, check reads its product's direction for its serves lines' ids, and
    show adds the product's goals and non-goals; either exits 2, printing nothing, when the
    product's direction can't be read"""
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
    if args.product == "serves":
        goal = ItemId.parse(args.id)
        serving = None if args.clear else Serves.of(args.goals)
        served = product.serves(root, goal, serving)
        print(f"{goal} has no serves line; nothing written" if served is None else served.text)
        return 0
    direction = read_product(root)
    if args.product == "ids":
        for item in direction.all_items():
            print(item)
        return 0
    sections = [Section.named(option) for option in args.section]
    home = _home_of(root, args, reach) if Inherited.wanted(sections) else None
    product_part = None if home is None else home()  # read whole before a line is printed (S-071-7)
    if args.json:
        today = dt.datetime.now(dt.UTC).date()  # a date horizon's `past` reads in UTC (S-105-5)
        record = direction.record(sections, today=today)
        if product_part is not None:
            record["product"] = product_part.record(sections, today=today)
        print(json.dumps(record, indent=2, ensure_ascii=False))
    elif product_part is None:
        sys.stdout.write(direction.render(sections))
    else:
        sys.stdout.write(direction.render(sections) + "\n" + product_part.render(sections))
    return 0


def _job_key(given: Path | None) -> Path | None:
    """S-100-9: the key file --anthropic-api-key names, made absolute, for the job's arguments,
    once the gate's own read_key passes it: a file the gate would refuse is TokenRefused, exit 2,
    before anything is written. The key read stays here; only the path goes into the job"""
    if given is None:
        return None
    source = KeySource.of(given)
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
        named = KeySource.of(args.anthropic_api_key).path
        fix = f"run shipmill launchd {args.slug} {SANDBOX_FLAG} {KEY_FLAG} {named}"
        raise ReleaseError(f"{KEY_FLAG} needs {SANDBOX_FLAG}: {NEEDS_SANDBOX}; fix: {fix}", fix)
    api_key = _job_key(args.anthropic_api_key)  # the parser refused it with --claude-token (S-100-7)
    if args.sandbox:  # #2082: stderr only, never written into the job or --print's plist
        print(SANDBOX_EXPERIMENTAL, file=sys.stderr)
    git = Git(root)
    check_checkout(git, args.slug)
    key = _job_app_key(args.app_key)
    token: Path | None = None if args.claude_token is None else TokenSource.of(args.claude_token, home).path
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
    """Whether the old parser has the command or the group words name (spec 169 section 2)"""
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
    except ReleaseError as exc:
        print(f"shipmill: {exc}", file=sys.stderr)
        code = 2
    except RulesFailed as exc:  # #3114: as the triage read's fail wrote it when the rules lived there
        print(f"error: {exc}", file=sys.stderr)
        code = 2
    sys.exit(code)
