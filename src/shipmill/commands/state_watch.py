"""`shipmill state watch` (spec 169, S-169-28 to S-169-30): what a repo's issue-to-release pipeline needs
now, a row per finding: the release lanes, the environments, the plans, the open issues and pull requests,
and this host's sessions, plugin and gate. `domain.gate.watch_row` holds a row and `domain.gate.watch_*`
the rules; this module reads the forge, the checkout and the host once each and gives the rules what they
say.

`run` is the command: the whole report, one tier or the sweep as the gate walks them (specs 046 and 103),
one host section (spec 044), or the gate's snapshot. `gate_read` is the gate's own read, in its process
(S-148-10), and `host_rows` one section's, for a caller in this process.

A read that has moved is called here and starts no process. Three commands of the pinned shipmill still run
as one: `shipmill plan`, `shipmill milestones` and `shipmill product check`. A read that fails raises, so a
report is whole or refused."""

import argparse
import contextlib
import datetime as dt
import functools
import io
import json
import os
import shutil
import subprocess
import sys
import traceback
from collections.abc import Callable, Iterator, Mapping, Sequence
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

from shipmill import ops, policy
from shipmill.commands import arguments
from shipmill.commands.script_base__red import Read as ReadBase
from shipmill.commands.script_base__red import read as read_base
from shipmill.commands.script_chains_show import Chain
from shipmill.commands.script_chains_show import read as read_chain
from shipmill.commands.script_precheck import read as prechecked
from shipmill.commands.script_trends import Trends
from shipmill.commands.script_trends import read as read_trends
from shipmill.commands.state_intake import Asked as IntakeAsked
from shipmill.commands.state_intake import Intake
from shipmill.commands.state_intake import read as read_intake
from shipmill.commands.state_triage import Asked as TriageAsked
from shipmill.commands.state_triage import Triage
from shipmill.commands.state_triage import read as read_triage
from shipmill.commands.state_upstream import UpstreamReports
from shipmill.commands.state_upstream import read as read_upstream
from shipmill.commands.window import NoWindow
from shipmill.commands.window import read as read_window
from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate import (
    spec_format,
    watch_chains,
    watch_expedite,
    watch_facts,
    watch_feedback,
    watch_host,
    watch_issues,
    watch_landing,
    watch_operate,
    watch_plans,
    watch_plugin,
    watch_questions,
    watch_release,
    watch_tiers,
    watch_upstream,
    watch_waits,
)
from shipmill.domain.gate.kept_report import GOALS_PART, KeptGoals
from shipmill.domain.gate.merge_verdict import GateError
from shipmill.domain.gate.precheck import KeptRead, kept_reads
from shipmill.domain.gate.start_record import parse_start
from shipmill.domain.gate.watch_facts import Issue, Known, Run, Tag, WatchRefused
from shipmill.domain.gate.watch_feedback import Feedback
from shipmill.domain.gate.watch_landing import Comments, HoldStates, Queue, Unreviewed, Window, none_unreviewed
from shipmill.domain.gate.watch_operate import Current, Deployment, Status
from shipmill.domain.gate.watch_plans import IntakeShown, Plans
from shipmill.domain.gate.watch_plugin import PathCli
from shipmill.domain.gate.watch_questions import DIRECTION, UPGRADE_LABEL, Direction, Upgrades
from shipmill.domain.gate.watch_release import PlanFailed, pypi_wait_row
from shipmill.domain.gate.watch_row import (
    EXPEDITABLE,
    IN_PROGRESS_ISSUES,
    ISSUES,
    PLUGIN_SHADOWING,
    GateRead,
    GateReadFailed,
    WatchRow,
    made,
)
from shipmill.domain.gate.watch_snapshot import SNAPSHOT_FRESH, SNAPSHOT_KEYS, Snapshot, snapshot_row
from shipmill.domain.gate.watch_tiers import TIERS, BaseReading, Due, LandedReads, LandSteps
from shipmill.domain.gate.watch_waits import Subject
from shipmill.domain.grammar import RepoName
from shipmill.domain.items import item_rules, item_text
from shipmill.domain.items.answers import Maintainers, answerers
from shipmill.domain.items.chain import ChainScope
from shipmill.domain.items.item import ItemFacts
from shipmill.domain.items.label import HOLD as HOLD_LABEL
from shipmill.domain.items.triage_patch import PATCH_KEYS
from shipmill.domain.items.triage_shown import TriageRow
from shipmill.domain.items.triage_text import added_by_person, direction_issue, waits_on_decision
from shipmill.domain.measures import drift
from shipmill.domain.reference import ItemRef
from shipmill.domain.release.release_marks import incident as incident_pair
from shipmill.domain.release.release_marks import proposal as proposal_pair
from shipmill.domain.release.version import Version
from shipmill.forge import gh_call, item_facts, permission, watch_reads
from shipmill.forge.gate_files import added_specs
from shipmill.forge.gate_gh import EXECUTE, Execute
from shipmill.forge.gate_pulls import author_of, docs_only, fetch, listed_messages, pull_commits, reviews_of
from shipmill.forge.pinned_cli import no_version, pinned, unserved
from shipmill.forge.precheck import gh_transport
from shipmill.forge.repo_gh import RepoGh
from shipmill.forge.watch_reads import DeploymentsForbidden, shown_command
from shipmill.host import checkout, launchd, plugin_pin, watch_checkout
from shipmill.host.child import child_failure
from shipmill.host.merge_base import Bases
from shipmill.host.origin_head import state_folder
from shipmill.host.same_change import pull_base, same_change
from shipmill.host.skills import skills_dir
from shipmill.host.thread_output import Pool, captured
from shipmill.ops import gate_review as review_rules
from shipmill.policy import role_table
from shipmill.policy.autonomy import AGENT_STAGES, Autonomy, EnvironmentName, Hold, Stage, StageKind
from shipmill.policy.environments import Environment, deployed_from
from shipmill.policy.release import Mode
from shipmill.policy.settings import Settings
from shipmill.policy.table import CONFIG_PATH, raw
from shipmill.policy.trends import TrendsConfig
from shipmill.policy.triage_settings import TriageSettings
from shipmill.store import watch_host as host_reads
from shipmill.store.gate_records import HANDED, TICK
from shipmill.store.kept_report import save_goals

NAME = "state watch"
HELP = "what a repo's issue-to-release pipeline needs now, a row per finding"

CALLER = "watch_state.py"  # S-155-2: the caller its gh calls' ledger lines name
SKILLS = skills_dir()

RETRY_HOURS = 24  # [agents] retry_hours' default, for a repo without [agents]
PATCHED_TIER = 6  # the tier whose read --patch makes
PATCH_DRIFT = "tier 6 patch drift: "  # the triage read's note of a patched reading a full read differs from
# spec 044: the host's rows `shipmill factory` reads, a section at a time, so one check's
# failure leaves the others: the live sessions, and the shipmill installs and skill copies
HOST_SECTIONS = ("sessions", "shipmill", "plugin")
GOALS_READ = "goals"  # #3920: Watch.whole's part of the goals' report

type Spawn = Callable[[list[str], Path | None, dict[str, str] | None], subprocess.CompletedProcess[str]]
"""A child process's run, in a folder and with an environment"""

type Words = Callable[[list[str]], subprocess.CompletedProcess[str]]
"""A script's main run in this process on its words"""

type ChainsRead = Callable[[ChainScope], Chain]
"""`script chains show`'s read"""


# -- the commands the watch runs ----------------------------------------------------------------


class PypiWait(Exception):
    """The pinned shipmill isn't on PyPI as uv sees it, even with its index refreshed (#597)"""

    def __init__(self, version: str) -> None:
        super().__init__(version)
        self.version = version


def spawn(
    cmd: list[str], cwd: Path | None = None, env: dict[str, str] | None = None
) -> subprocess.CompletedProcess[str]:
    """A child run once; it runs its own gh calls through gh_call. Without an env of its own it gets the
    place's, the gate's read token in an in-process read (S-148-12)"""
    given = gh_call.placed(env)
    return subprocess.run(
        cmd,
        cwd=gh_call.placed_cwd(cwd),
        env=None if given is None else dict(given),
        capture_output=True,
        text=True,
        check=False,
    )


def answer(cmd: list[str]) -> subprocess.CompletedProcess[str]:
    """A command's whole answer, a failed one's too"""
    return gh_call.run(cmd, caller=gh_call.script_caller(CALLER))


def output(cmd: list[str], cwd: Path | None = None, env: dict[str, str] | None = None) -> str:
    """A command's output; a failed one stops the watch"""
    return checked(cmd, gh_call.run(cmd, cwd, env, caller=gh_call.script_caller(CALLER, env)))


def checked(cmd: Sequence[str], proc: subprocess.CompletedProcess[str]) -> str:
    """The command's output from its answer; a failed command stops the watch"""
    if proc.returncode != 0:
        raise WatchRefused(f"{shown_command(cmd)}: {child_failure(proc)}")
    return proc.stdout


def on_path(name: str) -> str | None:
    """shutil.which on the PATH a command started now gets (gh_call.environ: the place's, else
    this process's)"""
    return shutil.which(name, path=gh_call.environ().get("PATH"))


def plugin_version() -> str:
    """The release the plugin pins (host.plugin_pin), its refusal as the watch's"""
    try:
        return plugin_pin.plugin_version()
    except ShipmillError as refused:
        raise WatchRefused(str(refused)) from None


def shipmill_cli(tool: str | None = None) -> list[str]:
    """How the watch runs the CLI: the release the plugin pins, from PyPI (spec 031), or --tool's"""
    return ["uvx", f"shipmill=={plugin_version()}"] if tool is None else ["uvx", "--from", tool, "shipmill"]


def fix_cli() -> str:
    """The CLI a row's fix names for a person to run, `uvx shipmill==<the plugin's version>`: the same text
    from any checkout or install, so a kept report's fix never names a path that is gone (#3921)"""
    return " ".join(shipmill_cli())


def pinned_run(cmd: list[str], execute: watch_reads.Answer = answer) -> str:
    """The pinned CLI's output; PyPI's wait, retried, raises PypiWait; any other failure
    stops the watch"""
    proc = pinned(cmd, execute)
    version = unserved(cmd, proc)
    if version is not None:
        raise PypiWait(version)
    return checked(cmd, proc)


def reason(exc: ShipmillError) -> str:
    """A moved read's refusal in one line: its message, and its fix"""
    return f"{exc}; {exc.fix}" if exc.fix else str(exc)


# -- what one run reads with ----------------------------------------------------------------------


@dataclass(frozen=True)
class Asked:
    """What one watch is asked: the repo, whose texts it trusts, and which rows it reads. role holds the
    --role flags as given, which the gate's snapshot is compared by"""

    repo: str
    releases: int = 3
    grace: int = 20
    tool: str | None = None
    incident_label: str | None = None
    bot_login: str | None = None
    trusted_only: bool = False
    host: str | None = None
    host_wide: bool = False
    no_host: bool = False
    no_trends: bool = False
    role: tuple[str, ...] = ()
    tier: int | None = None
    sweep: bool = False
    known: Path | None = None
    snapshot: Path | None = None
    patch: Path | None = None
    fetched: str | None = None
    config: Path | None = None

    @functools.cached_property
    def roles(self) -> item_rules.Roles | None:
        return role_table.parsed(list(self.role)) if self.role else None

    @property
    def maintainers(self) -> frozenset[str]:
        """The maintainer's users the --role flags give, whose relayed veto counts (D-103)"""
        return item_rules.maintainers_of(self.roles)

    @property
    def answerers(self) -> Maintainers:
        """Whose relayed answer or veto counts; None where no login is known (`answers.answerers`)"""
        return answerers(self.maintainers)

    def flags(self) -> list[str]:
        """The flags a row depends on, in the order the gate's StateRead.flags() writes them:
        each --role, then --trusted-only, then --bot-login (D-16)"""
        roles = [item for role in self.role for item in ("--role", role)]
        trusted = ["--trusted-only"] if self.trusted_only else []
        bot = [] if self.bot_login is None else ["--bot-login", self.bot_login]
        return roles + trusted + bot


@dataclass(frozen=True)
class Config:
    """The config one run reads, once and strictly: its settings, and its [agents] table as the file sets
    it, whose keys the TRIAGE_MODE row shows; None without the table"""

    path: Path
    settings: Settings
    agents: Mapping[str, object] | None

    @property
    def home(self) -> str | None:
        """[product] home, the product's home repo; None in a repo of its own and in the home repo"""
        return None if self.settings.product is None else self.settings.product.home

    @property
    def coordinates(self) -> bool:
        """Whether [product] repos makes this the home repo, whose gate routes the upstream reports"""
        return self.settings.product is not None and bool(self.settings.product.repos)


def config_of(root: Path, given: Path | None = None) -> Config | None:
    """The config committed at origin/HEAD, None without one; or given, --config: the copy the gate read
    once at the branch its tick has current (#2502), refused when it is no file. A key no parser declares,
    a bad value or an unmet `requires` is refused, naming the key and the fix (D-224)"""
    if given is None:
        where = f"{CONFIG_PATH} at {checkout.ORIGIN_HEAD}"
        text = checkout.text_at(root)
        if text is None:
            return None
        return Config(root / CONFIG_PATH, policy.load(text, where), raw(text, where).get("agents"))
    path, where = given.absolute(), f"--config {given}"
    if not path.is_file():
        raise WatchRefused(f"{where}: no such file")
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise WatchRefused(f"{where}: {exc}") from None
    return Config(path, policy.load(text, where), raw(text, where).get("agents"))


