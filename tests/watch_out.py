"""The watch's names as its tests take them, from where spec 169 put each, and what `state triage` and
`state intake` say given as the JSON lines the tests write, made the typed rows the rules read"""

import datetime as dt
import functools
import json
import os
import subprocess
import tempfile
import tomllib as tomllib
from collections.abc import Callable, Mapping, Sequence
from dataclasses import fields
from pathlib import Path
from typing import Any

from shipmill import policy
from shipmill.commands import script_chains_show, state_intake, state_triage, state_watch
from shipmill.commands.state_intake import Intake
from shipmill.commands.state_triage import Triage
from shipmill.commands.state_watch import SKILLS as SKILLS
from shipmill.commands.state_watch import SWEEP_READERS as SWEEP_READERS
from shipmill.commands.state_watch import Asked, Watch, config_of
from shipmill.commands.state_watch import PypiWait as PypiWait
from shipmill.commands.state_watch import answer_version as answer_version
from shipmill.commands.state_watch import asked_of as asked_of
from shipmill.commands.state_watch import asked_upgrades as asked_upgrades
from shipmill.commands.state_watch import checked as checked
from shipmill.commands.state_watch import direction_problems as direction_problems
from shipmill.commands.state_watch import direction_state as direction_state
from shipmill.commands.state_watch import fetch_landing as fetch_landing
from shipmill.commands.state_watch import fresh_snapshot as fresh_snapshot
from shipmill.commands.state_watch import gate_read as gate_read
from shipmill.commands.state_watch import incident_rows as incident_rows
from shipmill.commands.state_watch import intake_asked as intake_asked
from shipmill.commands.state_watch import intake_read as intake_read
from shipmill.commands.state_watch import intake_rows as intake_rows
from shipmill.commands.state_watch import known_runs as known_runs
from shipmill.commands.state_watch import land_queue as land_queue
from shipmill.commands.state_watch import landing_rows as landing_rows
from shipmill.commands.state_watch import lane_rows as lane_rows
from shipmill.commands.state_watch import milestones as milestones
from shipmill.commands.state_watch import path_cli as path_cli
from shipmill.commands.state_watch import paused_rows as paused_rows
from shipmill.commands.state_watch import pinned_run as pinned_run
from shipmill.commands.state_watch import plan_trust as plan_trust
from shipmill.commands.state_watch import plugin_rows as plugin_rows
from shipmill.commands.state_watch import plugin_version as plugin_version
from shipmill.commands.state_watch import production_rows as production_rows
from shipmill.commands.state_watch import read_known as read_known
from shipmill.commands.state_watch import report_rows as report_rows
from shipmill.commands.state_watch import shipmill_cli as shipmill_cli
from shipmill.commands.state_watch import skill_names as skill_names
from shipmill.commands.state_watch import snapshot_of as snapshot_of
from shipmill.commands.state_watch import spawn as spawn
from shipmill.commands.state_watch import subject_reads as subject_reads
from shipmill.commands.state_watch import tier_rows as tier_rows
from shipmill.commands.state_watch import trends_fix as trends_fix
from shipmill.commands.state_watch import triage_asked as triage_asked
from shipmill.commands.state_watch import triage_read as triage_read
from shipmill.commands.state_watch import upstream_rows as upstream_rows
from shipmill.commands.state_watch import version_tags as version_tags
from shipmill.commands.state_watch import window_read as window_read
from shipmill.domain import ShipmillError
from shipmill.domain.gate import (
    watch_chains,
    watch_feedback,
    watch_host,
    watch_issues,
    watch_operate,
    watch_plans,
    watch_questions,
    watch_release,
    watch_row,
    watch_waits,
)
from shipmill.domain.gate.gate_records import End as End
from shipmill.domain.gate.watch_chains import chain_no_gate_rows as chain_no_gate_rows
from shipmill.domain.gate.watch_expedite import Opportunity as Opportunity
from shipmill.domain.gate.watch_expedite import class_rows as class_rows
from shipmill.domain.gate.watch_expedite import classed as classed
from shipmill.domain.gate.watch_expedite import expedite_marked as expedite_marked
from shipmill.domain.gate.watch_facts import KNOWN_PR_FIELDS as KNOWN_PR_FIELDS
from shipmill.domain.gate.watch_facts import PR_FIELDS as PR_FIELDS
from shipmill.domain.gate.watch_facts import Issue as Issue
from shipmill.domain.gate.watch_facts import Known as Known
from shipmill.domain.gate.watch_facts import Run as Run
from shipmill.domain.gate.watch_facts import Tag as Tag
from shipmill.domain.gate.watch_facts import known_of as known_of
from shipmill.domain.gate.watch_facts import parse_time as parse_time
from shipmill.domain.gate.watch_feedback import FEEDBACK_AFTER as FEEDBACK_AFTER
from shipmill.domain.gate.watch_feedback import Feedback as Feedback
from shipmill.domain.gate.watch_host import gate_app_rows as gate_app_rows
from shipmill.domain.gate.watch_host import gate_label as gate_label
from shipmill.domain.gate.watch_host import loop_row as loop_row
from shipmill.domain.gate.watch_host import session_rows as session_rows
from shipmill.domain.gate.watch_issues import BY_PULL_REQUEST as BY_PULL_REQUEST
from shipmill.domain.gate.watch_issues import DECIDED_STATES as DECIDED_STATES
from shipmill.domain.gate.watch_issues import TRIAGE_ACTION as TRIAGE_ACTION
from shipmill.domain.gate.watch_issues import split_issues as split_issues
from shipmill.domain.gate.watch_issues import with_start as with_start
from shipmill.domain.gate.watch_landing import Queue as Queue
from shipmill.domain.gate.watch_landing import Queued as Queued
from shipmill.domain.gate.watch_landing import Window as Window
from shipmill.domain.gate.watch_landing import depends_holds as depends_holds
from shipmill.domain.gate.watch_landing import land_rows as land_rows
from shipmill.domain.gate.watch_landing import open_hold as open_hold
from shipmill.domain.gate.watch_landing import parse_window as parse_window
from shipmill.domain.gate.watch_operate import ActiveRun as ActiveRun
from shipmill.domain.gate.watch_operate import Current as Current
from shipmill.domain.gate.watch_operate import Deployment as Deployment
from shipmill.domain.gate.watch_operate import Status as Status
from shipmill.domain.gate.watch_operate import active_rows as active_rows
from shipmill.domain.gate.watch_operate import bake_start as bake_start
from shipmill.domain.gate.watch_operate import current_deployment as current_deployment
from shipmill.domain.gate.watch_operate import deployments_forbidden_row as deployments_forbidden_row
from shipmill.domain.gate.watch_operate import operate_idle as operate_idle
from shipmill.domain.gate.watch_operate import operate_start as operate_start
from shipmill.domain.gate.watch_operate import postmortem_named as postmortem_named
from shipmill.domain.gate.watch_operate import proposal_issues as proposal_issues
from shipmill.domain.gate.watch_operate import settings_rows as settings_rows
from shipmill.domain.gate.watch_operate import unhealthy_row as unhealthy_row
from shipmill.domain.gate.watch_operate import unpromoted_row as unpromoted_row
from shipmill.domain.gate.watch_plans import GOAL_ACTION as GOAL_ACTION
from shipmill.domain.gate.watch_plans import OPPORTUNITY_ACTION as OPPORTUNITY_ACTION
from shipmill.domain.gate.watch_plans import PLAN_ACTION as PLAN_ACTION
from shipmill.domain.gate.watch_plans import PLANS_ACTION as PLANS_ACTION
from shipmill.domain.gate.watch_plans import PROJECT_ACTION as PROJECT_ACTION
from shipmill.domain.gate.watch_plans import SWEPT_PLANS as SWEPT_PLANS
from shipmill.domain.gate.watch_plans import UNCLEAR_ACCEPT_ASKED as UNCLEAR_ACCEPT_ASKED
from shipmill.domain.gate.watch_plans import IntakeShown
from shipmill.domain.gate.watch_plans import Plans as Plans
from shipmill.domain.gate.watch_plans import direction_titles as direction_titles
from shipmill.domain.gate.watch_plugin import ANSWER_SHOWN as ANSWER_SHOWN
from shipmill.domain.gate.watch_plugin import USER_UPDATE as USER_UPDATE
from shipmill.domain.gate.watch_plugin import PathCli as PathCli
from shipmill.domain.gate.watch_plugin import path_cli_row as path_cli_row
from shipmill.domain.gate.watch_questions import declined as declined
from shipmill.domain.gate.watch_release import PlanFailed as PlanFailed
from shipmill.domain.gate.watch_release import marketplace_release as marketplace_release
from shipmill.domain.gate.watch_release import merged_waits as merged_waits
from shipmill.domain.gate.watch_release import plan_failed_row as plan_failed_row
from shipmill.domain.gate.watch_release import pypi_wait_row as pypi_wait_row
from shipmill.domain.gate.watch_row import ACTION as ACTION
from shipmill.domain.gate.watch_row import AGENT as AGENT
from shipmill.domain.gate.watch_row import FIX_INDENT as FIX_INDENT
from shipmill.domain.gate.watch_row import FIXED as FIXED
from shipmill.domain.gate.watch_row import GateRead as GateRead
from shipmill.domain.gate.watch_row import GateReadFailed as GateReadFailed
from shipmill.domain.gate.watch_row import WatchRow as WatchRow
from shipmill.domain.gate.watch_snapshot import Snapshot as Snapshot
from shipmill.domain.gate.watch_tiers import SWEPT as SWEPT
from shipmill.domain.gate.watch_tiers import SWEPT_READS as SWEPT_READS
from shipmill.domain.gate.watch_tiers import TIERS as TIERS
from shipmill.domain.gate.watch_tiers import UNFINISHED as UNFINISHED
from shipmill.domain.gate.watch_tiers import UNREAD_INCIDENT as UNREAD_INCIDENT
from shipmill.domain.gate.watch_tiers import BaseReading as BaseReading
from shipmill.domain.gate.watch_tiers import Due as Due
from shipmill.domain.gate.watch_tiers import base_row as base_row
from shipmill.domain.gate.watch_tiers import bot_rows as bot_rows
from shipmill.domain.gate.watch_tiers import first_upload as first_upload
from shipmill.domain.gate.watch_tiers import hold_rows as hold_rows
from shipmill.domain.gate.watch_tiers import operate_rows as operate_rows
from shipmill.domain.gate.watch_tiers import ordered as ordered
from shipmill.domain.gate.watch_tiers import publish_row as publish_row
from shipmill.domain.gate.watch_tiers import rerun_fix as rerun_fix
from shipmill.domain.gate.watch_tiers import work_branch_rows as work_branch_rows
from shipmill.domain.gate.watch_upstream import upstream_report_rows as upstream_report_rows
from shipmill.domain.gate.watch_upstream import upstream_unreadable_row as upstream_unreadable_row
from shipmill.domain.gate.watch_waits import host_paused_rows as host_paused_rows
from shipmill.domain.grammar import LOGIN as LOGIN
from shipmill.domain.grammar import WORK_BRANCH as WORK_BRANCH
from shipmill.domain.items.chain import ChainRow
from shipmill.domain.items.intake_shown import GoalReportShown, GoalStateShown, HeadShown, IntakeRow, PlanShown
from shipmill.domain.items.triage_shown import Room, TriageRow
from shipmill.domain.items.triage_text import DIRECTION_LABEL as DIRECTION_LABEL
from shipmill.domain.items.triage_text import added_by_person, direction_issue, waits_on_decision
from shipmill.domain.release import release_marks
from shipmill.forge import gh_call, watch_reads
from shipmill.forge.pinned_cli import pinned as pinned
from shipmill.forge.pinned_cli import unserved as unserved
from shipmill.forge.watch_reads import DIRECTION_SEARCH as DIRECTION_SEARCH
from shipmill.forge.watch_reads import ISSUE_LIMIT as ISSUE_LIMIT
from shipmill.forge.watch_reads import decided_prs_command as decided_prs_command
from shipmill.forge.watch_reads import open_starts as open_starts
from shipmill.forge.watch_reads import upgrade_untrusted as upgrade_untrusted
from shipmill.host import watch_checkout
from shipmill.host.child import child_failure
from shipmill.host.plugin_pin import PLUGIN_JSON as PLUGIN_JSON
from shipmill.host.watch_checkout import branch_specs as branch_specs
from shipmill.host.watch_checkout import gate_home as gate_home
from shipmill.host.watch_checkout import main_checkout as main_checkout
from shipmill.host.watch_checkout import operate_caller as operate_caller
from shipmill.host.watch_checkout import package_name as package_name
from shipmill.policy import Settings
from shipmill.policy.autonomy import Autonomy
from shipmill.policy.table import CONFIG_PATH as POLICY
from shipmill.store import watch_host as host_reads
from shipmill.store.watch_host import credential_name as credential_name
from shipmill.store.watch_host import key_file as key_file
from shipmill.store.watch_host import own_environments as own_environments
from shipmill.store.watch_host import path_shipmill as path_shipmill
from shipmill.store.watch_host import pauses_folder as pauses_folder
from shipmill.store.watch_host import shadow_rows as shadow_rows
from shipmill.store.watch_host import token_file as token_file

from .conftest import at_origin_head, inited_checkout
from .in_process import main_in_process as main_in_process
from .moved_commands import command

Refused = ShipmillError
Row = watch_row.made
arguments = state_watch.parser_of
run = state_watch.output
gh_read = gh_call.gh_read
type Execute = Callable[..., subprocess.CompletedProcess[str]]
NOW = dt.datetime(2026, 10, 27, 12, 0, tzinfo=dt.UTC)
NEEDED = {"name": "demo", "mode": "off"}
RELEASES = {
    "changelog": 'style = "keep-a-changelog"\n',
    "lanes.stable": 'schedule = ["Mon 07:00 UTC"]\n',
    "bump": 'from = "headings"\nminor = ["Added"]\n',
}
INTAKE_KINDS = {
    "goal": ("plans", PlanShown),
    "plan": ("plans", PlanShown),
    "project": ("heads", HeadShown),
    "goal-state": ("goals", GoalStateShown),
    "goal-report": ("reports", GoalReportShown),
}


def shown(kind: type[Any], line: Mapping[str, Any]) -> Any:
    """The row of a line, a key it doesn't have null and one no field holds left out"""
    given = {f.name: line.get(f.name) for f in fields(kind) if f.name in line or f.default is f.default_factory}
    return kind(**{k: tuple(v) if isinstance(v, list) else v for k, v in given.items()})