@dataclass(frozen=True)
class Watch:
    """What every read of one run shares: what it was asked, the checkout, the one time every row and check
    reads, the config, what the gate's change check read (--known), the home folder the host's rows read,
    and the notes the report prints beside its rows"""

    asked: Asked
    root: Path
    now: dt.datetime
    config: Config | None = None
    known: Known | None = None
    home: Path | None = None
    notes: list[str] = field(default_factory=list)
    # #3920: the parts the run read whole, which it keeps for `status`: GOALS_READ once the goals' report is read
    whole: set[str] = field(default_factory=set)

    @property
    def repo(self) -> str:
        return self.asked.repo

    @property
    def settings(self) -> Settings | None:
        return None if self.config is None else self.config.settings

    @property
    def grace(self) -> dt.timedelta:
        return dt.timedelta(minutes=self.asked.grace)

    @property
    def agents(self) -> bool:
        """Whether the config has [agents], so a gate runs for the repo"""
        return self.settings is not None and self.settings.agents is not None

    @property
    def planned(self) -> bool:
        """Whether the checkout has docs/product.md: a goal's plan needs goals (spec 028)"""
        return (self.root / DIRECTION).is_file()

    @property
    def incident_label(self) -> str:
        """--incident-label, else the config's"""
        assert self.settings is not None  # its callers have a config
        return self.asked.incident_label or self.settings.operate.incident_label

    @property
    def wip(self) -> int | None:
        """[agents] wip, the limit no-work plans wait under"""
        return None if self.settings is None or self.settings.agents is None else self.settings.agents.wip

    @property
    def upgrade_level(self) -> Autonomy:
        return Autonomy.OBSERVE if self.settings is None else self.settings.autonomy.upgrade

    @property
    def revert_level(self) -> Autonomy:
        return Autonomy.OBSERVE if self.settings is None else self.settings.autonomy.revert

    def land_level(self, held: bool) -> Autonomy | None:
        """The effective [autonomy] land level, None without [agents]: no gate lands anything"""
        if self.settings is None or self.settings.agents is None:
            return None
        return self.settings.autonomy.effective(Stage(StageKind.LAND), hold_of(held))

    def landing_branch(self, default: str) -> str:
        """The branch releases land on, which the fetch, the plan and every read at origin/<branch>
        use: the config's top-level branch, else default, GitHub's default branch (#694)"""
        set_branch = None if self.settings is None else self.settings.set_branch
        return default if set_branch is None else set_branch


def hold_of(held: bool) -> Hold:
    return Hold((HOLD_LABEL,) if held else ())


# -- the reads bound to the commands above ----------------------------------------------------------

fetch_runs = functools.partial(watch_reads.fetch_runs, output)
fetch_tag_runs = functools.partial(watch_reads.fetch_tag_runs, output)
fetch_issues = functools.partial(watch_reads.fetch_issues, output)
fetch_incidents = functools.partial(watch_reads.fetch_incidents, output)
work_branches = functools.partial(watch_reads.work_branches, output)
version_tags = functools.partial(watch_reads.version_tags, output)
fetch_landing = functools.partial(watch_reads.fetch_landing, output)
fetch_statuses = functools.partial(watch_reads.fetch_statuses, answer, checked)
fetch_deployments = functools.partial(watch_reads.fetch_deployments, answer, checked)
held_on_states = functools.partial(watch_reads.held_on_states, answer)


def default_branch(repo: str, known: Known | None) -> str:
    """GitHub's default branch: the change check's, else read"""
    return known.default_branch if known is not None else watch_reads.default_branch(output, repo)


def known_runs(known: Known | None, workflow: str, repo: str) -> list[Run]:
    """The workflow's ten newest runs, newest first, from the change check's runs; read with
    gh run list without them, or when none of the newest runs the gate read is the workflow's"""
    found = [] if known is None else [r for name, r in known.runs if name == workflow]
    return sorted(found, key=lambda r: r.created, reverse=True)[:10] if found else fetch_runs(repo, workflow)


def incident_rows(
    issues: list[Issue], label: str, now: dt.datetime, repo: str, read: watch_tiers.Reading
) -> list[WatchRow]:
    """watch_tiers.incident_rows, an incident's pair read as shipmill operate reads it, and who holds it as read
    says (incident_reading)"""
    return watch_tiers.incident_rows(issues, label, now, repo, lambda body: incident_pair(body) is not None, read)


def incident_reading(w: Watch, label: str) -> watch_tiers.Reading:
    """The triage read's gate over an incident, as the rules this run's flags and config set read it (#4033): the
    --bot-login, --trusted-only, whether the config names an App whose login isn't known here, and the --role
    flags, whose answer counts; the same Setup `state triage`, `items show` and `status` take (#3505)"""
    setup = TriageSettings.of(w.settings).setup(
        w.repo, w.asked.bot_login, w.asked.roles, trusted_only=w.asked.trusted_only, standing=False
    )
    return watch_tiers.gate_reading(lambda issue: incident_facts(issue, w.repo, w.asked.bot_login), setup, label)


def incident_facts(issue: Issue, repo: str, bot_login: str | None) -> ItemFacts:
    """An incident's facts from the node its read gave (item_facts.issue_facts): who wrote it, its labels, body and
    thread. Its timeline, which no rule of who holds it reads, isn't asked, so it reads as none. A read that gave no
    node is refused, never read as a trusted author's"""
    if issue.node is None:
        raise WatchRefused(f"{repo}#{issue.number}: its read gave no author, body or comments to read who holds it")
    owner, _, name = repo.partition("/")
    return item_facts.issue_facts({"timelineItems": {"nodes": []}, **issue.node}, (owner, name), bot_login)


def on_pypi(path: str) -> bool:
    return watch_reads.pypi_json(path) is not None


# -- the release lanes --------------------------------------------------------------------------


def bot_workflow(root: Path, config: Config | None) -> tuple[str, bool] | None:
    """The bot's workflow file and whether it is a shipmill bot, or None without a bot: no
    config, or one with releases off (mode = "off") and no release workflow, which an
    agents-only repo is (#852). A release workflow that exists is read whatever the mode"""
    if config is None:
        return None
    return watch_checkout.called_bot(root, config.path, lambda: config.settings.mode is Mode.OFF)


# The lines the plan prints under its error line: its fix, who's next, what it wrote (#3889)
PLAN_TOLD = ("shipmill: fix: ", "shipmill: next: ", "shipmill: written: ")


def planner_error(stderr: str) -> str | None:
    """The planner's own error from a failed plan's stderr, or None when the failure isn't its own:
    its last `shipmill: ` line, followed by nothing but its fix, next and written lines, so uvx's
    output after it is no planner error. A fix under it follows it, `<error>; fix: <fix>`, its
    lines joined by `; ` (#3889)"""
    lines = [line.strip() for line in stderr.splitlines() if line.strip()]
    tail = 0
    while tail < len(lines) and lines[len(lines) - 1 - tail].startswith(PLAN_TOLD):
        tail += 1
    if tail == len(lines) or not lines[-1 - tail].startswith("shipmill: "):
        return None
    fix = [line.removeprefix(PLAN_TOLD[0]) for line in lines[len(lines) - tail :] if line.startswith(PLAN_TOLD[0])]
    error = lines[-1 - tail]
    return f"{error}; fix: {'; '.join(fix)}" if fix else error


def planned_release(w: Watch, branch: str, execute: Spawn = spawn) -> Due | None:
    """What the shipmill planner would release now on the landing branch, or None. The plan's
    own failure (its `shipmill: ` error line) raises PlanFailed (#276); a failed worktree add
    or remove, any other failure (uvx unable to fetch the tool, say), or a plan that prints no
    JSON stops the watch as any failed command does. A pinned shipmill PyPI doesn't serve yet,
    retried with uv's index refreshed, raises PypiWait (#597)"""
    shipmill = shipmill_cli(w.asked.tool)  # before the worktree: a broken plugin.json leaves none behind
    work = w.root / "tmp" / f"ship-watch-{os.getpid()}"
    add = ["git", "worktree", "add", "-q", "--detach", str(work), f"origin/{branch}"]
    checked(add, execute(add, w.root, None))
    plan = [*shipmill, "plan", "--event", "schedule", "--dry-run"]
    try:
        env = {**gh_call.environ(), "GITHUB_REPOSITORY": w.repo}
        proc = pinned(plan, lambda cmd: execute(cmd, work, env))
    finally:
        remove = ["git", "worktree", "remove", "--force", str(work)]
        checked(remove, execute(remove, w.root, None))
    version = unserved(plan, proc)
    if version is not None:
        raise PypiWait(version)
    if proc.returncode != 0:
        error = planner_error(proc.stderr)
        if error is not None:
            raise PlanFailed(error)
    out = checked(shipmill, proc)
    try:
        decision = json.loads(out)
    except json.JSONDecodeError as exc:
        raise WatchRefused(f"shipmill plan printed no JSON: {exc}") from None
    if decision["action"] != "release" or w.settings is None or w.settings.mode is not Mode.RELEASE:
        return None
    lane = decision.get("lane")
    if not isinstance(lane, str) or not lane:
        raise WatchRefused(f"shipmill plan decided a release but named no lane: {out[:200]!r}")
    return Due(str(decision["reason"]), lane)


def bot_plan(w: Watch, branch: str, workflow: str, execute: Spawn = spawn) -> tuple[Due | None, list[WatchRow]]:
    """The planned release, or the plan's failure as a row read as no release due, so the
    watch goes on to the issues and pull requests (#276); PyPI's wait for the pinned shipmill is
    its PYPI_WAIT row, read the same way (#597)"""
    try:
        return planned_release(w, branch, execute), []
    except PlanFailed as failed:
        cli = shipmill_cli(w.asked.tool)
        return None, [watch_release.plan_failed_row(failed, workflow, w.root, branch, cli)]
    except PypiWait as wait:
        return None, [pypi_wait_row(wait.version, "the release plan")]


def milestones(w: Watch, execute: watch_reads.Read = pinned_run) -> list[WatchRow]:
    """Spec 022's milestone rows of the checkout's repository, from `shipmill milestones`, run
    only when a lane of its config sets milestone = true; none and nothing run otherwise. The
    PYPI_WAIT row stands in their place while PyPI doesn't serve the pinned shipmill (#597)"""
    if w.settings is None or not any(rule.milestone for rule in w.settings.lanes.values()):
        return []
    try:
        out = execute([*shipmill_cli(w.asked.tool), "--repo", str(w.root), "milestones", "--json"])
    except PypiWait as wait:
        return [pypi_wait_row(wait.version, "milestones")]
    rows, warning = watch_release.milestone_rows(out)
    w.notes.extend([] if warning is None else [f"warning: {warning}"])
    return rows


def base_red_rows(
    repo: str, branch: str, bot_login: str | None, level: str, read: ReadBase = read_base
) -> list[WatchRow]:
    """The BASE_RED row of `script base-red`'s reading of the default branch (spec 079); one that fails
    stops the watch, like any other read, and it writes nothing"""
    try:
        found = read(repo, branch, bot_login, watch_tiers.BASE_LIMIT)
    except ShipmillError as exc:
        raise WatchRefused(f"script base-red failed: {reason(exc)}") from None
    pending = tuple(one.url for one in found.pending)
    merges = tuple((one.sha, one.pull) for one in found.candidates)
    reading = BaseReading(found.state, branch, found.sha, pending, found.rerun, merges, found.repair, found.asked)
    row = watch_tiers.base_row(reading, level, repo)
    return [] if row is None else [row]


def published_rows(
    w: Watch, limit: int, tags: Sequence[Tag] | None = None, runs_on: Callable[[str], list[Run]] | None = None
) -> list[WatchRow]:
    """Whether each of the newest version tags, limit of them, is on PyPI; tags, the checkout's version tags
    when read already, and runs_on, the runs on a tag, a NOT_PUBLISHED row's read"""
    tags = (version_tags(w.root) if tags is None else tags)[:limit]
    runs_on = runs_on or tag_runs(w.repo)
    package = watch_checkout.package_name(w.root)
    project = None if package is None or not tags else watch_reads.pypi_json(package)
    registered = package if project is not None else None
    first = None if registered is None else watch_tiers.first_upload(project, registered)
    return [
        watch_tiers.publish_row(
            tag,
            registered,
            None if registered is None else on_pypi(f"{registered}/{tag.name[1:]}"),
            w.now,
            w.grace,
            first,
            repo=w.repo,
            runs_on=runs_on,
        )
        for tag in tags
    ]


def tag_runs(repo: str) -> Callable[[str], list[Run]]:
    """The runs on a tag, each tag's read once however many rows ask for it: a NOT_PUBLISHED row's fix and a
    landed release run's (#2393) share it"""
    return functools.cache(lambda name: fetch_tag_runs(repo, name))


def land_steps(settings: Settings | None, tag: str) -> LandSteps | None:
    """What land publishes for tag, from the rules of the lanes the policy enables that cut it and their
    [environments] deploys (#2393); a stable version's stable lane and hotfix, when both are enabled, give
    each workflow and deploy once, in their order"""
    if settings is None:
        return None
    lanes = [lane for lane in watch_tiers.tag_lanes(tag) if lane in settings.lanes]
    if not lanes:
        return None
    rules = [settings.lanes[lane] for lane in lanes]
    version = Version.of_tag(tag)
    title = settings.release_title.format(name=settings.name, version=version)
    release = (title, not version.is_stable) if any(rule.github_release for rule in rules) else None
    dispatch = tuple(dict.fromkeys(name for rule in rules for name in rule.dispatch))
    after = tuple(dict.fromkeys(name for rule in rules for name in rule.after_publish))
    envs = (env for lane in lanes for env in deployed_from(settings.environments, lane))
    deploys = tuple(dict.fromkeys((env.name, env.workflow) for env in envs))
    return LandSteps(settings.branch, release, dispatch, after, deploys)


def landed_reads(
    w: Watch, tags: Sequence[Tag], published: Sequence[WatchRow], runs_on: Callable[[str], list[Run]]
) -> LandedReads:
    """What a failed release run whose version tag landed takes its fix from (#2393): the version tags and
    publish rows read already, and its jobs and the tag's GitHub release, read only for such a run"""
    return LandedReads(
        tags,
        {row.subject: row for row in published},
        lambda number: watch_reads.fetch_jobs(answer, checked, w.repo, number),
        lambda tag: watch_reads.release_exists(answer, checked, w.repo, tag),
        runs_on,
        lambda tag: land_steps(w.settings, tag),
    )


# -- class of service (spec 070) ------------------------------------------------------------------


def service_rows(repo: str, bot_login: str | None, now: dt.datetime) -> list[WatchRow]:
    """The class rows of the open accepted opportunities; the label events, milestones, and
    sub-issues are read only for those carrying a class label"""
    labels = ("--label", watch_expedite.OPPORTUNITY_LABEL, "--label", watch_expedite.PLANNED_LABEL)
    numbers = watch_expedite.classed(fetch_issues(repo, *labels))
    if not numbers:
        return []
    return watch_expedite.class_rows(
        watch_reads.read_opportunities(output, repo, numbers, bot_login, added_by_person), now
    )


def expedite_issues(repo: str, bot_login: str | None) -> frozenset[int]:
    """S-070-3: the issues of the expedite outcomes, each open accepted opportunity of class
    expedite (Opportunity.service) and its sub-issues. One gh issue list of the open accepted
    opportunities labelled expedite, and only with one, read_opportunities' one GraphQL read"""
    labels = (watch_expedite.OPPORTUNITY_LABEL, watch_expedite.PLANNED_LABEL, watch_expedite.EXPEDITE_LABEL)
    numbers = watch_expedite.classed(fetch_issues(repo, *(word for label in labels for word in ("--label", label))))
    if not numbers:
        return frozenset()
    found = watch_reads.read_opportunities(output, repo, numbers, bot_login, added_by_person)
    return frozenset(n for o in found if o.service == watch_expedite.EXPEDITE for n in (o.number, *o.outcome))


def tier_expedite(w: Watch, rows: list[WatchRow], read: watch_reads.Read = output) -> list[WatchRow]:
    """A tier 3 or 6 read's rows with S-070-3's expedite rows marked, for a config with [agents]
    (spec 070's classes need one); the closing issues are read only with an expedite outcome
    and a pull request row"""
    if not w.agents:
        return rows
    if not any(r.state in EXPEDITABLE and watch_expedite.listed_numbers(r) is not None for r in rows):
        return rows  # no row an expedite outcome could be in: nothing more is read
    issues = expedite_issues(w.repo, w.asked.bot_login)
    if not issues:
        return rows
    named = [watch_expedite.listed_numbers(r) for r in rows if r.state in watch_expedite.BY_PULL]
    pulls = [n for found in named if found is not None for n in found[1]]
    closing = watch_reads.closing_issues(read, w.repo, pulls) if pulls else {}
    return watch_expedite.expedite_marked(rows, issues, closing)


# -- the environments (spec 007) ------------------------------------------------------------------


@dataclass(frozen=True)
class Promoted:
    """An environment as its promotion is read, with its [autonomy] deploy level"""

    name: str
    source: str | None
    bake_minutes: int
    deploy: str


def promoted(settings: Settings, env: Environment) -> Promoted:
    level = settings.autonomy.configured(Stage.deploy(EnvironmentName(env.name)))
    return Promoted(env.name, env.source, env.bake_minutes, level)


def operations_rows(w: Watch, settings: Settings, held: bool) -> list[WatchRow]:
    """The rows of `shipmill operate`: its failed runs, each environment's health, the proposals, a
    promotion no run of it will start, and the open incidents"""
    envs = [promoted(settings, env) for env in settings.environments.values()]
    caller = watch_checkout.operate_caller(w.root)
    runs = fetch_runs(w.repo, caller[0]) if caller else []
    rows = watch_tiers.operate_rows(runs, caller[0], w.repo) if caller else []

    def statuses_of(deployment: int) -> list[Status]:
        return fetch_statuses(w.repo, deployment)

    deployments: dict[str, list[Deployment]] = {}
    current: dict[str, Current | None] = {}
    unread: list[str] = []  # #973: the environments whose deployments GitHub refused the App
    for env in envs:
        try:
            found = fetch_deployments(w.repo, env.name)
            current[env.name] = watch_operate.current_deployment(found, statuses_of)
            deployments[env.name] = found
        except DeploymentsForbidden:
            unread.append(env.name)
    if unread:
        rows.append(watch_operate.deployments_forbidden_row(w.repo, unread))
    for env in envs:
        row = watch_operate.unhealthy_row(env.name, current[env.name], w.now) if env.name in current else None
        rows += [] if row is None else [row]
    issues = fetch_issues(w.repo, "--label", watch_operate.PROPOSAL_LABEL)
    named = caller[0] if caller else "operate.yml"
    proposals = watch_operate.proposal_rows(issues, named, held, w.repo, proposal_pair, w.asked.bot_login)
    rows += proposals
    idle = watch_operate.operate_idle(caller, runs, w.now)
    command, fix = watch_operate.operate_start(caller, w.repo, w.root)
    proposed = {r.subject for r in proposals}
    for env in envs:
        if env.name in proposed or env.source is None or env.name in unread or env.source in unread:
            continue
        source, on, tried = current.get(env.source), current[env.name], deployments[env.name]
        row = watch_operate.unpromoted_row(env, source, on, tried, idle, held, command, w.now, fix)
        rows += [] if row is None else [row]
    label = w.incident_label
    return rows + incident_rows(fetch_incidents(w.repo, label), label, w.now, w.repo, incident_reading(w, label))


# -- shipmill's own questions: an upgrade, the direction ---------------------------------------------


def upgrade_rows(w: Watch, held: bool) -> Upgrades:
    """The open shipmill-upgrade issues (spec 014), a waiting question told by the triage read's rule"""
    return watch_questions.upgrade_rows(
        fetch_issues(w.repo, "--label", UPGRADE_LABEL),
        w.upgrade_level,
        held,
        lambda n: watch_reads.pr_comments(output, w.repo, n, w.asked.bot_login),
        lambda name: watch_reads.declined_prs(output, w.repo, name),
        w.repo,
        w.asked.bot_login,
        functools.partial(waits_on_decision, maintainers=w.asked.answerers),
        w.asked.answerers,
    )


def direction_check_command(root: Path, branch: str, tool: str | None) -> list[str]:
    """`shipmill product check` at origin/<branch>, the pinned CLI or --tool's (spec 034), with
    --local: a component's own docs/product.md only, never its product home's (spec 071, #1408)"""
    return [*shipmill_cli(tool), "--repo", str(root), "product", "check", "--ref", f"origin/{branch}", "--local"]


def direction_problems(root: Path, branch: str, tool: str | None, execute: Spawn = spawn) -> list[str]:
    """The problems `shipmill product check --ref origin/<branch> --local` names in its JSON; none
    for a well-formed direction (exit 0). An exit 1 whose answer names none, a crash's included, or
    any other exit, stops the watch, never read as a direction; PyPI's wait for the pinned CLI
    raises PypiWait (#597)"""
    cmd = direction_check_command(root, branch, tool)
    proc = pinned(cmd, lambda c: execute(c, root, None))
    version = unserved(cmd, proc)
    if version is not None:
        raise PypiWait(version)
    if proc.returncode == 0:
        return []
    problems = broken_rules(proc.stdout) if proc.returncode == 1 else []
    if problems:
        return problems
    raise WatchRefused(f"{' '.join(cmd)}: exit {proc.returncode}: {child_failure(proc) or proc.stdout.strip()}")


def broken_rules(printed: str) -> list[str]:
    """The problems of the check's answer; none for a refusal, a crash, or what is no answer of it"""
    try:
        answer = json.loads(printed)
    except ValueError:
        return []
    if not isinstance(answer, dict) or answer.get("ok") is not True:
        return []
    problems = answer.get("problems")
    return [str(problem) for problem in problems] if isinstance(problems, list) else []


def direction_state(w: Watch, branch: str, execute: Spawn = spawn, read: watch_reads.Read = output) -> Direction:
    """The direction's rows for a repo whose config has [agents], after the fetch of the landing branch;
    nothing at all is read without it (spec 034). PyPI's wait for the pinned CLI is its PYPI_WAIT row,
    the direction unread (#597)"""
    if not w.agents:
        return Direction([])
    present = watch_checkout.direction_present(w.root, branch, gh_call.environ())
    try:
        return watch_questions.direction_rows(
            w.repo,
            branch,
            present,
            lambda: direction_problems(w.root, branch, w.asked.tool, execute),
            lambda: watch_reads.direction_found(read, w.repo),
            lambda: watch_reads.direction_prs(read, w.repo),
            lambda n: watch_reads.pr_comments(read, w.repo, n, w.asked.bot_login),
            w.asked.bot_login,
            lambda n: watch_reads.direction_reopened(read, w.repo, n),
            functools.partial(waits_on_decision, maintainers=w.asked.answerers),
            direction_issue,
            w.asked.answerers,
        )
    except PypiWait as wait:
        return Direction([pypi_wait_row(wait.version, "the direction")])


def triage_mode_row(config: Config, declined: int | None = None, held: bool = False) -> WatchRow:
    """The agent stages' effective levels under the hold (held), each with its source as
    `shipmill autonomy` reads it (spec 040), then the config's other [agents] keys as the
    config sets them, less the prompt, whose words are not the levels; declined is the direction
    issue whose close declined the direction (spec 034), said last"""
    if config.agents is None:
        return made("TRIAGE_MODE", "[agents]", "no [agents]: no gate session runs for this repo")
    levels = config.settings.autonomy.levels(hold_of(held))
    said = [", ".join(f"{s.stage} {s.effective} ({s.source})" for s in levels if s.stage in set(AGENT_STAGES))]
    keys = {k: json.dumps(v) if isinstance(v, str | bool) else str(v) for k, v in config.agents.items()}
    said += [f"{k} = {keys[k]}" for k in sorted(keys) if k != "prompt"]
    said += [] if declined is None else [f"no direction: declined in #{declined}"]
    return made("TRIAGE_MODE", "[agents]", "; ".join(said))


# -- the land window (spec 056) -------------------------------------------------------------------

type WindowRead = Callable[[Path, str, dt.datetime], Window | None]
"""The land window at the branch, None without one"""


def window_read(root: Path, branch: str, now: dt.datetime) -> Window | None:
    """`shipmill window` at the branch, read in this process with the place's environment, the gate's
    read token in its tick (S-148-12); None without the section, and a read that fails stops the watch"""
    ref = f"origin/{branch}"
    try:
        found = read_window(checkout.settings_at(root, ref), RepoGh(root, environ=gh_call.environ()), now)
    except ShipmillError as exc:
        raise WatchRefused(f"shipmill window --ref {ref}: {reason(exc)}") from None
    if isinstance(found, NoWindow):
        return None
    return Window(
        found.timezone, found.open, found.opens, found.next_merge, found.last_held_merge, found.spacing_minutes
    )


def land_queue(
    w: Watch,
    branch: str,
    prs: Sequence[dict[str, Any]],
    read: watch_reads.Read = output,
    windowed: WindowRead = window_read,
) -> Queue | None:
    """The queue, for a config whose [land.window] sets a queued_label and an open non-draft pull request
    carrying it; the window and the label events are read only then"""
    label = None if w.settings is None or w.settings.land_window is None else w.settings.land_window.queued_label
    if label is None:
        return None
    carrying = [int(p["number"]) for p in prs if not p["isDraft"] and any(x["name"] == label for x in p["labels"])]
    found = windowed(w.root, branch, w.now) if carrying else None
    return None if found is None else Queue(found, w.now, watch_reads.queued_since(read, w.repo, carrying, label))


# -- the open issues and pull requests --------------------------------------------------------------

type TriageRead = Callable[[TriageAsked, Path, dt.datetime], Triage]
"""`state triage`'s read"""


def triage_asked(
    w: Watch, labels: Sequence[str] = (), patch: Path | None = None, wip: int | None = None, standing: bool = True
) -> TriageAsked:
    """What the watch asks of `state triage`: the config's [product] home (spec 038), the home repo's own
    name where it coordinates, so its reports are never read as holds (#1487); labels, the open issues
    carrying one alone (spec 046); wip, [agents] wip for the room under it (S-130-9); and, standing, the
    [agents] parked_days (spec 092) and the self-found hold's date (spec 165). It keeps no
    facts: the tick writes no row (S-158-8)"""
    setup = TriageSettings.of(w.settings).setup(
        w.repo, w.asked.bot_login, w.asked.roles, trusted_only=w.asked.trusted_only, standing=standing
    )
    if w.asked.incident_label is not None:  # the fleet's --incident-label over the config's
        setup = replace(setup, incident=w.asked.incident_label)
    return TriageAsked(w.repo, setup, roles=w.asked.role, wip=wip, labels=tuple(labels), patch=patch, keep_facts=False)


def triage_read(w: Watch, asked: TriageAsked, read: TriageRead = read_triage) -> Triage:
    """`state triage`'s read of the checkout, made in this process (S-148-7); one that refuses stops the
    watch. The clock is its own, never --now's (#2023)"""
    try:
        return read(asked, w.root, dt.datetime.now(dt.UTC))
    except ShipmillError as exc:
        raise WatchRefused(f"state triage: {reason(exc)}") from exc