def triaged(text: str) -> tuple[TriageRow, ...]:
    """`state triage`'s rows of its old lines, a flag's key left out read as false"""
    lines = [json.loads(line) for line in text.splitlines() if line.strip()]
    base = {"title": "", "note": "", "tier": None, "place": None, "holder": "", "step": None}
    return tuple(TriageRow.of({**base, **line}) for line in lines if "number" in line)


def answered(text: str, action: bool = False) -> Triage:
    """`state triage`'s whole result of its old lines"""
    return Triage(state_triage.NAME, "o/r", action, triaged(text), room_of(text), ())


def room_of(text: str) -> Room | None:
    """The room line of `state triage --wip`; None without one"""
    lines = [json.loads(line) for line in text.splitlines() if line.strip()]
    found = next((line for line in lines if "number" not in line), None)
    return None if found is None else Room(found["wip"], found["in_progress"], found["room"], tuple(found["ready"]))


def intake_result(text: str) -> Intake:
    """`state intake`'s whole result of its old lines"""
    read = intaken(text)
    level = Autonomy.OBSERVE if read.observe else Autonomy.PROPOSE
    asked = (read.plans, read.heads, read.goals, read.reports)
    return Intake(state_intake.NAME, "o/r", False, level, None, None, (), read.rows, *asked, ())


def intaken(text: str) -> IntakeShown:
    """What the watch reads of `state intake`'s old lines"""
    lines = [json.loads(line) for line in text.splitlines() if line.strip()]
    said: dict[str, list[Any]] = {name: [] for name in ("rows", "plans", "heads", "goals", "reports")}
    for line in lines:
        if "autonomy" in line:
            continue
        name, kind = INTAKE_KINDS.get(line["kind"], ("rows", IntakeRow))
        said[name].append(shown(kind, line))
    observe = any(line.get("autonomy") == "observe" for line in lines)
    return IntakeShown(observe, **{name: tuple(rows) for name, rows in said.items()})


def watch(root: Path = Path(), now: dt.datetime = NOW, repo: str = "o/r", **asked: Any) -> Watch:
    """A run on the checkout root, its config read as the command reads it; this repo's own from its file,
    since CI's checkout has no origin/HEAD. A bare folder becomes a checkout"""
    given = asked.get("config")
    if root == Path() and given is None:
        given = POLICY
    elif not (root / ".git").exists():
        inited_checkout(root)
    return Watch(Asked(repo, **asked), root, now, config_of(root, given))


def whole(text: str) -> str:
    """text with the keys a config must have and it leaves out: the watch reads no part of a config the
    strict reader refuses"""
    said = tomllib.loads(text)
    released = said.get("mode", "off") != "off" or "lanes" in said
    needed = NEEDED | ({"version_files": "pyproject"} if released else {})
    keys = [f'{key} = "{value}"\n' for key, value in needed.items() if key not in said]
    agents = said.get("agents")
    if isinstance(agents, dict) and "prompt" not in agents:
        text = text.replace("[agents]\n", '[agents]\nprompt = "/t"\n', 1)
    ends = [f"\n[{key}]\n{body}" for key, body in RELEASES.items() if key.partition(".")[0] not in said]
    return "".join([*keys, text, *(ends if released else [])])