def intake(
    repo: str,
    issues: Sequence[TriageRow],
    action: bool,
    prs: Sequence[dict[str, Any]],
    comments_of: Callable[[int], Comments],
    bot_login: str | None = None,
    trusted_only: bool = False,
    land: str | None = None,
    upgrades: Upgrades | None = None,
    untrusted_plans: frozenset[int] = frozenset(),
    closed_prs: Sequence[dict[str, Any]] = (),
    directions: frozenset[int] = frozenset(),
    hold_states: HoldStates = held_on_states,
    queue: Queue | None = None,
    maintainers: Maintainers = None,
    unreviewed: Unreviewed = none_unreviewed,
    default: str | None = None,
) -> list[WatchRow]:
    """The rows of the open issues (watch_issues.issue_rows) and of the open pull requests
    (watch_landing.placed, unreviewed the merge gate's review read, #2857, default GitHub's default branch,
    #4035), and the ones they share.
    closed_prs are the closed and merged pull requests
    labelled decided in the veto window: each with an unanswered trusted veto (spec 030), or a trusted
    comment after its decided marker no reading covers yet, which may be one (unread_decided), is VETOED
    too, save a fork's with trusted_only (D-16)"""
    placed = watch_issues.issue_rows(repo, issues, action, upgrades, untrusted_plans, directions)
    pulls = watch_landing.placed(
        repo,
        prs,
        comments_of,
        states_of=hold_states,
        waits_on=functools.partial(waits_on_decision, maintainers=maintainers),
        bot_login=bot_login,
        trusted_only=trusted_only,
        land=land,
        queue=queue,
        maintainers=maintainers,
        unreviewed=unreviewed,
        default=default,
    )
    vetoed = [*placed.vetoed, *pulls.vetoed]
    for pr in closed_prs:
        if trusted_only and pr["isCrossRepository"]:
            continue  # a fork's closed pull request starts no unattended session (D-16)
        said = comments_of(int(pr["number"]))
        owed = [item_rules.reading_owed(c, bot_login) for c in said]
        found = item_rules.vetoed(said, bot_login, maintainers)
        if found is not None or item_rules.unread_decided(said, bot_login, owed) is not None:
            vetoed.append(int(pr["number"]))
    waiting, untrusted = [*placed.waiting, *pulls.waiting], [*placed.untrusted, *pulls.untrusted]
    return [
        *placed.rows,
        *watch_landing.pull_rows(repo, pulls, land, queue),
        *watch_landing.shared_rows(repo, vetoed, waiting, untrusted),
    ]


def intake_rows(
    w: Watch,
    triage: Triage,
    land: str | None,
    upgrades: Upgrades | None,
    untrusted_plans: frozenset[int],
    directions: frozenset[int],
    branch: str,
    read: watch_reads.Read = output,
    unreviewed: Unreviewed | None = None,
) -> list[WatchRow]:
    """The full report's issue and pull request rows. The comments of every pull request a rule may ask
    about, a labelled open one or a closed one, save a fork's with trusted_only, are one batched read, not
    one each (#842); branch, GitHub's default, is where the land window is read; unreviewed, the merge
    gate's review read (default: gate_review's, #2857)"""
    asked = w.asked
    prs = watch_reads.listed_prs(read, w.repo, asked.bot_login, asked.trusted_only)
    closed = watch_reads.decided_prs(read, w.repo, w.now)
    wanted = [pr for pr in prs if watch_landing.asked(pr) or watch_landing.own_draft(pr, asked.bot_login)] + closed
    numbers = [int(pr["number"]) for pr in wanted if not (asked.trusted_only and pr["isCrossRepository"])]
    comments = watch_reads.batched_comments(read, w.repo, numbers, asked.bot_login)
    return intake(
        w.repo,
        triage.rows,
        triage.action,
        prs,
        comments.__getitem__,
        asked.bot_login,
        asked.trusted_only,
        land,
        upgrades,
        untrusted_plans,
        closed,
        directions,
        queue=land_queue(w, branch, prs, read),
        maintainers=asked.answerers,
        unreviewed=gate_review(w) if unreviewed is None else unreviewed,
        default=branch,
    )


type ReviewOwed = Callable[[int, str, str | None, str], str]
"""The merge gate's review read of one open pull request in a repo, by a --bot-login, from a checkout: why
it reads UNREVIEWED, or "" (review_owed)"""


def review_owed(
    number: int, repo: str | None, bot_login: str | None, checkout: str, execute: Execute | None = None
) -> str:
    """#2857: why the merge gate would read open pull request number UNREVIEWED, or "" when it would not: the
    gate's own reads (`forge.gate_pulls`, its pull request read with FIELDS) and its own review step
    (`gate_review.owed`, which `script pr-gate`'s review asks too), never a second copy of the rule. Outside a
    gate run no PR is handed in with --agent: an agent's is the --bot-login's own or one carrying the agent
    marker. checkout is read as the gate reads its cwd: a record of another head covers this one when, in a
    checkout of the repo, its own change is the same. execute runs its gh calls (default: each as a process);
    a failed gh read, or a pull request the gate can't judge, raises GateError, as in the gate"""
    token = EXECUTE.set(execute) if execute is not None else None
    try:
        bases = Bases(None, repo, checkout, io.StringIO())
        data = fetch(number, repo)
        head, branch = str(data["headRefOid"]), str(data["baseRefName"])

        @functools.cache
        def covers(commit: str) -> bool:
            if not bases.inside:
                return False
            base = pull_base(bases.checkout, branch)
            return same_change(bases.checkout, base, commit, head, added_specs(data, number, repo))

        commits = functools.cache(functools.partial(pull_commits, number, repo))
        at_head = review_rules.HeadReview(number, head, bot_login, covers, commits)
        marked = item_text.by_agent(str(data.get("body") or ""))
        agent = review_rules.by_agent(author_of(data.get("author") or {}), bot_login, marked)
        docs = functools.partial(docs_only, data, number, repo)
        pushed = functools.partial(review_rules.pushed_by_session, listed_messages(data), commits)
        return review_rules.owed(agent, docs, at_head, functools.partial(reviews_of, number, repo), pushed)
    finally:
        if token is not None:
            EXECUTE.reset(token)


def gate_review(w: Watch, owed: ReviewOwed = review_owed) -> Unreviewed:
    """#2857: whether the merge gate reads open pull request N UNREVIEWED, by its own check (owed, default
    review_owed), so a shipmill-ready one under land = "propose" is a person's merge only once a review
    record covers its head. `placed` asks it only for such a pull request, so other repos and levels read
    nothing; each ask reads the pull request (gh pr view) and, for an agent's code one, its reviews, and its
    commits past a record naming a writer. A read that fails, or a pull request the gate can't judge,
    refuses the watch"""

    def unreviewed(number: int) -> bool:
        try:
            return bool(owed(number, w.repo, w.asked.bot_login, str(w.root)))
        except GateError as exc:
            raise WatchRefused(f"the merge gate's review read of #{number}: {exc}") from exc

    return unreviewed


def spec_rows(
    repo: str, root: Path, branch: str, issues: Sequence[TriageRow], read: watch_reads.Read = output
) -> list[WatchRow]:
    """SPEC_UNSPLIT (spec 053): one ISSUES row per spec at origin/<branch> that is approved,
    lists no build issue, and that no open issue follows: none links its file in its body, and
    none reads BLOCKED or UNBLOCKED on the pull request that added it. The pull request is read
    (one git log and one gh read) only for a spec the first two leave, so a repo whose
    approved specs are split reads nothing of GitHub here. A spec reads as `spec check` reads it"""
    environ = gh_call.environ()
    linked = watch_issues.linked_specs(issues)
    rows: list[WatchRow] = []
    for path, text in watch_checkout.branch_specs(root, branch, environ, spec_format.is_spec):
        spec, _ = spec_format.parse(Path(path), text)
        if spec is None or spec.status != "approved" or spec.issues or path in linked:
            continue
        sha = watch_checkout.adding_commit(root, branch, path, environ)
        if sha is None or not watch_issues.held_on(issues, repo, watch_reads.adding_pulls(read, repo, sha)):
            rows.append(watch_issues.unsplit_row(repo, spec.id, spec.title, path))
    return rows


# -- goals, plans and feedback (specs 028, 074, 106 and 110) ---------------------------------------


type IntakeRead = Callable[[IntakeAsked, Path, dt.datetime, Settings | None], Intake]
"""`state intake`'s read"""


def intake_asked(w: Watch, goals: bool) -> IntakeAsked:
    """What the watch asks of `state intake`: the feedback alone without a direction; with one, the plans
    and the projects too, [agents] wip and the --role flags' maintainers, since a relayed answer counts only
    when it names one (D-68). goals: each goal's state and its triggers, spec 027's report among them, which
    the full report reads whole for GOALS, PLANS and DIRECTION_DUE; without them, as the sweep and the plans'
    trust read it, no gate tick builds that report (D-165, #2488)"""
    if not w.planned:
        return IntakeAsked(w.repo, bot_login=w.asked.bot_login)
    return IntakeAsked(
        w.repo,
        bot_login=w.asked.bot_login,
        maintainers=w.asked.maintainers,
        plans=True,
        projects=True,
        goals=goals,
        triggers=goals,
        wip=w.wip,
    )


def intake_read(w: Watch, goals: bool, read: IntakeRead = read_intake) -> IntakeShown:
    """`state intake`'s read of the checkout, made in this process; one that refuses stops the watch, save
    where the pinned shipmill it reads the product's home through isn't on PyPI yet: that raises PypiWait
    (#597)"""
    asked = intake_asked(w, goals)
    try:
        found = read(asked, w.root, dt.datetime.now(dt.UTC), w.settings)
    except ShipmillError as exc:
        waits = no_version(reason(exc)) if asked.plans else None
        if waits is not None and waits == plugin_version():
            raise PypiWait(waits) from exc
        raise WatchRefused(f"state intake: {reason(exc)}") from exc
    return IntakeShown(
        found.autonomy is Autonomy.OBSERVE,
        found.rows,
        found.plans or (),
        found.heads or (),
        found.goals or (),
        found.reports or (),
    )


def proposed_titles(w: Watch, read: watch_reads.Read = output) -> Callable[[], frozenset[str]]:
    """The Direction issues already open, or declined, read when a goal is due (S-110-7)"""
    return lambda: watch_reads.proposed_titles(read, w.repo, w.asked.bot_login)


def plan_trust(w: Watch, read: IntakeRead = read_intake) -> frozenset[int] | None:
    """With --trusted-only, the open plan issues the --bot-login didn't open (spec 028), which
    no issue row holds; None while PyPI doesn't serve the pinned shipmill the plans are read through, when no
    issue may be read at all (D-16), as the full report reads none then. It reads no goal's trigger, so tiers
    4 and 6 never build the goal report (#2021)"""
    if not w.asked.trusted_only or not w.planned:
        return frozenset()
    try:
        shown = intake_read(w, False, read)
    except PypiWait:
        return None
    return watch_plans.plans_rows(shown, w.repo, w.asked.bot_login, True).untrusted


# -- the chains (specs 041 and 086) ---------------------------------------------------------------


@dataclass(frozen=True)
class ChainRead:
    """One `script chains show` over the repo's open issues: its CHAIN_NO_GATE and CHAIN_CYCLE rows, with
    stalled the CHAIN_STALLED ones, or the one CHAIN_UNREADABLE row of a walk that failed; and the held of
    each of the repo's own issues that holds 1 or more (spec 086), empty when the walk failed"""

    rows: list[WatchRow]
    held: dict[int, int]


def chain_read(
    repo: str, starts: Sequence[str], bot_login: str | None = None, read: ChainsRead = read_chain, stalled: bool = False
) -> ChainRead:
    """One chain walk over the starts, which reads each item and each repo's config once, and never follows an
    untrusted author's issue (D-16). A walk that fails, on a refused read or on an error nobody foresaw, is one
    CHAIN_UNREADABLE row naming the cause and no held, never the watch's exit; no start runs no walk"""
    if not starts:
        return ChainRead([], {})
    refs = tuple(ItemRef.parse(start) for start in starts)
    try:
        shown = read(ChainScope(refs, trusted_only=True, bot_login=bot_login)).rows
    except ShipmillError as exc:
        why = reason(exc)
    except Exception as exc:  # noqa: BLE001 - the rest of the watch stands: the row names it, stderr has its traceback
        traceback.print_exc()
        why = f"{type(exc).__name__}: {exc}"
    else:
        rows = watch_chains.chain_no_gate_rows(shown) + watch_chains.chain_cycle_rows(repo, shown, fix_cli())
        rows += watch_chains.chain_stalled_rows(shown, fix_cli()) if stalled else []
        return ChainRead(rows, watch_chains.held_counts(repo, shown))
    return ChainRead([watch_chains.chain_unreadable_row(repo, list(starts), f"error: {why}", fix_cli())], {})


def chain_rows(
    repo: str,
    issues: Sequence[TriageRow],
    bot_login: str | None = None,
    read: ChainsRead = read_chain,
    stalled: bool = False,
) -> list[WatchRow]:
    """The rows of the chains the repo's open issues belong to, with stalled in the full report only
    (spec 086)"""
    return chain_read(repo, watch_chains.chain_starts(repo, issues), bot_login, read, stalled).rows


def tier_impact(
    repo: str,
    bot_login: str | None,
    rows: list[WatchRow],
    starts: Callable[[], list[str]],
    read: ChainsRead = read_chain,
) -> list[WatchRow]:
    """A tier 4 or 6 read's rows with each ISSUES row's impact (spec 086), from one chain walk over the
    repo's open issues (starts); a walk that fails adds its CHAIN_UNREADABLE row
    and leaves every impact empty, so the tier keeps its order. With no ISSUES row naming an
    issue nothing more is read, and the ISSUES rows read an empty impact. Starts it can't read
    (tier 4's 1000+ open issues) are a failed walk too, its fix naming the rows' own issues"""
    named = sorted({n for r in rows if r.state == ISSUES for n in watch_chains.issue_numbers(r) or ()})
    if not named:
        return watch_chains.with_impact(rows, {})
    try:
        listed = starts()
    except watch_reads.TooMany as refused:
        own = [f"{repo}#{n}" for n in named]
        unread = watch_chains.chain_unreadable_row(repo, own, f"error: {refused}", fix_cli())
        return [*watch_chains.with_impact(rows, {}), unread]
    walk = chain_read(repo, listed, bot_login, read)
    unreadable = [r for r in walk.rows if r.state == "CHAIN_UNREADABLE"]
    return [*watch_chains.with_impact(rows, walk.held), *unreadable]


# -- the product's upstream reports (spec 038) ------------------------------------------------------

type UpstreamRead = Callable[[str, Path, str | None], UpstreamReports]
"""`state upstream`'s read"""


def upstream_rows(w: Watch, read: UpstreamRead = read_upstream) -> list[WatchRow]:
    """The upstream report rows when the config has [product] repos, the home repo's coordinator; none, and
    nothing read, without. A read that fails is one UPSTREAM_UNREADABLE row, never the watch's exit 2; one
    that failed on the pinned shipmill's "no version" error, retried already, is the PYPI_WAIT row (#597)"""
    if w.config is None or not w.config.coordinates:
        return []
    try:
        found = read(w.repo, w.root, w.asked.bot_login)
    except ShipmillError as exc:
        waits = no_version(reason(exc))
        if waits is not None and waits == plugin_version():
            return [pypi_wait_row(waits, "upstream reports")]
        return [watch_upstream.upstream_unreadable_row(w.repo, f"error: {reason(exc)}", fix_cli())]
    return watch_upstream.upstream_report_rows(w.repo, found.rows, " ".join(shipmill_cli(w.asked.tool)))


# -- this host: its sessions, its gate and its plugin -----------------------------------------------


def home_folder(home: Path | None) -> Path:
    """home, else this process's home folder: what a watch given no home of its own reads (#3136)"""
    return Path.home() if home is None else home


def gate_plist(repo: str, home: Path | None = None) -> dict[str, object] | None:
    """host_reads.gate_plist, under home (default: the home folder)"""
    return host_reads.gate_plist(repo, home_folder(home))


def live_rows(repo: str, root: Path, now: dt.datetime) -> list[WatchRow]:
    """The sessions working the repo on this host, or HOST_UNKNOWN without claude on PATH"""
    claude = on_path("claude")
    if claude is None:
        return [made("HOST_UNKNOWN", "claude", "not on PATH: the agent sessions weren't read")]
    return watch_host.session_rows(output([claude, "agents", "--json"]), repo, root, now)


def launchd_rows(repo: str, now: dt.datetime, home: Path | None = None) -> list[WatchRow]:
    """On a Mac, the gate's launchd job and whether its sessions die; nothing elsewhere"""
    if sys.platform != "darwin":
        return []
    label = watch_host.gate_label(repo)
    plist = gate_plist(repo, home)
    if plist is None:
        return [watch_host.loop_row(label, None, None, None, now)]
    printed = launchd.printed(label)
    log, log_path = host_reads.gate_log(plist)
    return [
        watch_host.loop_row(label, plist, printed, log, now),
        *watch_host.dead_rows(label, log, log_path, os.getuid()),
    ]


def gate_checkout_rows(home: Path | None = None) -> list[WatchRow]:
    """This host's gate jobs whose checkout is gone (#1155), read host-wide on every watch from
    home's LaunchAgents (default: the home folder's)"""
    if sys.platform != "darwin":  # no launchd, and no os.getuid on every platform
        return []
    agents = home_folder(home) / host_reads.LAUNCH_AGENTS
    return host_reads.checkout_missing_rows(agents, sys.platform, os.getuid(), launchd.printed, shipmill_cli)


def gate_wait_rows(w: Watch) -> list[WatchRow]:
    """GATE_IDLE, with the ended hands whose subjects GitHub shows unchanged (#2085), then spec
    089's GATE_PAUSED for the credential the gate's sessions use, spec 095's for the host,
    GATE_RETRY for its hands in backoff, and GATE_NO_GITHUB for its hands whose session never
    reached GitHub (S-095-9), from the state folder of the gate's checkout (gate_folder: launchd's working
    directory, else where shipmill-setup puts it, else tmp/shipmill-gate beside the main checkout, else the
    checkout)"""
    environ, user, agents = gh_call.environ(), home_folder(w.home), None if w.settings is None else w.settings.agents
    plist = gate_plist(w.repo, user)
    workdir = plist.get("WorkingDirectory") if plist else None
    outside = watch_checkout.gate_home(w.repo, user)
    folder = watch_checkout.gate_folder(w.root, workdir if isinstance(workdir, str) else None, outside, environ)
    state = watch_checkout.gate_state(folder, environ)
    if state is None:
        return []
    args = plist.get("ProgramArguments") if plist else None
    job = [str(a) for a in args] if isinstance(args, list) else []
    pauses = host_reads.pauses_folder(host_reads.gate_environ(plist, environ), user)
    key = host_reads.key_file(job)  # spec 100: the job's key file, which the gate reads instead of any token
    retry = RETRY_HOURS if agents is None else agents.retry_hours
    paused = (
        paused_rows(pauses, host_reads.token_file(job, user), retry, w.now, host_reads.token_named(job))
        if key is None
        else paused_rows(pauses, key, retry, w.now, key=True)
    )
    # spec 095: the host's, after the credential's
    hosted = watch_waits.host_paused_rows(host_reads.host_pauses(pauses.parent.parent / host_reads.HOST_PAUSES))
    hands = host_reads.hands_of(state / HANDED)
    last = host_reads.launch_record(state / "gate.json")
    reads = subject_reads(w.repo, watch_waits.ended_subjects(hands))  # #2085: no query without an ended hand
    return [
        *watch_waits.idle_rows(hands, w.now, 0 if agents is None else agents.idle_days, reads),
        *paused,
        *hosted,
        *(watch_waits.retry_rows(hands, last, w.now) if (state / HANDED).is_file() else []),
        *watch_waits.no_github_rows(hands, last, state),
    ]


def subject_reads(repo: str, numbers: Sequence[int], read: watch_reads.Read | None = None) -> dict[int, Subject]:
    """watch_reads.subject_reads, its query's partial answers read as watch_reads.subject_answer reads one"""
    return watch_reads.subject_reads(
        read or functools.partial(watch_reads.subject_answer, answer, checked), repo, numbers
    )


def paused_rows(
    pauses: Path, token: Path, retry: int, now: dt.datetime, named: bool = False, key: bool = False
) -> list[WatchRow]:
    """watch_waits.paused_rows for the credential of the token file, its pause read in pauses; none for a
    file the gate refuses, which stops it before it reads a pause"""
    credential = host_reads.credential_name(token, named, key)
    if credential is None:
        return []
    found = host_reads.pause_record(pauses / f"{credential}.json")
    return watch_waits.paused_rows(credential, found, token, retry, now, key=key)


def claude_json(claude: str, *args: str) -> object:
    out = output([claude, *args, "--json"])
    try:
        return json.loads(out)
    except json.JSONDecodeError as exc:
        raise WatchRefused(f"claude {' '.join(args)} --json printed no JSON: {exc}") from None


def plugin_rows(
    plugins: object,
    marketplaces: object,
    latest: str,
    folders: list[Path],
    gates: list[Path] | None = None,
    session: Path | None = None,
    cli: Callable[[], PathCli | None] | None = None,
    counted: Sequence[Path] | None = None,
) -> list[WatchRow]:
    """watch_plugin.plugin_rows on this host's folders, a fix written with this plugin's pinned shipmill;
    cli is the person's shipmill on PATH"""
    return watch_plugin.plugin_rows(
        plugins,
        marketplaces,
        latest,
        folders,
        gates,
        session,
        cli,
        counted,
        is_dir=Path.is_dir,
        resolve=Path.resolve,
        pinned_cli=shipmill_cli,
    )


def answer_version(program: Path, timeout: float = host_reads.VERSION_TIMEOUT) -> subprocess.CompletedProcess[str]:
    """host_reads.answer_version, given the place's PATH"""
    return host_reads.answer_version(program, gh_call.environ().get("PATH", ""), timeout)


def path_cli(
    path: str | None = None,
    environments: Sequence[Path] | None = None,
    execute: Callable[[Path], subprocess.CompletedProcess[str]] = answer_version,
) -> PathCli | None:
    """host_reads.path_cli on path (default: the place's PATH), outside the environments running the
    check (default: this process's)"""
    searched = gh_call.environ().get("PATH", "") if path is None else path
    return host_reads.path_cli(
        searched, host_reads.own_environments() if environments is None else environments, execute
    )


def shipmill_rows(repo: str, root: Path, *, host_wide: bool, home: Path | None = None) -> list[WatchRow]:
    """The host's shipmill plugin against shipmill's latest release, the marketplace's (S-031-2).
    host_wide counts every keyed install on the host in PLUGIN_SHADOWING, as shipmill factory
    reports it; a repo's report (doctor, `state setup`, status, the watch) counts only those
    keyed on the repo's folders (repo_folders, #764). home: the home folder (default: this
    process's)"""
    return installed_rows(repo, root, watch_reads.latest_release(output), host_wide=host_wide, home=home)


def keyed_rows(repo: str, root: Path, *, home: Path | None = None) -> list[WatchRow]:
    """#3967: the PLUGIN_SHADOWING row alone, which `shipmill_rows` finds beside what it compares with the latest
    release: no version is compared here, so GitHub is not read"""
    rows = installed_rows(repo, root, None, host_wide=False, home=home)
    return [row for row in rows if row.state == PLUGIN_SHADOWING]


UNCOMPARED = "v0.0.0"  # a release every install is newer than, for a read that compares none


def installed_rows(
    repo: str, root: Path, latest: str | None, *, host_wide: bool, home: Path | None = None
) -> list[WatchRow]:
    """The rows of the plugin's installs on this host against latest; with None, against no release"""
    environ = gh_call.environ()
    plist = gate_plist(repo, home)
    working = plist.get("WorkingDirectory") if plist else None
    workdir = working if isinstance(working, str) else None
    outside = watch_checkout.gate_home(repo, home_folder(home))
    folders, gates = watch_checkout.plugin_folders(root, None if workdir is None else Path(workdir), outside, environ)
    claude = on_path("claude")
    if claude is None:
        return plugin_rows(None, None, latest or UNCOMPARED, folders, gates)
    plugins = claude_json(claude, "plugin", "list")
    counted = None if host_wide else watch_checkout.repo_folders(folders, gates, environ)
    if latest is None:
        return plugin_rows(plugins, None, UNCOMPARED, folders, gates, counted=counted)
    session = watch_checkout.project_folder(watch_checkout.gate_folder(root, workdir, outside, environ), environ)
    market = claude_json(claude, "plugin", "marketplace", "list")
    return plugin_rows(plugins, market, latest, folders, gates, session, path_cli, counted)


def skill_names() -> list[str]:
    """The skills this shipmill ships"""
    return host_reads.skill_names(SKILLS)


def shadow_rows(home: Path | None = None) -> list[WatchRow]:
    """host_reads.shadow_rows of the skills this shipmill ships"""
    return host_reads.shadow_rows(home_folder(home), skill_names())


def host_rows(
    section: str, repo: str, root: Path, now: dt.datetime, *, host_wide: bool, home: Path | None = None
) -> list[WatchRow]:
    """One section of this host's rows, which reads no config and nothing of the pipeline (S-044-5).
    host_wide: shipmill factory's read of the shipmill section, whose PLUGIN_SHADOWING counts
    every keyed install on the host; shipmill status reads the repo's (#764). home: the home
    folder (default: this process's)"""
    if section == "sessions":  # #1155: with the host's gate jobs whose checkout is gone, as factory reads them
        return [*live_rows(repo, root, now), *gate_checkout_rows(home)]
    if section == "plugin":
        return keyed_rows(repo, root, home=home)
    return [*shipmill_rows(repo, root, host_wide=host_wide, home=home), *shadow_rows(home)]


# -- trends (spec 078) ----------------------------------------------------------------------------

type TrendsRead = Callable[[RepoName, TrendsConfig, dt.datetime], Trends]
"""`script trends`' read"""


def trends_fix(repo: str) -> str:
    """The `script trends` command that prints the whole drift report, run in a checkout of the repo on its
    default branch, from the repo alone (#3921)"""
    return f"{fix_cli()} script trends {repo} --repo-dir ."


def trends_rows(w: Watch, trends: TrendsConfig, read: TrendsRead = read_trends) -> list[WatchRow]:
    """DRIFT, one per series at the report tier, from `script trends`' read made in this process, each
    naming the command that prints the whole report. Report only: no tier of the gate and no sweep reads
    them (D-58). A read that fails stops the watch, like any other read"""
    try:
        found = read(RepoName(w.repo), trends, w.now)
        due = [one for one in found.series if one.tier is drift.Tier.REPORT]
        said = [(one.series.value, drift.reported(one, found.bucket_days)) for one in due]
    except ShipmillError as exc:
        raise WatchRefused(f"script trends: {reason(exc)}") from None
    return [made("DRIFT", series, detail, trends_fix(w.repo)) for series, detail in said]


# -- the full report ------------------------------------------------------------------------------