def settings_read(text: str) -> Settings:
    """The settings of a config's text, whole, as the watch reads it at origin/HEAD"""
    return policy.load(whole(text), POLICY.as_posix())


def environment(name: str, source: str | None, bake_minutes: int, deploy: str = "act") -> state_watch.Promoted:
    """An environment as its promotion is read, with its deploy level"""
    return state_watch.Promoted(name, source, bake_minutes, deploy)


def agents_rows(text: str) -> list[WatchRow]:
    """gate_app_rows of a config's [agents] table"""
    with tempfile.TemporaryDirectory() as folder:
        w = configured(whole(text), Path(folder))
        assert w.config is not None
        return gate_app_rows(state_watch.app_table(w.config))


def landing_branch(text: str | None, default: str) -> str:
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        return (watch(root) if text is None else configured(whole(text), root)).landing_branch(default)


def queued_label(text: str) -> str | None:
    with tempfile.TemporaryDirectory() as folder:
        window = settings_of(configured(text, Path(folder))).land_window
    return None if window is None else window.queued_label


def settings_of(w: Watch) -> Settings:
    assert w.settings is not None
    return w.settings


def configured(text: str, root: Path, now: dt.datetime = NOW, **asked: Any) -> Watch:
    """watch, its checkout given the config text"""
    path = root / POLICY
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return watch(at_origin_head(root), now, **asked)


def answering(proc: subprocess.CompletedProcess[str]) -> subprocess.CompletedProcess[str]:
    """A fake's JSON lines as `shipmill state watch --json` prints them (spec 169): one object with the rows
    and the notes; a run that failed as its refusal, and one that printed no rows as it is"""
    if proc.returncode not in (0, 1):
        refusal = {"code": "FAILED", "rule": None, "message": proc.stderr.strip().removeprefix("error: "), "fix": None}
        failed = {"ok": False, "command": "state watch", "refusals": [refusal]}
        return subprocess.CompletedProcess(proc.args, proc.returncode, json.dumps(failed) + "\n", "")
    if proc.returncode == 1 and not proc.stdout.strip():
        return proc
    answer = {
        "ok": True,
        "command": "state watch",
        "repo": "o/r",
        "action": proc.returncode == 1,
        "rows": [json.loads(line) for line in proc.stdout.splitlines()],
        "notes": proc.stderr.splitlines(),
    }
    return subprocess.CompletedProcess(proc.args, proc.returncode, json.dumps(answer) + "\n", "")


def watched(ran: subprocess.CompletedProcess[str]) -> subprocess.CompletedProcess[str]:
    """`shipmill state watch --json`'s run (spec 169, S-169-30) as its readers take one: stdout a JSON line per
    row, stderr the notes and what the child wrote there; a run that gave no result, or an answer of another
    shape, exits 2 (an unexpected failure's 1 is no answer), why on the last line of its stderr"""
    try:
        answer = json.loads(ran.stdout)
    except ValueError:
        answer = None
    if ran.returncode not in (0, 1) or not isinstance(answer, dict) or not whole_watch(answer):
        printed = f"it printed {ran.stdout[:200]!r}, not its result" if ran.stdout.strip() else "it printed no result"
        said = gave_no_result(ran) or not ran.stderr.strip()
        why = f"error: {child_failure(ran) if gave_no_result(ran) else printed}\n" if said else ""
        return subprocess.CompletedProcess(ran.args, max(ran.returncode, 2), "", ran.stderr + why)
    out = "".join(f"{json.dumps(row)}\n" for row in answer["rows"])
    notes = "".join(f"{note}\n" for note in answer["notes"])
    return subprocess.CompletedProcess(ran.args, ran.returncode, out, notes + ran.stderr)


def whole_watch(answer: Mapping[str, object]) -> bool:
    """Whether the object is the watch's result, so another is refused, never read as nothing found"""
    rows, notes = answer.get("rows"), answer.get("notes")
    return (
        answer.get("ok") is True
        and isinstance(rows, list)
        and all(isinstance(row, dict) and {"state", "subject", "detail", "agent"} <= set(row) for row in rows)
        and isinstance(notes, list)
    )


def gave_no_result(ran: subprocess.CompletedProcess[str]) -> bool:
    """Whether a child printed a moved command's failure, one object whose `ok` is false (O-1): an
    unexpected failure exits 1, as a report with an action row does, so its stdout is no answer.
    Any other output, a script's JSON line per row among it, says nothing of the kind"""
    try:
        answer = json.loads(ran.stdout)
    except ValueError:
        return False
    return isinstance(answer, dict) and answer.get("ok") is False


def watch_run(cwd: Path, env: Mapping[str, str], *words: str) -> subprocess.CompletedProcess[str]:
    """`shipmill state watch <words>` in this process, every command it starts run with env and, without a
    folder of its own, in cwd: as its readers take it, a JSON line per row and the notes on stderr; with
    --text, as it prints"""
    here = () if "--repo-dir" in words or "--repo" in words else ("--repo", str(cwd))
    how = () if "--text" in words or "--json" in words else ("--json",)
    with gh_call.environment(env), gh_call.working(cwd):
        done = command(state_watch, *here, *words, *how, home=Path(env["HOME"]))
    proc = subprocess.CompletedProcess(["watch_state.py", *words], done.code, done.out, done.err)
    return proc if "--text" in words else watched(proc)


# -- the rules over triage's and intake's rows ------------------------------------------------------


def intake(
    repo: str, code: int, triage: str, prs: list[Any], comments_of: Callable[[int], Any], *more: Any, **given: Any
) -> list[WatchRow]:
    return state_watch.intake(repo, triaged(triage), code == 1, prs, comments_of, *more, **given)


def plans_rows(text: str, *more: Any, **given: Any) -> watch_plans.Plans:
    return watch_plans.plans_rows(intaken(text), *more, **given)


def plans_waiting(text: str, *more: Any, **given: Any) -> list[WatchRow]:
    return watch_plans.plans_waiting(intaken(text), *more, **given)


def feedback_rows(text: str, *more: Any, **given: Any) -> watch_feedback.Feedback:
    return watch_feedback.feedback_rows(intaken(text), *more, **given)


def direction_due_rows(
    text: str, repo: str, bot_login: str | None = None, read: watch_reads.Read = state_watch.output
) -> list[WatchRow]:
    proposed = functools.partial(watch_reads.proposed_titles, read, repo, bot_login)
    return watch_plans.direction_due_rows(intaken(text), repo, proposed)


def measure_rows(
    text: str, repo: str, bot_login: str | None, host: bool, read: watch_reads.Read = state_watch.output
) -> list[WatchRow]:
    proposed = functools.partial(watch_reads.proposed_titles, read, repo, bot_login)
    return watch_plans.measure_rows(intaken(text), repo, host, proposed)


def goals_row(text: str, repo: str) -> list[WatchRow]:
    return watch_plans.goals_row(intaken(text), repo)


def plans_open(text: str, *more: Any) -> list[WatchRow]:
    return watch_plans.plans_open(intaken(text), *more)


def plans_filed(text: str, *more: Any) -> list[WatchRow]:
    return watch_plans.plans_filed(intaken(text), *more)


def asked_issues(rows: list[WatchRow], triage: str) -> list[WatchRow]:
    return watch_issues.asked_issues(rows, triaged(triage))


def relayed_rows(rows: list[WatchRow], triage: str) -> list[WatchRow]:
    return watch_issues.relayed_rows(rows, triaged(triage))


def start_records(triage: str) -> Any:
    return watch_issues.start_records(triaged(triage))


def in_flight(triage: str) -> tuple[int, ...] | None:
    return watch_issues.in_flight(triaged(triage), room_of(triage))


def triage_directions(triage: str) -> frozenset[int]:
    return watch_questions.triage_directions(triaged(triage))


def spec_rows(
    repo: str, root: Path, branch: str, triage: str, read: watch_reads.Read = state_watch.output
) -> list[WatchRow]:
    return state_watch.spec_rows(repo, root, branch, triaged(triage), read)


# -- the chains ---------------------------------------------------------------------------------------


UPSTREAM_STATE = SKILLS / "github-issue-triage" / "scripts" / "upstream_state.py"