def report_rows(w: Watch) -> list[WatchRow]:
    """Every section's rows. `state triage` and `state intake`, its longest reads (the second builds spec
    027's goal report), run beside the other sections (#2256): triage from the start, intake once the
    landing branch is fetched, as its goal report reads origin/HEAD. Each is taken where a serial report
    reads it, so the rows, their order and a failure are the same; a failure elsewhere stops the watch once
    both have ended"""
    with Pool(max_workers=2) as pool:  # a worker's lines go to its read's capture (#2879)
        return report_read(w, pool)


def report_read(w: Watch, pool: ThreadPoolExecutor) -> list[WatchRow]:
    """report_rows' rows, triage and intake read on pool"""
    asked, repo = w.asked, w.repo
    view = json.loads(output(["gh", "repo", "view", repo, "--json", "defaultBranchRef,deleteBranchOnMerge"]))
    default = view["defaultBranchRef"]["name"]

    def triaged() -> Triage:
        return triage_read(w, triage_asked(w))

    # with --trusted-only, PyPI's wait for the plans' shipmill leaves the issues unread (D-16),
    # so triage starts only once the plans are read
    triage = None if asked.trusted_only else pool.submit(triaged)
    branch = w.landing_branch(default)
    fetch_landing(w.root, branch, asked.fetched)
    taken = pool.submit(intake_read, w, True)

    # the releases before the bot, listed after it: a failed release run whose tag landed takes its fix
    # from them (#2393)
    tags, runs_on = version_tags(w.root), tag_runs(repo)
    published = published_rows(w, asked.releases, tags, runs_on)
    landed = landed_reads(w, tags, published, runs_on)
    rows = [*watch_operate.settings_rows(repo, view["deleteBranchOnMerge"]), *release_rows(w, branch, landed)]
    # spec 079: the default branch's head, with [autonomy] revert; tier 2 reads it for the gate
    rows += base_red_rows(repo, default, asked.bot_login, w.revert_level)
    rows += published
    land: Autonomy | None = None  # the effective [autonomy] land level, None without [agents]
    upgrades: Upgrades | None = None
    if w.config is not None:
        # shipmill asks for the direction only in a repo with [agents] (spec 034)
        direction = direction_state(w, branch)
        # read before the triage mode, which names the levels under the hold, and listed after it
        holds = watch_tiers.hold_rows(fetch_issues(repo, "--label", HOLD_LABEL), w.now, repo)
        rows += [triage_mode_row(w.config, direction.declined, bool(holds)), *direction.rows]
        rows += watch_host.gate_app_rows(app_table(w.config))
        rows += holds
        rows += service_rows(repo, asked.bot_login, w.now) if w.agents else []  # spec 070, with [agents]
        land = w.land_level(bool(holds))
        rows += postmortem_rows(w, branch)
        rows += operations_rows(w, w.config.settings, bool(holds)) if w.config.settings.environments else []
        upgrades = upgrade_rows(w, bool(holds))  # its rows come with the issues', which tell whom triage trusts
    rows += item_rows(w, taken, triage or triaged, land, upgrades, branch, default)
    rows += upstream_rows(w)
    # spec 078: the drift report, in the full report only, so no gate tick reads it (D-58)
    trends = None if w.settings is None or asked.no_trends else w.settings.trends
    rows += [] if trends is None else trends_rows(w, trends)
    rows += watch_operate.active_rows(
        watch_reads.fetch_active(output, repo),
        w.now,
        lambda r: watch_reads.fetch_jobs(answer, checked, repo, r.id),
    )
    # GATE_IDLE beside LOOP (spec 061), and in no --host section
    if asked.no_host:  # shipmill status reads the host sections with --host, each on its own (#745)
        rows += [*launchd_rows(repo, w.now, w.home), *gate_wait_rows(w)]
    else:
        rows += [*live_rows(repo, w.root, w.now), *launchd_rows(repo, w.now, w.home), *gate_checkout_rows(w.home)]
        rows += [*gate_wait_rows(w), *shipmill_rows(repo, w.root, host_wide=False, home=w.home), *shadow_rows(w.home)]
    return watch_release.merged_waits(rows)


def app_table(config: Config) -> dict[str, str] | None:
    """The [agents] table as gate_app_rows reads it: each key's value as its text"""
    if config.agents is None:
        return None
    return {k: json.dumps(v) if isinstance(v, str | bool) else str(v) for k, v in config.agents.items()}


def release_rows(w: Watch, branch: str, landed: LandedReads | None = None) -> list[WatchRow]:
    """The release workflow's rows: what the plan says is due, its runs, its work branches and the lanes'
    milestones; landed, what a failed run whose tag landed takes its fix from (#2393)"""
    if w.config is None:
        return [made("BOT_NONE", w.repo, 'no release policy: releases by "tag X"')]
    bot = bot_workflow(w.root, w.config)
    if bot is None:  # releases off and no release workflow: an agents-only repo (#852)
        return [made("BOT_NONE", w.repo, f'releases off: mode = "off" in {CONFIG_PATH}')]  # --config's too
    workflow, shipmill = bot
    due, rows = bot_plan(w, branch, workflow) if shipmill else (None, [])
    # the branches before the runs: a run that ends between the two reads deleted its branch
    branches = work_branches(w.root) if shipmill else {}
    rows += watch_tiers.bot_rows(fetch_runs(w.repo, workflow), due, w.now, w.grace, workflow, w.repo, landed)
    # an older run can still own the branch behind newer finished ones, so the owners
    # are asked by status; only with a branch, so a normal pass makes no extra call
    owners = watch_reads.fetch_unfinished(output, w.repo, workflow) if branches else []
    rows += watch_tiers.work_branch_rows(branches, owners, workflow, w.repo)
    return rows + (milestones(w) if shipmill else [])


def postmortem_rows(w: Watch, branch: str) -> list[WatchRow]:
    """The closed incidents without a postmortem, the postmortems read only once an incident has closed"""
    label = w.incident_label
    closed = fetch_issues(w.repo, "--label", label, state="closed")
    if not closed:
        return []
    texts = watch_reads.postmortem_texts(output, w.repo, branch)
    return watch_operate.postmortem_rows(closed, label, texts, w.repo, w.now)


def item_rows(
    w: Watch,
    taken: Future[IntakeShown],
    triage: Future[Triage] | Callable[[], Triage],
    land: Autonomy | None,
    upgrades: Upgrades | None,
    branch: str,
    default: str,
) -> list[WatchRow]:
    """The full report's plan, goal, feedback, issue, pull request, chain and spec rows, from the one intake
    read started before (taken) and the triage read, started too or made here"""
    repo, bot, trusted_only = w.repo, w.asked.bot_login, w.asked.trusted_only
    rows: list[WatchRow] = []
    plans, feedback = Plans([], frozenset()), Feedback([], frozenset())
    try:
        shown = taken.result()
    except PypiWait as wait:  # the plans' pinned shipmill isn't on PyPI yet (#597)
        if trusted_only:
            # the plan issues the --bot-login didn't open are unknown, so no issue or pull request
            # is read either: one of them could start a session (D-16)
            return [pypi_wait_row(wait.version, "plans, feedback, issues, and pull requests")]
        rows.append(pypi_wait_row(wait.version, "plans and feedback"))
    else:
        feedback = watch_feedback.feedback_rows(shown, repo, w.now, bot, trusted_only)
        if w.planned:
            plans = watch_plans.plans_rows(shown, repo, bot, trusted_only)
            rows += plans.rows
            rows += watch_plans.measure_rows(shown, repo, True, proposed_titles(w))
            # report-only: the plans waiting on the maintainer (#1680), and the unlinked filed ones (#1724)
            rows += watch_plans.plans_waiting(shown, repo, bot, trusted_only)
            rows += watch_plans.plans_filed(shown, repo, bot, trusted_only)
            w.whole.add(GOALS_READ)  # #3920: the goals' report, GOALS and PLANS, read whole
        rows += feedback.rows
    read = triage.result() if isinstance(triage, Future) else triage()
    owned = upgrades.owned if upgrades is not None else frozenset()
    rows += intake_rows(
        w,
        read,
        land,
        upgrades,
        # an outsider's request or opportunity joins UNTRUSTED (S-074-7), save an upgrade issue
        plans.untrusted | (feedback.untrusted - owned),
        # the open direction issues, from triage's rows: no gh call of their own (spec 034)
        watch_questions.triage_directions(read.rows) if w.agents else frozenset(),
        default,
    )
    # spec 086: CHAIN_STALLED from the same walk, in the full report only
    rows += chain_rows(repo, read.rows, bot, stalled=True)
    return rows + spec_rows(repo, w.root, branch, read.rows)  # spec 053, at the branch fetched


# -- the gate's tiers (spec 046) --------------------------------------------------------------------


def production_rows(w: Watch) -> list[WatchRow]:
    """Tier 1: OPERATE_FAILED and INCIDENT_OPEN, for a config with environments, as the full
    report reads them, from the change check's runs and incidents"""
    if w.settings is None or not w.settings.environments:
        return []
    caller = watch_checkout.operate_caller(w.root)
    rows = watch_tiers.operate_rows(known_runs(w.known, caller[0], w.repo), caller[0], w.repo) if caller else []
    label = w.incident_label
    incidents = w.known.incidents if w.known is not None else fetch_incidents(w.repo, label)
    return rows + incident_rows(incidents, label, w.now, w.repo, incident_reading(w, label))


def lane_rows(w: Watch, read: ReadBase = read_base) -> list[WatchRow]:
    """Tier 2 but BOT_STALLED (the sweep's): BASE_RED when the change check asks for it or there is none
    (spec 079), BOT_FAILED from the change check's runs, the work branches, and
    NOT_PUBLISHED for the newest tag alone, once the landing branch and its tags are fetched"""
    default = default_branch(w.repo, w.known)
    asks = w.known is None or w.known.base_read
    rows = base_red_rows(w.repo, default, w.asked.bot_login, w.revert_level, read) if asks else []
    # the newest tag's publish before the bot, listed after it: a failed release run whose tag landed takes
    # its fix from it (#2393)
    fetch_landing(w.root, w.landing_branch(default), w.asked.fetched)
    tags, runs_on = version_tags(w.root), tag_runs(w.repo)
    published = published_rows(w, 1, tags, runs_on)
    bot = bot_workflow(w.root, w.config)
    if bot is not None:
        workflow, shipmill = bot
        branches = work_branches(w.root) if shipmill else {}
        runs = known_runs(w.known, workflow, w.repo)
        landed = landed_reads(w, tags, published, runs_on)
        found = watch_tiers.bot_rows(runs, None, w.now, w.grace, workflow, w.repo, landed)
        rows += [r for r in found if r.state == "BOT_FAILED"]
        owners = watch_reads.fetch_unfinished(output, w.repo, workflow) if branches else []
        rows += watch_tiers.work_branch_rows(branches, owners, workflow, w.repo)
    return rows + [r for r in published if r.state == "NOT_PUBLISHED"]


def landing_rows(w: Watch, unreviewed: Unreviewed | None = None) -> list[WatchRow]:
    """Tier 3: LAND_DUE (spec 056), PRS_OPEN, and AGENT_DRAFT from the change check's pull
    requests, and the ones waiting on a decision, whose comments, with those labelled decided
    and the --bot-login's drafts (D-67), are one batched read. The land window and its queue's
    label events are read only with a queued pull request open; unreviewed, the merge gate's
    review read (default: gate_review's, #2857)"""
    asked = w.asked
    prs = open_prs(w)
    wanted = [
        int(pr["number"]) for pr in prs if watch_landing.asked(pr) or watch_landing.own_draft(pr, asked.bot_login)
    ]
    comments = watch_reads.batched_comments(output, w.repo, wanted, asked.bot_login)
    land = None
    if w.agents:
        held = w.known.held if w.known is not None else bool(fetch_issues(w.repo, "--label", HOLD_LABEL))
        land = w.land_level(held)
    default = default_branch(w.repo, w.known)
    queue = land_queue(w, default, prs)
    pulls = watch_landing.placed(
        w.repo,
        prs,
        comments.__getitem__,
        states_of=held_on_states,
        waits_on=functools.partial(waits_on_decision, maintainers=asked.answerers),
        bot_login=asked.bot_login,
        trusted_only=asked.trusted_only,
        land=land,
        queue=queue,
        maintainers=asked.maintainers,
        unreviewed=gate_review(w) if unreviewed is None else unreviewed,
        default=default,
    )
    rows = watch_landing.pull_rows(w.repo, pulls, land, queue)
    rows += watch_landing.shared_rows(w.repo, pulls.vetoed, pulls.waiting, pulls.untrusted)
    return tier_expedite(w, [r for r in rows if r.state in TIERS[3]])


def open_prs(w: Watch) -> Sequence[dict[str, Any]]:
    """The open pull requests, the change check's, else read"""
    if w.known is not None:
        return w.known.prs
    return watch_reads.listed_prs(output, w.repo, w.asked.bot_login, w.asked.trusted_only)


def upgrade_issues(w: Watch) -> list[Issue]:
    """The open shipmill-upgrade issues an upgrade pair opens, and the unread ones (spec 160 D3),
    which triage never reads as its work (spec 014); none without a config"""
    if w.config is None:
        return []
    found = fetch_issues(w.repo, "--label", UPGRADE_LABEL)
    return [i for i in found if watch_questions.upgrade_id(i) is not None or watch_questions.unread_upgrade(i)]


def asked_upgrades(upgrades: Sequence[Issue], level: str) -> list[int]:
    """The upgrade issues labelled needs-decision whose question can wait on a reply, as
    upgrade_rows reads them under [autonomy] upgrade level, so tier 4's NEEDS_DECISION is the
    full report's: an unread one is not among them"""
    return [
        i.number
        for i in upgrades
        if item_rules.DECISION_LABEL in i.labels
        and watch_questions.upgrade_open(i, level)
        and watch_questions.upgrade_id(i) is not None
    ]