def fix_cli() -> str:
    """How a row's fix runs the CLI, the plugin's pinned release: no path into a checkout or install (#3921)"""
    return f"uvx shipmill=={plugin_version()}"


def chain_starts(repo: str, triage: str) -> list[str]:
    return watch_chains.chain_starts(repo, triaged(triage))


def chain_rows(
    repo: str,
    triage: str,
    bot_login: str | None = None,
    read: state_watch.ChainsRead = script_chains_show.read,
    stalled: bool = False,
) -> list[WatchRow]:
    return state_watch.chain_rows(repo, triaged(triage), bot_login, read, stalled)


def chain_unreadable_row(repo: str, starts: list[str], error: str) -> WatchRow:
    return watch_chains.chain_unreadable_row(repo, starts, error, fix_cli())


def chain_stalled_rows(rows: Sequence[ChainRow]) -> list[WatchRow]:
    return watch_chains.chain_stalled_rows(rows, fix_cli())


def tier_impact(
    w: Watch, rows: list[WatchRow], starts: Callable[[], list[str]], read: state_watch.ChainsRead
) -> list[WatchRow]:
    return state_watch.tier_impact(w.repo, w.asked.bot_login, rows, starts, read)


def chain_cycle_rows(repo: str, rows: Sequence[ChainRow]) -> list[WatchRow]:
    return watch_chains.chain_cycle_rows(repo, rows, fix_cli())


# -- the reads, their runner last as the tests give it --------------------------------------------------


def batched_comments(repo: str, numbers: Sequence[int], bot_login: str | None, read: watch_reads.Read) -> Any:
    return watch_reads.batched_comments(read, repo, numbers, bot_login)


def closing_issues(repo: str, numbers: Sequence[int], read: watch_reads.Read) -> dict[int, frozenset[int]]:
    return watch_reads.closing_issues(read, repo, numbers)


def direction_found(repo: str, read: watch_reads.Read) -> list[dict[str, Any]]:
    return watch_reads.direction_found(read, repo)


def direction_prs(repo: str, read: watch_reads.Read) -> list[dict[str, Any]]:
    return watch_reads.direction_prs(read, repo)


def direction_reopened(repo: str, number: int, read: watch_reads.Read) -> dt.datetime | None:
    return watch_reads.direction_reopened(read, repo, number)


def fetch_jobs(repo: str, run_id: int, execute: watch_reads.Answer = state_watch.answer) -> Any:
    return watch_reads.fetch_jobs(execute, state_watch.checked, repo, run_id)


def fetch_unfinished(repo: str, workflow: str, execute: watch_reads.Answer = state_watch.answer) -> Any:
    return watch_reads.fetch_unfinished(lambda cmd: state_watch.checked(cmd, execute(cmd)), repo, workflow)


def latest_release(execute: watch_reads.Read = state_watch.output) -> str:
    return watch_reads.latest_release(execute)


def listed_prs(
    repo: str, bot_login: str | None, trusted_only: bool, read: watch_reads.Read = state_watch.output
) -> list[dict[str, Any]]:
    return watch_reads.listed_prs(read, repo, bot_login, trusted_only)


def postmortem_texts(repo: str, branch: str, read: watch_reads.Read = state_watch.output) -> list[str]:
    return watch_reads.postmortem_texts(read, repo, branch)


def pr_comments(repo: str, number: int, bot_login: str | None, read: watch_reads.Read = state_watch.output) -> Any:
    return watch_reads.pr_comments(read, repo, number, bot_login)


def queued_since(repo: str, numbers: Sequence[int], label: str, read: watch_reads.Read = state_watch.output) -> Any:
    return watch_reads.queued_since(read, repo, numbers, label)


def read_opportunities(
    repo: str, numbers: Sequence[int], bot_login: str | None, read: watch_reads.Read = state_watch.output
) -> Any:
    return watch_reads.read_opportunities(read, repo, numbers, bot_login, added_by_person)


# -- the checkout and the host ------------------------------------------------------------------------


def direction_present(root: Path, branch: str) -> bool:
    return watch_checkout.direction_present(root, branch, gh_call.environ())


def gate_folder(root: Path, workdir: str | None, outside: Path | None = None) -> Path:
    return watch_checkout.gate_folder(root, workdir, outside, gh_call.environ())


def plugin_folders(root: Path, workdir: Path | None, outside: Path | None = None) -> tuple[list[Path], list[Path]]:
    return watch_checkout.plugin_folders(root, workdir, outside, gh_call.environ())