def asked_rows(w: Watch) -> list[WatchRow]:
    """Tier 4: VETOED and triage's DECIDED, from the open items labelled needs-decision or
    decided and the closed pull requests labelled decided, with their comments; the items still
    waiting on a reply are NEEDS_DECISION, an upgrade issue's too"""
    untrusted = plan_trust(w)
    if untrusted is None:
        return []
    repo, bot = w.repo, w.asked.bot_login
    triage = triage_read(w, triage_asked(w, watch_landing.ASKED, standing=False))
    upgrades = upgrade_issues(w)
    waiting = asked_upgrades(upgrades, w.upgrade_level)
    prs = [pr for pr in open_prs(w) if watch_landing.asked(pr)]
    closed = watch_reads.decided_prs(output, repo, w.now)
    numbers = [*waiting, *(int(pr["number"]) for pr in prs), *(int(pr["number"]) for pr in closed)]
    comments = watch_reads.batched_comments(output, repo, numbers, bot)
    pending = [n for n in waiting if waits_on_decision(comments[n], bot, w.asked.answerers)]
    rows = intake(
        repo,
        triage.rows,
        triage.action,
        prs,
        comments.__getitem__,
        bot,
        w.asked.trusted_only,
        None,
        Upgrades([], pending, frozenset(i.number for i in upgrades)),
        untrusted,
        closed,
        watch_questions.triage_directions(triage.rows) if w.agents else frozenset(),
        maintainers=w.asked.answerers,
    )
    decided = watch_issues.asked_issues(watch_issues.split_issues(rows, decided=True), triage.rows)
    found = [r for r in decided if r.state in TIERS[4]]
    # spec 086: each ISSUES row's impact, from one chain walk over the repo's open issues
    return tier_impact(repo, bot, found, lambda: watch_reads.open_starts(output, repo))


def drift_notes(notes: Sequence[str]) -> list[str]:
    """The triage read's notes that say where a full read differs from the patched one; its others are its own"""
    return [note for note in notes if note.startswith(PATCH_DRIFT)]


def issue_rows(w: Watch) -> list[WatchRow]:
    """Tier 6: triage's every other action state, one ISSUES row each, and an
    ISSUES row SPEC_UNSPLIT for each approved spec nobody split, read at origin/<branch> once
    the landing branch is fetched (spec 053)"""
    untrusted = plan_trust(w)
    if untrusted is None:
        return []
    repo, bot = w.repo, w.asked.bot_login
    # S-130-9: the gate's wip clause counts the issues in progress from the room under it
    triage = triage_read(w, triage_asked(w, patch=w.asked.patch, wip=w.wip))
    if w.asked.patch is not None:  # S-103-21: each issue the patched read had read otherwise
        w.notes.extend(drift_notes(triage.notes))
    flying = watch_issues.in_flight(triage.rows, triage.room)
    owned = Upgrades([], [], frozenset(i.number for i in upgrade_issues(w)))
    directions = watch_questions.triage_directions(triage.rows) if w.agents else frozenset()
    placed = watch_issues.issue_rows(repo, triage.rows, triage.action, owned, untrusted, directions)
    branch = w.landing_branch(default_branch(repo, w.known))
    fetch_landing(w.root, branch, w.asked.fetched)
    found = [r for r in watch_issues.split_issues(placed.rows, decided=False) if r.state == ISSUES]
    found += watch_issues.relayed_rows(placed.rows, triage.rows)
    found = tier_expedite(w, found) + spec_rows(repo, w.root, branch, triage.rows)
    # spec 086: each row's impact, from one chain walk over the open issues triage read
    found = tier_impact(repo, bot, found, lambda: watch_chains.chain_starts(repo, triage.rows))
    # S-130-11: every candidate's start record, a BLOCKED one's in a row of its own that is no action
    skipped = untrusted | owned.owned | directions
    found = watch_issues.with_start(found, watch_issues.start_records(triage.rows), skipped, repo)
    if flying is not None:  # S-130-9: the agents' issues in progress under [agents] wip, no action
        found.append(made(IN_PROGRESS_ISSUES, repo, " ".join(f"#{n}" for n in flying)))
    return found


TIER_READS: dict[int, Callable[[Watch], list[WatchRow]]] = {
    1: production_rows,
    2: lane_rows,
    3: landing_rows,
    4: asked_rows,
    6: issue_rows,
}


def tier_rows(w: Watch, tier: int) -> list[WatchRow]:
    """One tier's rows (spec 046); tiers 5 and 7 are the sweep's sections, read by its own reads
    (swept_rows, #2494)"""
    if tier in TIER_READS:
        return TIER_READS[tier](w)
    kept = {*TIERS[tier], *(watch_plans.SWEPT_PLANS if tier == 7 else ())}
    return [r for r in swept_rows(w) if r.state in kept]


# -- the sweep's own reads (#2494) -----------------------------------------------------------------


def swept_release(w: Watch, branch: str) -> list[WatchRow]:
    """BOT_STALLED: the release workflow's last runs beside shipmill plan's due release, as the
    full report reads them; no work branch, milestone, tag, or PyPI read"""
    bot = bot_workflow(w.root, w.config)
    if bot is None:
        return []
    workflow, shipmill = bot
    due = bot_plan(w, branch, workflow)[0] if shipmill else None
    return watch_tiers.bot_rows(fetch_runs(w.repo, workflow), due, w.now, w.grace, workflow, w.repo)


def swept_upgrades(w: Watch, branch: str) -> list[WatchRow]:
    """UPGRADE_PENDING: the open shipmill-upgrade issues, as the full report reads them; with
    --trusted-only, one an untrusted author opened is left out (upgrade_untrusted). No hold is
    read: the gate walks only without one (D-15)"""
    if w.config is None:
        return []
    rows = upgrade_rows(w, False).rows
    if not w.asked.trusted_only:
        return rows
    numbers = [int(r.subject[1:]) for r in rows]
    untrusted = watch_reads.upgrade_untrusted(output, w.repo, numbers, w.asked.bot_login)
    return [r for r in rows if int(r.subject[1:]) not in untrusted]


def swept_upstream(w: Watch, branch: str) -> list[WatchRow]:
    """UPSTREAM_DUE: `state upstream`, only in a home repo with [product] repos (spec 038)"""
    return upstream_rows(w)


def swept_direction(w: Watch, branch: str) -> list[WatchRow]:
    """DIRECTION_PENDING: the direction's state, only with [agents] (spec 034)"""
    return direction_state(w, branch).rows


def swept_intake(w: Watch, branch: str) -> list[WatchRow]:
    """PLANS, SPEC_DUE and FEEDBACK_DUE: one `state intake` read without a goal's trigger (D-165), so a
    plan and an accepted opportunity read as the full report reads them, PLANS with no goal's PLAN_DUE, and
    S-149-8's waiting plans beside them; none while PyPI doesn't serve the plans' pinned shipmill, as the
    full report gives none then"""
    repo, bot, trusted_only = w.repo, w.asked.bot_login, w.asked.trusted_only
    try:
        shown = intake_read(w, False)
    except PypiWait:
        return []
    plans = watch_plans.plans_rows(shown, repo, bot, trusted_only).rows if w.planned else []
    found = watch_feedback.feedback_rows(shown, repo, w.now, bot, trusted_only)
    waiting = watch_plans.plans_open(shown, repo, bot, trusted_only) if w.planned else []
    return plans + [r for r in found.rows if not r.report_only] + waiting  # FEEDBACK_DUE under intake = "observe"


SWEEP_READERS: dict[str, Callable[[Watch, str], list[WatchRow]]] = {
    "release": swept_release,
    "upgrades": swept_upgrades,
    "upstream": swept_upstream,
    "direction": swept_direction,
    "intake": swept_intake,
}


def swept_rows(w: Watch) -> list[WatchRow]:
    """--sweep's rows (#2494): the rows of SWEPT, each from its read in SWEPT_READS, run once
    each, and no other read; the same rows the full report gives in those states (D-58)"""
    missing = sorted(s for s in watch_tiers.SWEPT if watch_tiers.SWEPT_READS.get(s) not in SWEEP_READERS)
    if missing:
        raise ValueError(f"no sweep read gives {', '.join(missing)}: add it to SWEPT_READS")
    branch = w.landing_branch(default_branch(w.repo, None))
    fetch_landing(w.root, branch, w.asked.fetched)
    rows: list[WatchRow] = []
    for name in dict.fromkeys(watch_tiers.SWEPT_READS[s] for s in watch_tiers.SWEPT):  # in SWEPT's order
        rows += SWEEP_READERS[name](w, branch)
    return [r for r in rows if r.state in watch_tiers.SWEPT or r.state in watch_plans.SWEPT_PLANS]


# -- the gate's snapshot (spec 103, Part 2) ---------------------------------------------------------


def snapshot_of(data: object) -> tuple[str, dt.datetime, list[str], tuple[KeptRead, ...], tuple[int, ...], list[Any]]:
    """The snapshot the gate writes: at, flags, precheck, tiers, and rows, and tier 6's readings
    beside them or not (Part 3); ValueError otherwise"""
    if not isinstance(data, dict) or not SNAPSHOT_KEYS <= set(data) <= {*SNAPSHOT_KEYS, *PATCH_KEYS}:
        raise ValueError(f"expected exactly {', '.join(sorted(SNAPSHOT_KEYS))}, and tier 6's readings or not")
    at = data["at"]
    if not isinstance(at, str):
        raise ValueError("at must be a time")
    moment = dt.datetime.fromisoformat(at)
    if moment.tzinfo is None:
        raise ValueError("at must name its UTC offset")
    flags = data["flags"]
    if not isinstance(flags, list) or not all(isinstance(f, str) for f in flags):
        raise ValueError("flags must be a list of strings")
    kept = kept_reads(data["precheck"])
    if not kept:
        raise ValueError("it holds no pre-check read, so nothing shows the forge unchanged")
    tiers = data["tiers"]
    if not isinstance(tiers, list) or not all(isinstance(t, int) and not isinstance(t, bool) for t in tiers):
        raise ValueError("tiers must be a list of tier numbers")
    if not set(tiers) <= set(TIERS):
        raise ValueError(f"tiers must be among {sorted(TIERS)}")
    rows = data["rows"]
    if not isinstance(rows, list):
        raise ValueError("rows must be a list")
    return at, moment, flags, kept, tuple(tiers), rows


@dataclass(frozen=True, slots=True)
class KeptRow(WatchRow):
    """#3818: a row read back from the gate's snapshot, which prints its line as the snapshot holds it (the
    gate writes its keys sorted, nested ones too), where a row the watch made prints its `json()`"""

    kept: Mapping[str, Any] = field(default_factory=dict, compare=False, repr=False)

    def __getitem__(self, key: str) -> object:
        return self.kept[key]

    def __iter__(self) -> Iterator[str]:
        return iter(self.kept)

    def __len__(self) -> int:
        return len(self.kept)


def snapshot_watch_row(data: Mapping[str, Any]) -> KeptRow:
    """#3818: a snapshot row, its shape checked (snapshot_row), as a row whose `json()` holds the line's keys
    and values and which prints the line as it is held; ValueError for a line no row holds so, which refuses
    the snapshot into a read of its own. It carries no field of what its detail says: no line holds them"""
    heads, impact = data.get("heads", {}), data.get("impact", [])
    if not isinstance(heads, dict) or not isinstance(impact, list):
        raise ValueError(f"a row's heads must be an object and its impact a list: {str(data)[:200]}")
    pairs = [p for p in impact if isinstance(p, list) and len(p) == 2 and all(type(n) is int for n in p)]
    if len(pairs) != len(impact) or not all(isinstance(n, str) and n.isdigit() for n in heads):
        raise ValueError(f"a row's heads are keyed by number and its impact is number pairs: {str(data)[:200]}")
    try:
        start = parse_start(data["start"]) if "start" in data else ()
    except ShipmillError as exc:
        raise ValueError(str(exc)) from None
    row = KeptRow(
        str(data["state"]),
        str(data["subject"]),
        str(data["detail"]),
        data["agent"] is True,
        tuple((int(n), str(sha)) for n, sha in heads.items()),
        None if data["fix"] is None else str(data["fix"]),
        data.get("expedite") is True,
        tuple((n, held) for n, held in pairs),
        start,
        "impact" in data,
        kept=data,
    )
    if json.dumps(row.json(), sort_keys=True) != json.dumps(dict(data), sort_keys=True):
        raise ValueError(f"a row prints otherwise than the snapshot holds it: {str(data)[:200]}")
    return row


def fresh_snapshot(
    path: Path,
    repo: str,
    flags: Sequence[str],
    now: dt.datetime,
    transport: Callable[[str, str | None], tuple[int, str | None, str]],
) -> Snapshot | str:
    """S-103-14, S-103-15: the snapshot at path when it is fresh (the JSON the gate writes, its
    at less than SNAPSHOT_FRESH before now, its flags this run's, every pre-check read it holds
    one of repo's, and each unmoved when read again through transport), else why not. The
    pre-check is read last, so a snapshot refused on its own reads nothing"""
    if not path.is_file():
        return f"no file at {path}"
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        return f"{path} can't be read: {exc}"
    try:
        at, moment, theirs, kept, tiers, listed = snapshot_of(json.loads(text))
        rows = tuple(snapshot_row(r) for r in listed)
        for row in rows:
            snapshot_watch_row(row)  # #3818: each prints as the snapshot holds it, or none is used
    except ValueError as exc:  # json.JSONDecodeError and a bad time are ones
        return f"{path} is not the snapshot the gate writes: {exc}"
    if now - moment >= SNAPSHOT_FRESH:
        return f"it was taken at {at}, 15 minutes or more ago"
    if moment > now:
        return f"it was taken at {at}, after now"
    if list(theirs) != list(flags):
        return f"it was read with other flags: {' '.join(theirs) or 'none'}, not {' '.join(flags) or 'none'}"
    other = next((k.path for k in kept if not k.path.startswith(f"repos/{repo}/")), None)
    if other is not None:  # its rows are another repo's, whatever that repo's reads say (D-16)
        return f"it read another repo: {other}"
    moved = prechecked([k.path for k in kept], kept, transport).moved
    if moved:
        more = f" and {len(moved) - 1} more" if moved[1:] else ""
        return f"the forge moved since the gate read it: {moved[0]}{more}"
    return Snapshot(at, tiers, rows)


# -- the command ------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Watched(ops.Result):
    """Whether a row needs action, the rows, incidents and holds first, and what the read has to say beside
    them. Each row is the watch's own (#3818), with the fields of what its detail says for a reader in this
    process, and prints as its `json()` line, with the keys its state has"""

    repo: str
    action: bool
    rows: tuple[WatchRow, ...]
    notes: tuple[str, ...]


def watched(repo: str, rows: Sequence[WatchRow], notes: Sequence[str] = ()) -> Watched:
    return Watched(NAME, repo, any(r.action for r in rows), tuple(rows), tuple(notes))


def now_arg(text: str) -> dt.datetime:
    """--now's value: an ISO-8601 time in UTC, 2026-12-02T08:59:59Z or +00:00 (#2023)"""
    try:
        moment = dt.datetime.fromisoformat(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"{text!r} is not an ISO-8601 time, 2026-12-02T08:59:59Z") from None
    if moment.utcoffset() != dt.timedelta(0):  # None for a naive time
        raise argparse.ArgumentTypeError(f"{text!r} is not in UTC: end it with Z or +00:00")
    return moment.astimezone(dt.UTC)


def parser_of() -> argparse.ArgumentParser:
    parser = arguments(NAME, f"Print {HELP}. Exit 1 when a row needs action.")
    parser.add_argument("name", metavar="owner/name", help="the GitHub repo")
    parser.add_argument("--repo-dir", type=Path, dest="repo", help="the same as --repo")
    parser.add_argument("--releases", type=int, default=3, help="newest version tags to check")
    parser.add_argument("--grace", type=int, default=20, help="minutes a run or an upload may take")
    parser.add_argument(
        "--tool", help="where uvx gets shipmill (default: shipmill==<the version in the plugin's plugin.json>)"
    )
    parser.add_argument("--incident-label", help="the label incidents carry (default: the config's)")
    parser.add_argument("--bot-login", help="the login shipmill's sessions write as, such as <slug>[bot]")
    parser.add_argument(
        "--trusted-only", action="store_true", help="leave untrusted issues and fork pull requests to UNTRUSTED (D-16)"
    )
    parser.add_argument(
        "--host",
        choices=HOST_SECTIONS,
        help="print only this host's rows of one section, reading nothing of the pipeline (spec 044)",
    )
    parser.add_argument(
        "--host-wide",
        action="store_true",
        help="with --host shipmill: count every keyed install on the host in PLUGIN_SHADOWING, as shipmill"
        " factory reads it; without, only those keyed on the repo's folders (#764)",
    )
    parser.add_argument(
        "--no-host",
        action="store_true",
        help="leave out the rows --host prints, which shipmill status reads on their own (#745)",
    )
    parser.add_argument(
        "--no-trends",
        action="store_true",
        help="leave out the `script trends` read, and so the DRIFT rows, of a config with [trends] (spec 078)",
    )
    parser.add_argument(
        "--role",
        action="append",
        default=[],
        metavar="NAME=FILLER[,FILLER...]",
        help="a role's resolved fillers, as `shipmill roles --flags` prints them; one per role, maintainer included"
        " (spec 036)",
    )
    parser.add_argument(
        "--tier",
        type=int,
        choices=sorted(TIERS),
        help="print only this tier's rows, as shipmill gate walks them (spec 046)",
    )
    parser.add_argument(
        "--sweep",
        action="store_true",
        help="print only the timed sections' rows, which shipmill gate reads every sweep_hours (spec 046)",
    )
    parser.add_argument(
        "--known",
        type=Path,
        metavar="FILE",
        help="with --tier: what shipmill gate's change check read already, so the tier reads none of it again",
    )
    parser.add_argument(
        "--snapshot",
        type=Path,
        metavar="FILE",
        help="the gate's snapshot.json: print its rows when it is fresh, else read the state as without it (spec 103)",
    )
    parser.add_argument(
        "--patch",
        type=Path,
        metavar="FILE",
        help="with --tier 6: the gate's snapshot.json, whose tier 6 readings `state triage --patch` reads"
        " again only for the issues that changed, and keeps (spec 103)",
    )
    parser.add_argument(
        "--fetched",
        metavar="BRANCH",
        help="the landing branch shipmill gate's tick has current in origin/BRANCH, with its tags: no fetch of it"
        " again (D-158); without it, the branch is fetched",
    )
    parser.add_argument(
        "--config",
        type=Path,
        metavar="FILE",
        help="the config the caller read, such as the gate's copy at the landing branch (#2502), read in the"
        " place of the one at origin/HEAD; docs/product.md stays the checkout's",
    )
    parser.add_argument(
        "--now",
        type=now_arg,
        metavar="TIME",
        help="the time every row's age and every check reads, an ISO-8601 time in UTC such as"
        " 2026-12-02T08:59:59Z, in place of the clock (default: now); the triage and the intake it reads keep"
        " the clock (#2023)",
    )
    return parser


def asked_of(parser: argparse.ArgumentParser, args: argparse.Namespace) -> Asked:
    """The flags as one watch's question; a combination no read takes is the parser's error"""
    try:
        asked = Asked(
            str(RepoName(args.name)),
            args.releases,
            args.grace,
            args.tool,
            args.incident_label,
            args.bot_login,
            args.trusted_only,
            args.host,
            args.host_wide,
            args.no_host,
            args.no_trends,
            tuple(args.role),
            args.tier,
            args.sweep,
            args.known,
            args.snapshot,
            args.patch,
            args.fetched,
            args.config,
        )
        _ = asked.roles  # checked before any read, so a bad flag reads nothing
    except ShipmillError as exc:
        parser.error(str(exc))
    if asked.incident_label is not None and not asked.incident_label.strip():
        parser.error("--incident-label must not be empty")
    if asked.bot_login is not None and not asked.bot_login.strip():
        parser.error("--bot-login must not be empty")
    if asked.host is not None and asked.no_host:
        parser.error("--no-host goes without --host")
    if asked.host_wide and asked.host != "shipmill":
        parser.error("--host-wide goes with --host shipmill")
    if asked.tier is not None and asked.sweep:
        parser.error("--tier and --sweep go alone")
    partial = asked.tier is not None or asked.sweep
    if partial and (asked.host is not None or asked.no_host):
        parser.error("--tier and --sweep print no host row: they go without --host and --no-host")
    if asked.known is not None and asked.tier is None:
        parser.error("--known goes with --tier")
    if asked.patch is not None and asked.tier != PATCHED_TIER:
        parser.error(f"--patch goes with --tier {PATCHED_TIER}")
    if asked.no_trends and (partial or asked.host is not None):
        parser.error("--no-trends goes with the full report: --tier, --sweep, and --host make no trends read")
    if asked.snapshot is not None and (partial or asked.host is not None):
        parser.error("--snapshot reads the gate's rows: it goes without --tier, --sweep, and --host")
    if not 1 <= asked.releases <= 20:
        parser.error("--releases must be 1..20")
    return asked


def read_known(path: Path) -> Known:
    """--known's file, refused unless it holds exactly what Known names, base_read or not"""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:  # json.JSONDecodeError is a ValueError
        raise WatchRefused(f"--known {path}: {exc}") from None
    return watch_facts.known_of(data, f"--known {path}")


@contextlib.contextmanager
def judging(repo: str) -> Iterator[None]:
    """A run's rules: an outsider by association is asked of the repo's permission read once (D-223), and
    what the item rules refuse is the watch's refusal (#3114)"""
    with permission.reading(repo):
        try:
            yield
        except item_rules.RulesFailed as failed:
            raise WatchRefused(str(failed)) from failed


def rows_of(w: Watch) -> tuple[WatchRow, ...]:
    """The rows the run asks for, incidents and holds first"""
    with judging(w.repo):
        if w.asked.sweep:
            rows = swept_rows(w)
        elif w.asked.tier is not None:
            rows = tier_rows(w, w.asked.tier)
        else:
            rows = report_rows(w)
    return tuple(watch_tiers.ordered(rows))


type Configured = Callable[[Path], Config | None]
"""The config a caller read once for the checkout, None for none, in the place of the checkout's own"""


def read(
    asked: Asked, root: Path, now: dt.datetime, home: Path | None = None, configured: Configured | None = None
) -> Watched:
    """The watch asked of the checkout at root, its config read once before any call: the checkout's, or
    --config's, or what configured gives, the config its caller read once: `status` reads it at origin/HEAD
    (#3237). home is the home folder the host's rows read, this process's when None (#3136)"""
    if asked.host is not None:  # this host's rows, which need no checkout
        found = host_rows(asked.host, asked.repo, root.resolve(), now, host_wide=asked.host_wide, home=home)
        return watched(asked.repo, found)
    top = checkout.top(root)
    config = config_of(top, asked.config) if configured is None else configured(top)
    notes: list[str] = []
    if asked.snapshot is not None:  # spec 103: the gate's rows when nothing moved since it read them
        transport = gh_transport(str(top))
        fresh = fresh_snapshot(asked.snapshot.absolute(), asked.repo, asked.flags(), now, transport)
        if isinstance(fresh, Snapshot):
            rows = tuple(snapshot_watch_row(r) for r in fresh.ordered())
            return Watched(NAME, asked.repo, fresh.action, rows, (fresh.line(),))
        notes.append(f"snapshot not used: {fresh}")
    known = None if asked.known is None else read_known(asked.known)
    w = Watch(asked, top, now, config, known, home, notes)
    reported = rows_of(w)
    keep_goals(w, reported)
    return watched(asked.repo, reported, w.notes)


type Folder = Callable[[Path], Path | None]
"""The gate's state folder of a checkout, None outside git"""


def keep_goals(w: Watch, rows: Sequence[WatchRow], folder: Folder = state_folder) -> None:
    """#3920: a run that read the goals' report whole (the full report: the weekly retro's, `status --fresh`'s)
    keeps its GOALS and PLANS rows, none when it found none, with its time beside report.json, so a later
    `status` shows them with this read's age (D-165: no gate tick reads them). Only where a gate of the repo
    keeps its records (its tick.json); elsewhere nothing is kept, as for report.json. A cache (N-2): one that
    can't be kept is a note, and the report stands"""
    if GOALS_READ not in w.whole:
        return  # a --tier or --sweep read, a host section, or a report whose goals weren't read
    try:
        state = folder(w.root)
        if state is None or not (state / TICK).is_file():
            return
        save_goals(state, KeptGoals(w.now, tuple(row for row in rows if row.state in GOALS_PART)))
    except ShipmillError as exc:
        w.notes.append(f"the goals' report isn't kept for status: {reason(exc)}")


def run(argv: Sequence[str], home: Path | None = None) -> Watched:
    parser = parser_of()
    args = parser.parse_args(argv)
    asked = asked_of(parser, args)
    return read(asked, args.repo, args.now or dt.datetime.now(dt.UTC), home)


# -- the gate's read ----------------------------------------------------------------------------------


def gate_read(
    argv: Sequence[str], env: Mapping[str, str] | None = None, known: Mapping[str, object] | None = None
) -> GateRead:
    """S-148-10, S-148-12: the gate's --tier or --sweep read, made in this process with no child
    for the watch: argv the command's words after `state watch`, as the gate's watch_words builds them,
    known what its change check read, given as a value rather than --known's file and checked as
    --known's file is (known_of; None for the sweep, and for a tier read none was given). Every command
    the read starts runs with env (the tick's read token; None: this process's own), and
    os.environ, sys.argv and the current directory stay as they were. GateReadFailed when it
    raises, with the exit code its process would have had"""
    words = list(argv)
    if "--tier" not in words and "--sweep" not in words:
        raise ValueError("gate_read reads a --tier or the --sweep")
    if "--known" in words:
        raise ValueError("gate_read takes what the change check read as known, not --known")
    with gh_call.environment(env), captured() as (_, err):
        try:
            parser = parser_of()
            args = parser.parse_args(words)
            asked = asked_of(parser, args)
            root = checkout.top(args.repo)
            config = config_of(root, asked.config)
            given = None if known is None else watch_facts.known_of(dict(known), "the change check's read")
            w = Watch(asked, root, args.now or dt.datetime.now(dt.UTC), config, given)
            rows = rows_of(w)
        except ops.Refused as exc:  # a combination the command refuses
            raise GateReadFailed(2, f"{err.getvalue()}error: {exc}\n") from exc
        except ShipmillError as exc:
            raise GateReadFailed(2, f"{err.getvalue()}error: {reason(exc)}\n") from exc
        except Exception as exc:  # noqa: BLE001 - re-raised as the read's failure, as a child's crash was (S-148-11)
            raise GateReadFailed(1, f"{err.getvalue()}{''.join(traceback.format_exception(exc))}") from exc
    return GateRead(list(rows), "".join(f"{note}\n" for note in w.notes) + err.getvalue())


@dataclass(frozen=True, slots=True)
class GateReader:
    """`gate_read` as the gate takes it: the environment its commands run with, and what its change check read"""

    env: Mapping[str, str] | None = None
    known: Mapping[str, object] | None = None

    def read(self, words: Sequence[str]) -> GateRead:
        return gate_read(words, self.env, self.known)