def project_folder(folder: Path) -> Path:
    return watch_checkout.project_folder(folder, gh_call.environ())


def repo_folders(folders: Sequence[Path], gates: Sequence[Path]) -> list[Path]:
    return watch_checkout.repo_folders(folders, gates, gh_call.environ())


def repo_worktrees(folder: Path) -> list[Path]:
    return watch_checkout.repo_worktrees(folder, gh_call.environ())


def dead_rows(label: str, log: str | None, log_path: str | None) -> list[WatchRow]:
    return watch_host.dead_rows(label, log, log_path, os.getuid())


def relaunch_fix(repo: str, job: dict[str, object], args: list[str]) -> str:
    return watch_host.relaunch_fix(repo, job, args, shipmill_cli())


def checkout_missing_rows(
    agents: Path, platform: str, uid: int, printed: Callable[[str], str | None]
) -> list[WatchRow]:
    return host_reads.checkout_missing_rows(agents, platform, uid, printed, shipmill_cli)


def idle_rows(
    path: Path, now: dt.datetime, idle_days: int = 0, *, reads: Mapping[int, Any] | None = None
) -> list[WatchRow]:
    return watch_waits.idle_rows(host_reads.hands_of(path), now, idle_days, reads or {})


def ended_subjects(path: Path) -> list[int]:
    return watch_waits.ended_subjects(host_reads.hands_of(path))


def retry_rows(path: Path, record: Path, now: dt.datetime) -> list[WatchRow]:
    hands = host_reads.hands_of(path) if path.is_file() else None
    return [] if hands is None else watch_waits.retry_rows(hands, host_reads.launch_record(record), now)


def no_github_rows(path: Path, record: Path) -> list[WatchRow]:
    return watch_waits.no_github_rows(host_reads.hands_of(path), host_reads.launch_record(record), path.parent)


# -- shipmill's own questions ---------------------------------------------------------------------------


def upgrade_rows(
    issues: list[Any],
    level: str,
    held: bool,
    comments_of: Callable[[int], Any],
    declined_of: Callable[[str], list[int]],
    repo: str,
    bot_login: str | None = None,
) -> watch_questions.Upgrades:
    return watch_questions.upgrade_rows(
        issues, level, held, comments_of, declined_of, repo, bot_login, waits_on_decision
    )


def direction_rows(*given: Any) -> watch_questions.Direction:
    asked = functools.partial(watch_questions.direction_rows, waits=waits_on_decision, is_question=direction_issue)
    return asked(*given)


def direction_numbers(found: list[dict[str, Any]], bot_login: str | None = None) -> frozenset[int]:
    return frozenset(
        int(issue["number"]) for issue in found if watch_questions.is_direction(issue, bot_login, direction_issue)
    )


def is_direction(issue: dict[str, Any], bot_login: str | None = None) -> bool:
    return watch_questions.is_direction(issue, bot_login, direction_issue)


# -- the release and its environments -------------------------------------------------------------------


def proposal_rows(issues: list[Issue], caller: str, held: bool, repo: str) -> list[WatchRow]:
    return watch_operate.proposal_rows(issues, caller, held, repo, release_marks.proposal)


def postmortem_rows(issues: list[Issue], label: str, texts: list[str], repo: str, now: dt.datetime) -> list[WatchRow]:
    return watch_operate.postmortem_rows(issues, label, texts, repo, now)


def milestone_rows(out: str) -> list[WatchRow]:
    return watch_release.milestone_rows(out)[0]


def bot_workflow(root: Path, given: Path | None = None) -> tuple[str, bool] | None:
    return state_watch.bot_workflow(root, config_of(root, given))


def bot_plan(w: Watch, branch: str, workflow: str, execute: Execute = state_watch.spawn) -> Any:
    return state_watch.bot_plan(w, branch, workflow, execute)


def triage_mode_row(text: str, declined: int | None = None, held: bool = False) -> WatchRow:
    with tempfile.TemporaryDirectory() as folder:
        w = configured(whole(text), Path(folder))
        assert w.config is not None
        return state_watch.triage_mode_row(w.config, declined, held)


def trends_rows(repo: str, root: Path, now: dt.datetime, *read: Any) -> list[WatchRow]:
    w = watch(root, now, repo)
    assert w.settings is not None and w.settings.trends is not None
    return state_watch.trends_rows(w, w.settings.trends, *read)
