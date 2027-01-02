"""`shipmill status` (specs 008 and 009, spec 169 slice 20, S-169-31): one answer about the factory (#3967). What
runs, what waits on the maintainer with the step to take, what waits on something else, what an agent can take next,
how each open goal stands, and the machinery, under one verdict.

`read` takes the settings committed at origin/HEAD through `policy.load` (#3237) and this host's gate and
sections, each read on every run, and the GitHub facts as this host keeps them, naming their age (#3843,
`ops.status_facts`). With `--fresh`, or with no gate here to keep a record, it reads those live, once, in this
process: `state watch`'s rows, `state triage`'s rows and the open pull requests. `ops.status_report` places what was
read, with nothing read there. `--section` prints one part and reads what that part needs (`NEEDS`), `--schema` prints
the JSON Schema of every form, and `--rows` gives the watch's rows alone. This host's machinery is read through the
checks `shipmill factory` prints (spec 044), each on its own (D-55). It imports nothing of the gate, and reads no
worktree (D-55, D-66)"""

import argparse
import dataclasses
import datetime as dt
import functools
import importlib.metadata
import json
import os
import re
import sys
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from functools import partial
from pathlib import Path
from typing import Any

from shipmill import cli_command, ops, policy
from shipmill.commands import arguments
from shipmill.commands.item_read import ReadSettings, cached_readings, github_reads
from shipmill.commands.state_triage import Asked as TriageAsked
from shipmill.commands.state_triage import Triage
from shipmill.commands.state_triage import read as read_triage
from shipmill.commands.state_watch import Asked as WatchAsked
from shipmill.commands.state_watch import Config as WatchConfig
from shipmill.commands.state_watch import Watched
from shipmill.commands.state_watch import read as read_watch
from shipmill.domain.author import trusted
from shipmill.domain.author import unread as unread_permission
from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate import watch_host, watch_waits
from shipmill.domain.gate.app_identity import Identity
from shipmill.domain.gate.app_tokens import BOT_IDS
from shipmill.domain.gate.checkout import Main as Main  # the gate's catch-up reads the branch the same way (#886)
from shipmill.domain.gate.gate_history import Keyed
from shipmill.domain.gate.gate_records import InFlight, Running
from shipmill.domain.gate.kept_report import Kept, KeptPull, KeptReport, KeptWalk, Open
from shipmill.domain.gate.plugin_install import GateCli
from shipmill.domain.gate.status_report import (
    DEFAULT_LIMIT,
    DefaultBranch,
    Gap,
    GapPart,
    Goal,
    LastLanded,
    Limit,
    LiveRun,
    Machinery,
    NextWork,
    Releases,
    Report,
    Section,
    StatusVerdict,
    UnplacedItems,
    WaitsOnOthers,
    WaitsOnYou,
)
from shipmill.domain.gate.status_schema import schema
from shipmill.domain.gate.triage_line import issue_of as issue_of
from shipmill.domain.gate.watch_row import WatchRow
from shipmill.domain.grammar import zoned as moment
from shipmill.domain.items import issue_origin
from shipmill.domain.items import label as label_names
from shipmill.domain.items.agent_as_person import Flagged
from shipmill.domain.items.item import MergeState
from shipmill.domain.items.item_rules import remark_verdicts
from shipmill.domain.items.kind import Kind
from shipmill.domain.items.label import Labels
from shipmill.domain.items.label_registry import PLANNED, UPGRADE
from shipmill.domain.items.listing import Listed, Listing, RecordedWaits
from shipmill.domain.items.pull_plan import goals_served
from shipmill.domain.items.triage_shown import TriageRow
from shipmill.domain.reference import ItemRef
from shipmill.domain.release.lane import Lane
from shipmill.domain.release.version import Version
from shipmill.forge import gh_call, person_reads
from shipmill.forge.agent_as_person import read as read_agent_as_person
from shipmill.forge.labelled_issues import labelled_command, parse_labelled
from shipmill.forge.landing_branch import gh_read as gh_read
from shipmill.forge.landing_branch import landing_branch
from shipmill.forge.repo_gh import RepoGh
from shipmill.forge.watch_reads import version_tags
from shipmill.host import checkout, workflow_files
from shipmill.host.claude import inspect
from shipmill.host.disk import mounts
from shipmill.host.gate_checkout import read_main as read_main
from shipmill.host.git import Git
from shipmill.host.launchd import host_run
from shipmill.host.origin_head import state_folder
from shipmill.host.processes import start_time
from shipmill.host.repo_checkout import repo_of, top_of
from shipmill.ops import status_facts
from shipmill.ops.host_checks import (
    gate_sessions,
    with_again,
)
from shipmill.ops.item_answer import direction_of
from shipmill.ops.status_items import CachedReading
from shipmill.ops.status_report import MAINTAINER_LABELS, READY_LABEL, Facts, GoalSeen, report, works
from shipmill.policy import requires, role_table
from shipmill.policy.agents import MAINTAINER, AgentsConfig, Filler, RolesConfig
from shipmill.policy.autonomy import AutonomyPolicy
from shipmill.policy.direction import GoalForm, MeasureForm
from shipmill.policy.gate_job import CHECK_FAILURES as CHECK_FAILURES
from shipmill.policy.gate_job import Gate as Gate
from shipmill.policy.gate_job import first_line as first_line
from shipmill.policy.release import Mode as ReleaseMode
from shipmill.policy.roles import GATE_MAINTAINER, LoginReader, ResolvedRole, resolve
from shipmill.policy.table import CONFIG_PATH, raw
from shipmill.policy.triage_settings import TriageSettings
from shipmill.policy.upgrade_catalogue import pending
from shipmill.policy.upgrade_issue import Offer, offers
from shipmill.policy.workflows_major import Workflows, WorkflowsMajor
from shipmill.store import watch_host as watch_files
from shipmill.store.app_files import BotIds
from shipmill.store.cache import kept_facts, read_listing, recorded_waits
from shipmill.store.files import kept_in
from shipmill.store.gate_job import (
    gate_cli_of,
    gate_of,
    with_tick,
)
from shipmill.store.gate_records import HANDED, PRUNE, TICKS, in_flight_of, load_prune
from shipmill.store.gates import app_login
from shipmill.store.kept_facts import kept_items, load_kept, load_open
from shipmill.store.kept_report import load_goals, save_report
from shipmill.store.launches import RECORD, load_launches
from shipmill.store.live_sessions import running_of
from shipmill.store.precheck import load_prechecks, load_titles
from shipmill.store.session_waits import DECISIONS, load_decisions
from shipmill.store.token_files import TokenFiles

NAME = "status"
HELP = "say what runs, what waits on you and what comes next, and whether the factory is stuck (specs 008, 009)"

type Runner = gh_call.Execute
"""Runs one command, as `forge.gh_call` runs gh"""


# -- reading -------------------------------------------------------------------------------


def maintainer_of(roles: Sequence[ResolvedRole]) -> tuple[Filler, ...]:
    """S-094-4: who fills spec 036's maintainer role among the resolved roles, which
    roles.resolve always gives first; none when the roles name no maintainer"""
    return next((r.fillers for r in roles if r.name.value == MAINTAINER), ())


def head_branch(raw: Mapping[str, Any]) -> str | None:
    """A pull request's head branch as gh pr list gave it; None when the read gave none"""
    found = raw.get("headRefName")
    if found is not None and (not isinstance(found, str) or not found):
        raise ShipmillError(f"gh pr list gave #{raw['number']} a headRefName that is no branch: {found!r}")
    return found


def cross_repo(raw: Mapping[str, Any]) -> bool:
    """A pull request whose head is in another repo, as gh pr list gave it; a read that gave none
    reads False, its branch unread too, so no stack branches from it either way"""
    found = raw.get("isCrossRepository", False)
    if not isinstance(found, bool):
        raise ShipmillError(f"gh pr list gave #{raw['number']} an isCrossRepository that is no boolean: {found!r}")
    return found


def merge_state(raw: Mapping[str, Any]) -> MergeState:
    """A pull request's mergeStateStatus as gh pr list gave it, one of GitHub's (spec 166 Part 5 step 10)"""
    found = raw.get("mergeStateStatus")
    try:
        return MergeState(str(found))
    except ValueError:
        given = f"#{raw['number']} a mergeStateStatus GitHub doesn't give: {found!r}"
        raise ShipmillError(f"gh pr list gave {given}") from None


def read_pulls(repo: str, run: Runner | None = None, pause: Callable[[float], None] | None = None) -> list[KeptPull]:
    """The open pull requests, with their labels in the same read (spec 040's shipmill-ready,
    D-153's role:maintainer or human, spec 130's needs-decision) and the head the start
    predicate's stack clause reads (spec 130); a head the read gave no branch of is none a stack
    can branch from, so the blocker clause holds what waits on it"""
    fields = "number,title,body,isDraft,mergeStateStatus,baseRefName,labels,headRefName,isCrossRepository"
    cmd = ["gh", "pr", "list", "-R", repo, "--json", fields, "-L", "1000"]
    found = json.loads(gh_read(cmd, run, "gh pr list", pause))
    pulls = []
    for p in found:
        labels = Labels.of(str(name["name"]) for name in p["labels"])  # S-151-4: one comparison, case-blind
        pulls.append(
            KeptPull(
                int(p["number"]),
                bool(p["isDraft"]),
                merge_state(p),
                str(p["baseRefName"]),
                READY_LABEL in labels,
                any(name in labels for name in MAINTAINER_LABELS),
                label_names.NEEDS_DECISION in labels,
                head_branch(p),
                cross_repo(p),
                p.get("title"),
                goals_served(str(p.get("body") or ""), cross_repo(p)),
            )
        )
    return pulls


@dataclass(frozen=True, slots=True)
class Config:
    """The config committed at origin/HEAD (#3237), never the working tree's: its text and its
    settings, read once through `policy.load`, which refuses a key it doesn't know (D-224); both None
    when origin/HEAD has no config"""

    text: str | None
    settings: policy.Settings | None

    @property
    def agents(self) -> AgentsConfig | None:
        return None if self.settings is None else self.settings.agents

    def raw(self) -> Mapping[str, Any]:
        """Its tables as the file writes them, which spec 014's pending upgrades read"""
        return {} if self.text is None else raw(self.text, str(CONFIG_PATH))

    @property
    def mode_set(self) -> bool:
        """[agents] names mode (D-20)"""
        table = self.raw().get("agents")
        return isinstance(table, Mapping) and "mode" in table

    def watched(self, root: Path) -> WatchConfig | None:
        """As the watch takes the config its caller read"""
        if self.settings is None:
            return None
        agents = self.raw().get("agents")
        return WatchConfig(root / CONFIG_PATH, self.settings, agents if isinstance(agents, Mapping) else None)


def config_at(root: Path, ref: str = checkout.ORIGIN_HEAD) -> Config:
    """The config committed at ref, origin/HEAD for status (#3237), as `autonomy` and `window` read it:
    a checkout behind origin reports origin's autonomy and fixes. A ref the checkout lacks is refused,
    naming the commands that set it; a config `policy.load` can't read is refused, naming the key"""
    text = checkout.text_at(root, ref)
    return Config(None, None) if text is None else Config(text, policy.load(text, f"{CONFIG_PATH} at {ref}"))


def read_upgrades(
    repo: str,
    config: Config,
    run: Runner | None = None,
    workflows: Workflows = dict,
    running: Callable[[], Version] = requires.running,
) -> tuple[Offer, ...]:
    """Spec 014: the config's pending upgrades, less the declined ones, each with its open
    shipmill-upgrade issue; GitHub is read only when one is pending. workflows are the repo's own, at the commit the
    config was read at"""
    tables = config.raw()
    if not tables:
        return ()
    major = WorkflowsMajor.of(running(), workflows)
    if not pending(tables) and (major is None or not major.pending):
        return ()
    cmd = ["gh", *labelled_command(UPGRADE), "-R", repo]
    return offers(tables, parse_labelled(gh_read(cmd, run, "gh issue list")), major)


# -- what each part of the answer needs -----------------------------------------------------

ITEM_PARTS = frozenset({Section.WAITS_ON_YOU, Section.WAITS_ON_OTHERS, Section.NEXT})


@dataclass(frozen=True, slots=True)
class Needs:
    """#3967: what one run reads: everything for the whole answer, and for `--section` what that part is made of"""

    section: Section | None = None

    def _of(self, *parts: Section) -> bool:
        return self.section is None or self.section in parts

    @property
    def pipeline(self) -> bool:
        """The watch's rows, kept or live: all but the last landed, which the gate's record gives, and the default
        branch, which the open items' list does"""
        return self.section not in (Section.LAST_LANDED, Section.DEFAULT_BRANCH)

    @property
    def items(self) -> bool:
        """The open items, one by one"""
        return self._of(*ITEM_PARTS, Section.GOALS)

    @property
    def listed(self) -> bool:
        """#3992: the open items' list: how each pull request and the default branch stand, and who opened each item
        (#4016)"""
        return self._of(*ITEM_PARTS, Section.DEFAULT_BRANCH)

    @property
    def runs(self) -> bool:
        """#3992: what a workflow run says: that it runs"""
        return self._of(Section.RUNNING)

    @property
    def maintainer(self) -> bool:
        """Who the maintainer is, which can take a read of the host's gh login: whose step a parked pull request is, and
        that an item they opened is no outsider's (#4016)"""
        return self._of(*ITEM_PARTS)

    @property
    def goals(self) -> bool:
        """The direction's open goals: one whose date passed since the kept read is work of next too (#4005), and a
        step's `serves` may miss one of them (#4016)"""
        return self._of(Section.GOALS, Section.NEXT, Section.WAITS_ON_YOU)

    @property
    def machinery(self) -> bool:
        return self._of(Section.MACHINERY)

    @property
    def upgrades(self) -> bool:
        """The config's upgrades on offer: a notice each, and an issue of one that is nobody's step"""
        return self._of(Section.MACHINERY, *ITEM_PARTS)

    @property
    def landed(self) -> bool:
        return self._of(Section.LAST_LANDED)

    @property
    def cached(self) -> bool:
        """The item cache's facts of each open item: the goals it serves, and when its question was asked"""
        return self._of(Section.GOALS, Section.WAITS_ON_YOU, Section.NEXT)

    @property
    def questions(self) -> bool:
        """#4015: since when each question waits"""
        return self._of(Section.WAITS_ON_YOU)

    @property
    def sessions(self) -> bool:
        """The gate's sessions, which say what runs and which next item one works on"""
        return self._of(Section.RUNNING, Section.WAITS_ON_YOU, Section.NEXT, Section.MACHINERY)

    @property
    def host_sections(self) -> tuple[str, ...]:
        """#745: this host's rows, a check each. The steps that wait on the maintainer need of the installs only
        the ones that hide the user's own, whose read compares no release"""
        found = ("sessions",) if self.sessions else ()
        if self.machinery:
            return (*found, "shipmill")
        return (*found, "plugin") if self._of(Section.WAITS_ON_YOU) else found

    def gaps(self, found: Sequence[Gap]) -> tuple[Gap, ...]:
        """#4016: those of found that leave what is asked incomplete"""
        return tuple(gap for gap in found if self._of(*gap.sections))


# -- this host's gate records ---------------------------------------------------------------


def host_gate(
    repo: str, config: Config, host: Host, state: Path | None, check: Callable[[int, Path], Identity], needs: Needs
) -> Gate:
    """The gate as the picture reads it: [agents] of the config at origin/HEAD, the job on this
    host, the App check, the gate's own CLI against the latest release (S-031-17), its last prune
    (S-045-11), tick and sweep (S-048-13); each part that can't be read is its check's error. The App check, over the
    network, and the CLI's record are the machinery's alone (#3967)"""
    gate = gate_of(
        repo,
        config.agents,
        config.mode_set,
        host.home,
        host.platform,
        host.run,
        check if needs.machinery else None,
        host.uid,
        partial(inspect, uid=host.uid),
    )
    if needs.machinery:
        try:
            gate = dataclasses.replace(gate, cli=host.gate_cli(repo, state, host.home))
        except CHECK_FAILURES as exc:  # S-044-4: the shipmill check's error, not the report's end
            gate = dataclasses.replace(gate, cli_error=first_line(exc))
    try:
        gate = dataclasses.replace(gate, prune=None if state is None else load_prune(state / PRUNE))
    except CHECK_FAILURES as exc:
        gate = dataclasses.replace(gate, prune_error=first_line(exc))
    return with_tick(gate, state)


# -- the command ----------------------------------------------------------------------------


type Settle = Callable[[Path, str], person_reads.PersonReads]
"""Whose the GitHub reads of a checkout's command are (spec 112)"""


def settle(top: Path, repo: str) -> person_reads.PersonReads:
    return person_reads.settled(top, repo, state_folder(top), os.environ, Path.home(), TokenFiles())


def app_checks(repo: str, state: Path | None, home: Path) -> tuple[Callable[[int, Path], Identity], LoginOf]:
    """The App check the picture reads as (spec 005) and the App bot's login, each signed at the call
    (#694) and reading the gate's cached bot ids (#1034)"""
    from shipmill.domain.gate.app_tokens import BOT_IDS
    from shipmill.forge.app_api import UrllibApi
    from shipmill.forge.app_installation import app_check, app_login
    from shipmill.host.app_key import Openssl
    from shipmill.store.app_files import BotIds

    api, signer = UrllibApi(), Openssl()

    def check(app_id: int, key: Path) -> Identity:
        bots = BotIds((state or home) / BOT_IDS, write=False)
        return app_check(repo, key, home, signer, api, bots=bots)(app_id)

    return check, app_login(signer, api)


type LoginOf = Callable[[int, Path], str | None]
"""The App bot's login, given the App's id and key"""

type Watch = Callable[[WatchAsked, Path, dt.datetime, WatchConfig | None], Watched]
"""`state watch`'s read in this process, with the config status read"""


def watch(asked: WatchAsked, top: Path, now: dt.datetime, config: WatchConfig | None) -> Watched:
    """The watch's report, or one host section, read with the config status read at origin/HEAD (#3237)"""
    return read_watch(asked, top, now, configured=lambda _: config)


def open_items(repo: str, top: Path, recorded: Mapping[int, RecordedWaits]) -> Listing:
    """The open items' list read (spec 123), with the waits the item cache records (D-242)"""
    return github_reads(top, lambda: None).listing(repo, recorded)


@dataclass(frozen=True)
class Host:
    """What status reads besides the checkout, each a parameter a test passes (D-208): the home
    folder, the platform, the user's id, the host's login and the gate's SHIPMILL_MAINTAINER for the
    roles (S-036-5, #1314), whose reads they are (spec 112), the App's checks, the reads it makes in
    this process (the watch, its host sections, triage), the gate's CLI record, the installed CLI's
    version, the clock, and the runner of the launchd and sysctl reads"""

    home: Path = field(default_factory=Path.home)
    platform: str = sys.platform
    uid: int = field(default_factory=os.getuid)
    login: LoginReader | None = None
    maintainer: str = field(default_factory=lambda: os.environ.get(GATE_MAINTAINER, ""))
    settle: Settle = settle
    apps: Callable[[str, Path | None, Path], tuple[Callable[[int, Path], Identity], LoginOf]] = app_checks
    watch: Watch = watch
    listing: Callable[[str, Path, Mapping[int, RecordedWaits]], Listing] = open_items
    mounts: Callable[[], str] = mounts
    triage: Callable[[TriageAsked, Path, dt.datetime], Triage] = read_triage
    gate_cli: Callable[[str, Path | None, Path], GateCli | None] = gate_cli_of
    cli: Callable[[], str] = lambda: importlib.metadata.version("shipmill")
    now: Callable[[], dt.datetime] = lambda: dt.datetime.now(dt.UTC)
    run: Runner = host_run
    gh: Runner | None = None  # what runs every gh call in the place of gh (#3141); None: gh itself
    git_env: Mapping[str, str] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class Status(ops.Result):
    """The whole answer (spec 009, D-201), as `domain.gate.status_schema` describes it field by field. `action`,
    whether something waits to be done, sets exit 1"""

    repo: str
    verdict: StatusVerdict
    summary: str
    action: bool
    running: tuple[LiveRun, ...]
    waits_on_you: WaitsOnYou
    waits_on_others: WaitsOnOthers
    next: NextWork
    goals: tuple[Goal, ...]
    last_landed: LastLanded | None
    releases: Releases
    machinery: Machinery
    complete: bool
    unread: tuple[Gap, ...]
    folded: int
    unplaced: UnplacedItems
    default_branch: DefaultBranch
    skipped: tuple[Gap, ...]
    oldest_fact_at: dt.datetime | None

    @classmethod
    def of(cls, found: Report, limit: Limit) -> Status:
        """found with at most limit items in each group; the verdict and the totals are of all of them"""
        cut = found.cut(limit)
        parts = {f.name: getattr(cut, f.name) for f in dataclasses.fields(cls) if f.name not in ("ok", "command")}
        return cls(command=NAME, **parts)


@dataclass(frozen=True, slots=True)
class StatusSection(ops.Result, Keyed):
    """`--section`: one part of the whole answer, printed under its own name, with the totals the whole answer gives.
    It carries no verdict, since the reads a verdict needs weren't made"""

    repo: str
    section: Section
    value: object
    complete: bool
    unread: tuple[Gap, ...]
    skipped: tuple[Gap, ...]
    oldest_fact_at: dt.datetime | None

    def record(self) -> dict[str, object]:
        found = {"ok": self.ok, "command": self.command, "repo": self.repo, self.section.value: self.value}
        return found | {
            "complete": self.complete,
            "unread": self.unread,
            "skipped": self.skipped,
            "oldest_fact_at": self.oldest_fact_at,
        }

    @classmethod
    def of(cls, found: Report, section: Section, limit: Limit) -> StatusSection:
        needs = Needs(section)
        unread, skipped = needs.gaps(found.unread), needs.gaps(found.skipped)
        complete = not unread and not (section in ITEM_PARTS and found.unplaced.total)
        value = getattr(found.cut(limit), section.value)
        return cls(NAME, found.repo, section, value, complete, unread, skipped, found.oldest_fact_at)


@dataclass(frozen=True, slots=True)
class StatusSchema(ops.Result):
    """`--schema`: the JSON Schema every form of the answer validates against"""

    schema: Mapping[str, object]


@dataclass(frozen=True, slots=True)
class StatusRows(ops.Result):
    """`--rows`: the watch's rows, this host's included, as `state watch` prints them, whether one
    needs action, and what the read had to say beside them"""

    repo: str
    action: bool
    rows: tuple[Mapping[str, object], ...]
    notes: tuple[str, ...]


@dataclass(frozen=True)
class Asked:
    """What one status run is asked: the repo, owner/name, else the checkout's GitHub origin,
    whether it gives the watch's rows alone, whether it reads everything live (#3843), the one part it
    prints, and how many items of each group (#3967)"""

    repo: str | None = None
    rows: bool = False
    fresh: bool = False
    section: Section | None = None
    limit: Limit = DEFAULT_LIMIT


def bot_login(repo: str, agents: AgentsConfig | None, host: Host, login: LoginOf, notes: list[str]) -> str | None:
    """#311: the App bot's login for a read the App check gave none (`--rows`, or a failed check),
    as `store.gates.app_login` reads it by the config's app_id; one that can't be read is a note, and
    the questions read unanswered"""

    def read(app_id: int, key: Path) -> str | None:
        try:
            return login(app_id, key)
        except ShipmillError as exc:
            notes.append(f"the App's bot login is unknown, so its questions read unanswered: {exc}")
            return None

    return app_login(repo, None if agents is None else agents.app_id, host.home, host.platform, read)


@dataclass(frozen=True, slots=True)
class Found:
    """What the answer is drawn from, read live or put together from what this host keeps (#3843): the watch's rows
    without this host's sections, triage's rows, the open pull requests, the items an agent wrote as a person, the
    parts no read covers, when the oldest part was read, and the open items no kept read has placed yet (#3235)"""

    rows: tuple[WatchRow, ...] = ()
    issues: Sequence[TriageRow] = ()
    pulls: Sequence[KeptPull] = ()
    people: Flagged | None = None
    unread: tuple[Gap, ...] = ()
    oldest: dt.datetime | None = None
    unplaced: tuple[int, ...] = ()
    goals_read: dt.datetime | None = None  # #3993: when the kept goals' report was read; None: a read of now
    trusted_only: bool = False  # #4027: triage's read gives each outsider's issue as UNTRUSTED
    apart: Mapping[int, status_facts.PullPlace] = field(default_factory=dict)  # #4040: placed by the item cache


def gate_here(gate: Gate, state: Path | None) -> bool:
    """Whether a gate of the repo runs on this host and keeps its record: its last tick's, and on a Mac its
    launchd job, one that can't be read included, since that is the gate check's error (S-044-4)"""
    if state is None or (gate.tick is None and gate.tick_error is None):
        return False
    return not gate.launchd or gate.job_error is not None or (gate.job is not None and gate.job.loaded)


def dead_sessions(repo: str, gate: Gate) -> tuple[WatchRow, ...]:
    """GATE_SESSIONS_DEAD (#500) as the full report reads it, from the gate's log as it is now"""
    log = None if gate.job is None else gate.job.files.log
    if log is None or not log.is_file():
        return ()
    text = log.read_text(encoding="utf-8", errors="replace")
    return tuple(watch_host.dead_rows(watch_host.gate_label(repo), text, str(log), os.getuid()))


RETRY_HOURS = 24  # [agents] retry_hours' default, for a repo without [agents]


def gate_waits(repo: str, gate: Gate, state: Path, host: Host, now: dt.datetime) -> tuple[WatchRow, ...]:
    """What this host's own files say the gate waits on, as the full report reads them: its idle hands
    (spec 061), the pauses of its credential and of the host (specs 089 and 095), and its hands in backoff or
    without GitHub. An ended hand not yet marked idle isn't here: that takes a GitHub read (#2085)"""
    plist = watch_files.gate_plist(repo, host.home)
    args = plist.get("ProgramArguments") if plist else None
    job = [str(a) for a in args] if isinstance(args, list) else []
    pauses = watch_files.pauses_folder(watch_files.gate_environ(plist, gh_call.environ()), host.home)
    key, named = watch_files.key_file(job), watch_files.token_named(job)
    token = watch_files.token_file(job, host.home) if key is None else key
    credential = watch_files.credential_name(token, named, key is not None)
    hands, last = watch_files.hands_of(state / HANDED), watch_files.launch_record(state / "gate.json")
    days, retry = (0, RETRY_HOURS) if gate.agents is None else (gate.agents.idle_days, gate.agents.retry_hours)
    paused: list[WatchRow] = []
    if credential is not None:
        found = watch_files.pause_record(pauses / f"{credential}.json")
        paused = watch_waits.paused_rows(credential, found, token, retry, now, key=key is not None)
    hosted = watch_files.host_pauses(pauses.parent.parent / watch_files.HOST_PAUSES)
    return (
        *watch_waits.idle_rows(hands, now, days, {}, dt.timedelta(hours=retry)),
        *paused,
        *watch_waits.host_paused_rows(hosted),
        *(watch_waits.retry_rows(hands, last, now) if hands else []),
        *watch_waits.no_github_rows(hands, last, state),
    )


def checked_tag(git: Git, top: Path, walk: KeptWalk | None) -> str | None:
    """The newest version tag there was at the walk, the one it looked for on PyPI"""
    if walk is None:
        return None
    tags = version_tags(lambda argv, _: git.run(*argv[1:]), top)
    return next((tag.name for tag in tags if tag.created <= walk.at), None)


def with_open(kept: Kept, repo: str, top: Path, state: Path, login: str | None, host: Host, notes: list[str]) -> Kept:
    """kept with the open items' list, read once from GitHub when the item cache keeps none (D-211), as after a
    write, which drops it, and kept there for the next reader. A read that fails is a note: the rest still answers"""
    if kept.open is not None:
        return kept
    began = host.now()
    try:
        recorded = recorded_waits(state, repo, login)
        found = read_listing(state, repo, login, lambda: host.listing(repo, top, recorded), host.now, host.mounts)
    except ShipmillError as exc:
        notes.append(f"the open items weren't listed, so one closed since may still show: {first_line(exc)}")
        return kept
    try:
        listed = load_open(state, repo, host.mounts)
    except ShipmillError as exc:  # the list was read all the same, and answers this run
        notes.append(f"the item cache can't be read, so each run lists the open items again: {first_line(exc)}")
        listed = None
    return dataclasses.replace(kept, open=listed or Open(began, found.listing, {}))


def listed_now(
    repo: str, top: Path, state: Path | None, login: str | None, host: Host, notes: list[str]
) -> Open | None:
    """#3992: the open items' list read for a live answer: how the pull requests and the default branch stand now.
    Where a gate keeps records in state it is kept there, so a later run from them never shows an older one. A read
    that fails is a note and a part unread: the rest still answers (D-55)"""
    began = host.now()
    try:
        if state is None:
            return Open(began, host.listing(repo, top, {}), {})
        recorded = recorded_waits(state, repo, login)
        found = read_listing(state, repo, login, lambda: host.listing(repo, top, recorded), host.now, host.mounts)
        return Open(began, found.listing, {})
    except ShipmillError as exc:
        notes.append(f"the open items weren't listed, so no pull request's checks are known: {first_line(exc)}")
        return None


def oldest_of(oldest: dt.datetime | None, health: Open | None) -> dt.datetime | None:
    """#3992: the age of the answer, the open items' list counted even where a later full read covers its items:
    the checks it says are as old as it is"""
    return min((at for at in (oldest, None if health is None else health.at) if at is not None), default=None)


JOURNAL_TAIL = 256 * 1024  # #3943: the bytes at the end of ticks.jsonl read for the newest in-flight record


def kept_flight(gate: Gate, state: Path | None) -> tuple[InFlight, dt.datetime | None] | None:
    """#3943: the newest in-flight record the gate kept (spec 048), with the last landed pull request, and when it was
    written: the tick's (`ticked_flight`), or precheck.json's flight when its change check, at `checked`, is newer and
    read a landing (#4032). A tick writes in_flight on QUIET alone, so on a busy gate the tick's lags for hours, while
    every change check keeps its flight, whatever the tick then did"""
    ticked = ticked_flight(gate, state)
    kept = None if state is None else load_prechecks(state)
    if kept is None or kept.checked is None or kept.flight is None or kept.flight.landed is None:
        return ticked
    if ticked is not None and ticked[1] is not None and ticked[1] >= kept.checked:
        return ticked
    return kept.flight, kept.checked


def ticked_flight(gate: Gate, state: Path | None) -> tuple[InFlight, dt.datetime | None] | None:
    """#3943: the newest in-flight record a tick kept: tick.json's, else that of the newest ticks.jsonl line within
    its last JOURNAL_TAIL bytes that holds one, as `shipmill history` reads each tick, and when that tick started
    (#4028), None for a line without it; None without one. A line this release can't read is passed over: the journal
    is the gate's, and a cut first line is the tail's edge"""
    if gate.tick is not None and gate.tick.in_flight is not None:
        return gate.tick.in_flight, gate.tick.at
    path = None if state is None else state / TICKS
    if path is None or not path.is_file():
        return None
    with path.open("rb") as handle:
        size = handle.seek(0, os.SEEK_END)
        handle.seek(max(size - JOURNAL_TAIL, 0))
        lines = handle.read().decode("utf-8", errors="replace").splitlines()
    for line in reversed(lines[1:] if size > JOURNAL_TAIL else lines):
        try:
            data = json.loads(line)
            if not isinstance(data, dict) or (found := in_flight_of(data.get("in_flight"))) is None:
                continue
            return found, moment(data["at"], "at") if "at" in data else None
        except ValueError:  # json.JSONDecodeError is one, and so is a record of another form
            continue
    return None


def launched_now(state: Path, rows: Sequence[WatchRow], now: dt.datetime) -> tuple[Running, ...]:
    """#3943: the gate's sessions running now, for a tick that names none: gate.json's headless launches whose
    process runs (D-17), else its sessions `claude agents` lists as busy, working or blocked, each with the item
    and the minutes of the newest launch when that is its own"""
    launches = load_launches(state / RECORD)
    every = () if launches is None else (launches.newest, *launches.others)
    headless = tuple(running_of(launch, state, now) for launch in every if launch.runs(start_time))
    if headless:
        return headless
    ours = {launch.session: Running(launch.session, launch.item, launch.minutes(now), None) for launch in every}
    working = [r.subject for r in gate_sessions(rows) if works(r)]
    return tuple(ours.get(session, Running(session, None, None, None)) for session in working)


def known_bot(gate: Gate, agents: AgentsConfig | None, state: Path | None, home: Path) -> str | None:
    """#3943: the App bot's login a question is read by: the App check's, else `<slug>[bot]` from the slug the gate's
    bot-id cache keeps for [agents] app_id (#1034), as the App check reads that cache, with no GitHub call; None
    without an app_id or a slug kept for it, or with a cache that can't be read, which the App check reports"""
    if gate.login is not None:
        return gate.login
    app_id = None if agents is None else agents.app_id
    if app_id is None:
        return None
    try:
        kept = BotIds((state or home) / BOT_IDS, write=False).load().get(app_id)
    except ShipmillError:
        return None
    return None if kept is None else f"{kept[0]}[bot]"


@dataclass(frozen=True, slots=True)
class Cached:
    """What the item cache keeps of the open items, read with no call to GitHub (D-211): when each one's open question
    was asked (#3943), the goals an issue's newest trusted verdict names (#3967), and why the cache couldn't be read"""

    asked: Mapping[int, dt.datetime] = field(default_factory=dict)
    serves: Mapping[int, tuple[str, ...]] | None = None
    error: str | None = None


def item_readings(
    repo: str,
    top: Path,
    state: Path | None,
    opened: Open | None,
    bot: str | None,
    settings: policy.Settings | None,
    roles: Sequence[str],
    host: Host,
    notes: list[str],
) -> Mapping[int, CachedReading]:
    """#4040 (S-009-66): each open item's state and holder as `items show` derives them, from the facts the item cache
    in state keeps of the kept listing's open items and of what they reach, with the gate's record (`tick.json`,
    `handed.json`), read as it is, with no GitHub call (D-211, S-009-69). None without a cache or a listing; a cache
    that can't be read, or rules that ask for what it doesn't keep, are a note, and the walk's record places every
    item as before (D-55)"""
    if state is None or opened is None or not kept_in(state):
        return {}
    read = ReadSettings() if settings is None else ReadSettings.of(settings)
    try:
        return cached_readings(
            state, top, repo, opened.listing, bot, read, roles, host.now, host.mounts(), notes.append
        )
    except (ShipmillError, OSError) as exc:
        notes.append(f"the item cache's states weren't read, so the walk placed each item: {first_line(exc)}")
        return {}


def cached(state: Path | None, repo: str, numbers: Sequence[int], bot: str | None, host: Host) -> Cached:
    """The cache's facts of the items of numbers; one it keeps no facts of is left out"""
    if state is None or not kept_in(state):
        return Cached()
    kept = kept_facts(state, [ItemRef(repo, n) for n in numbers], host.mounts())
    if kept.error is not None:
        return Cached(error=kept.error)
    asked, serves = {}, {}
    for ref, facts in kept.facts.items():
        at = status_facts.asked_at(facts, bot)
        if at is not None:
            asked[ref.number] = at
        if facts.pull is not None:  # its plan's goals come with its row's time (`status_facts.pull_of`)
            continue
        verdicts = remark_verdicts(facts.comments, bot)
        serves[ref.number] = tuple(str(goal) for goal in verdicts[-1].verdict.serves) if verdicts else ()
    return Cached(asked, serves)


def first_seen(state: Path, notes: list[str]) -> dict[int, dt.datetime]:
    """#4015: when a tick of the gate here first saw each question wait (S-005-12), a little after it was asked, for a
    question the item cache has no time of. A record that can't be read is a note (D-55)"""
    try:
        return {number: wait.since for number, wait in load_decisions(state / DECISIONS).items()}
    except (ShipmillError, OSError) as exc:
        notes.append(f"the gate's record of the questions wasn't read, so one may have no date: {first_line(exc)}")
        return {}


def direction_goals(git: Git, repo: str) -> tuple[GoalSeen, ...]:
    """The open goals of docs/product.md at origin/HEAD, with no read of GitHub; none without the file, as in a
    component, whose product's home keeps them. One that breaks its grammar is refused"""
    direction = direction_of(repo, lambda path: git.show(checkout.ORIGIN_HEAD, path))
    found = []
    for item in () if direction is None else direction.goals:
        form = item.form
        if isinstance(form, MeasureForm):
            found.append(GoalSeen(str(item.id), form.held, measure=True))
        elif isinstance(form, GoalForm):
            if form.end is None:
                found.append(GoalSeen(str(item.id), form.outcome, form.by.text))
        else:
            found.append(GoalSeen(str(item.id), item.text))
    return tuple(found)


def outsiders(
    listed: Mapping[int, Listed],
    bot: str | None,
    maintainer: Sequence[Filler],
    read: Mapping[int, str] | None = None,
    trusted_only: bool = False,
) -> dict[int, bool]:
    """#4016: whether an outsider opened each item. read: the state triage's read gave each issue, which
    issue_origin.origin decides first: UNTRUSTED is an outsider's, a kind's own state shipmill's, AUTHOR_UNKNOWN
    nobody's known, and where that read was trusted_only, so that every outsider's reads UNTRUSTED (D-267), any other
    state is no outsider's. An item no state says it of is read from the open items' list, which has its author
    (D-16), with no read of the author's permission, which would take a call each (D-223): a member whose membership
    is private reads as an outsider, unless they are the maintainer. That list has no body, so an issue of the
    workflows' Bot is left out, as is an App's item while the App's own login isn't known here"""
    mine = {str(filler).removeprefix("@").casefold() for filler in maintainer}
    mine |= set() if bot is None else {bot.casefold()}
    states = {} if read is None else read
    found = {}
    for number, item in listed.items():
        author, state = item.author, states.get(number)
        if state == issue_origin.AUTHOR_UNKNOWN:
            continue
        if state is not None and (trusted_only or state in issue_origin.STATES | {"UNTRUSTED"}):
            found[number] = state == "UNTRUSTED"
            continue
        if author is None or (author.bot and bot is None):
            continue
        wrote = issue_origin.Wrote(author.login, author.association.value, author.bot)
        if wrote.workflow and item.kind is Kind.ISSUE:
            continue
        known = author.login.casefold() in mine
        found[number] = not (known or trusted(author.association, author.login, author.bot, unread_permission))
    return found


# how a part `status_facts` names is said to be missing (#4016)
UNREAD_PARTS: Mapping[str, tuple[GapPart, ...]] = {
    status_facts.FULL_READ: (GapPart.GOALS_REPORT, GapPart.WATCH_REST),
    status_facts.GOALS_READ: (GapPart.GOALS_REPORT,),
    status_facts.REST_READ: (GapPart.WATCH_REST,),
}


def from_kept(
    repo: str,
    kept: Kept,
    loop: Sequence[WatchRow],
    tag: str | None,
    readings: Mapping[int, CachedReading] | None = None,
) -> Found:
    """#3843: the answer's facts from what this host keeps. loop: the rows of the gate's own files, read now;
    tag: `checked_tag`; readings: each open item's as the item cache gives it (#4040, `item_readings`)"""
    shown = status_facts.together(repo, kept, tag, readings)
    unread = tuple(Gap.of(one) for part in shown.parts if part.at is None for one in UNREAD_PARTS[part.name])
    oldest = min((part.at for part in shown.parts if part.at is not None), default=None)
    return Found(
        (*shown.rows, *loop),
        shown.issues,
        shown.pulls,
        shown.people,
        unread,
        oldest,
        shown.unplaced,
        shown.goals_at,
        shown.trusted_only,
        shown.apart,
    )


def read(asked: Asked, root: Path, host: Host | None = None) -> Status | StatusSection | StatusRows:
    """The answer for the checkout at root's repo, one part of it, or with `rows` the watch's rows alone, always read
    live. #3843: its GitHub facts are what this host keeps (the last full read, the gate's walk, sweep and
    triage readings, the item cache), unless `fresh` asks for the full live read or no gate
    here keeps a record; a whole live read is kept for the next run where a gate runs. The settings are read once, at
    origin/HEAD (#3237), and the roles from them as the gate's reads take them (S-036-5); every GitHub read is
    run as `host.settle` says (spec 112). Each part of this host's machinery is read on every run that prints it, and
    one that can't be read is its check's error, never the report's end (D-55)"""
    host = host or Host()
    top, git = top_of(root, host.git_env, NAME)
    repo = repo_of(top, git, asked.repo, NAME)
    needs = Needs(asked.section)
    config = config_at(top)
    settings, agents = config.settings, config.agents
    # the host's own login, whoever the reads below run as (spec 112): its environment is given, never a block's
    login = host.login or RepoGh(top, environ=dict(os.environ)).login

    @functools.cache
    def roles() -> tuple[ResolvedRole, ...]:
        """Read when a part needs them: one that names nobody takes a read of the host's gh login"""
        return resolve(RolesConfig() if agents is None else agents.roles, login, host.maintainer)

    if needs.section is None or asked.rows:  # S-036-4: a login that can't be read is refused before any other read
        roles()
    reads = host.settle(top, repo)
    if reads.line is not None:  # S-112-20: they fell back to the host, one line on stderr, as `goals report` says it
        print(reads.line, file=sys.stderr)
    notes: list[str] = []
    now = host.now()
    state = state_folder(top)
    check, login_of = host.apps(repo, state, host.home)

    def flags() -> tuple[str, ...]:
        return tuple(r.value for r in roles())

    def bot_of(gate: Gate | None) -> str | None:
        """#311: --rows, or a failed check, still count the App's questions"""
        known = None if gate is None else gate.login
        return bot_login(repo, agents, host, login_of, notes) if known is None else known

    def watched(bot: str | None, no_host: bool) -> Watched:
        asked_watch = WatchAsked(repo, bot_login=bot, role=flags(), no_host=no_host)
        found = host.watch(asked_watch, top, now, config.watched(top))
        notes.extend(found.notes)
        return found

    def reads_items(gate: Gate) -> bool:
        """#4028: the machinery names the open items the gate waits to take again, so it reads them if any was handed"""
        return needs.items or (needs.machinery and bool(gate.hands))

    rules = TriageSettings.of(settings)

    def live(gate: Gate) -> Found:
        """Every GitHub read the parts asked for need"""
        bot = bot_of(gate)
        rows = watched(bot, True).rows
        app_id = None if agents is None else agents.app_id  # S-012-7, S-012-8: only as an App
        people = None
        if app_id is not None and needs.machinery:
            people = read_agent_as_person(repo, gh_call.run, now, app_id)
        if not reads_items(gate):
            return Found(rows, people=people, oldest=now)
        roles_table = role_table.parsed(list(flags())) if flags() else None
        setup = rules.setup(repo, bot, roles_table)
        issues = host.triage(TriageAsked(repo, setup, roles=flags()), top, now).rows
        return Found(rows, issues, read_pulls(repo), people, oldest=now, trusted_only=setup.trusted_only)

    with gh_call.environment(reads.env), gh_call.executing(host.gh):
        if asked.rows:
            found_rows = watched(bot_of(None), False)
            return StatusRows(NAME, repo, found_rows.action, found_rows.rows, tuple(notes))
        gate = host_gate(repo, config, host, state, check, needs)
        here = gate_here(gate, state)
        bot = known_bot(gate, agents, state, host.home)
        kept = Kept()
        # a live read that makes no list read of its own takes the open items' labels from here
        if state is not None and here and (needs.pipeline or needs.listed):
            kept = load_kept(state, repo, host.mounts)
        answered = kept.answers and not asked.fresh
        if state is not None and answered:  # #3920: the goals' report the last full watch kept
            kept = dataclasses.replace(kept, goals=load_goals(state))
        if answered and state is not None and (reads_items(gate) or needs.listed):
            kept = with_open(kept, repo, top, state, bot, host, notes)
        fresh_list = (
            None if answered or not needs.listed else listed_now(repo, top, state if here else None, bot, host, notes)
        )
        if fresh_list is not None:
            kept = dataclasses.replace(kept, open=fresh_list)
        if not needs.pipeline:
            found = Found()
        elif answered and state is not None:
            loop = dead_sessions(repo, gate)
            try:
                loop += gate_waits(repo, gate, state, host, now)
            except ShipmillError as exc:
                notes.append(f"what the gate waits on wasn't read: {first_line(exc)}")
            readings: Mapping[int, CachedReading] = {}
            # #4040: an item's state is the one `items show` gives, by the roles a live read of the items reads too
            # (S-009-69), in every part that reads the items: the goals' open work counts an item folded since, and the
            # machinery's notices name the retries of the items handed out (S-009-43, S-009-67)
            if here and reads_items(gate):
                readings = item_readings(repo, top, state, kept.open, bot, settings, flags(), host, notes)
            found = from_kept(repo, kept, loop, checked_tag(git, top, kept.walk), readings)
        else:
            found = live(gate)
            if here and state is not None and needs.section is None:
                pulls, issues = tuple(found.pulls), tuple(found.issues)
                try:
                    save_report(state, KeptReport(now, found.rows, issues, pulls, found.people))
                except ShipmillError as exc:  # a cache (N-2): the read still answers
                    notes.append(f"this read isn't kept for the next run: {first_line(exc)}")
        titled: Mapping[int, str] = {}
        if here and state is not None and needs.landed:
            try:
                titled = load_titles(state)
            except (ShipmillError, OSError) as exc:
                notes.append(f"the landed titles weren't read, so the last landed has none: {first_line(exc)}")
        health = kept.open if answered else fresh_list  # a live read never says how things stood before it
        opened = health or kept.open
        listed = {} if opened is None else opened.listing.items
        if state is not None and gate.hands:
            placed = None
            if needs.pipeline:
                placed = status_facts.items_of(found.rows, found.issues, found.pulls, lambda: maintainer_of(roles()))
            gate = with_again(gate, kept_items(state, repo, gate.hands, opened, host.mounts), now, placed)
        rows, failed = host_rows(repo, top, now, host, needs.host_sections)
        gate = dataclasses.replace(gate, sessions_error=failed.get("sessions"), shipmill_error=failed.get("shipmill"))
        if "plugin" in failed:
            notes.append(f"the plugin's installs weren't read: {failed['plugin']}")
        launched: tuple[Running, ...] = ()
        if here and state is not None and needs.sessions:
            try:
                launched = launched_now(state, rows, now)
            except ShipmillError as exc:
                notes.append(f"the gate's launches weren't read, so a new session isn't named: {first_line(exc)}")
        landed = None
        if here and needs.landed:
            try:
                landed = kept_flight(gate, state)
            except CHECK_FAILURES as exc:  # D-55: a record that can't be read is said, never the report's end
                notes.append(f"the gate's journal wasn't read, so no landed pull request is named: {first_line(exc)}")
        # #4015: without the list or a full read, no open pull request is known, so nothing can be counted
        items_read = not answered or kept.open is not None or kept.report is not None
        unlisted = (needs.listed and health is None) or (needs.items and not items_read)
        missing = Gap.of(GapPart.OPEN_ITEMS)
        if items_read:  # a goal's open work is then counted from the items that read found
            left = tuple(section for section in missing.sections if section is not Section.GOALS)
            missing = dataclasses.replace(missing, sections=left)
        unread = (*found.unread, *([missing] if unlisted else []))
        nobodys = sum(1 for i in found.issues if i.state == issue_origin.AUTHOR_UNKNOWN)
        unread = (*unread, *([Gap.of(GapPart.ISSUE_AUTHORS, nobodys)] if nobodys else []))
        goals: tuple[GoalSeen, ...] = ()
        if needs.goals:
            try:
                goals = direction_goals(git, repo)
            except ShipmillError as exc:
                unread = (*unread, Gap.of(GapPart.DIRECTION))
                notes.append(f"the goals weren't read: {first_line(exc)}")
        known = Cached()
        if needs.cached:
            numbers = {*(i.number for i in found.issues), *(p.number for p in found.pulls), *listed}
            known = cached(state, repo, sorted(numbers), bot, host)
        if known.error is not None:
            notes.append(f"the item cache can't be read, so an item's goals or a question's date miss: {known.error}")
        asked_: Mapping[int, dt.datetime] | None = None
        if needs.questions:
            asked_ = {**(first_seen(state, notes) if here and state is not None else {}), **known.asked}
        skipped = (Gap.of(GapPart.WORKFLOW_RUNS),) if answered and needs.runs else ()
        maintainer = maintainer_of(roles()) if needs.maintainer else ()
        facts = Facts(
            repo=repo,
            rows=(*found.rows, *rows),
            issues=[issue_of(r) for r in found.issues],
            pulls=found.pulls,
            main=read_main(git, landing_branch(repo, settings)),
            gate=gate,
            cli=host.cli(),
            now=now,
            checkout=top,
            command=cli_command(),
            agent_as_person=found.people,
            upgrades=read_upgrades(repo, config, workflows=partial(workflow_files.at_origin_head, root))
            if needs.upgrades
            else (),
            autonomy=AutonomyPolicy() if settings is None else settings.autonomy,
            refused=() if settings is None else settings.refused,  # S-052-9, R-16: as policy.load refused them
            maintainer=maintainer,
            released=not found.unread or kept.report is not None,
            releases_off=settings is not None and settings.mode is ReleaseMode.OFF,
            stable_releases=settings is not None
            and settings.mode is ReleaseMode.RELEASE
            and Lane.STABLE in settings.lanes,
            items_read=items_read,
            titles={n: i.title for n, i in listed.items()},
            outsiders=outsiders(listed, bot, maintainer, {i.number: i.state for i in found.issues}, found.trusted_only),
            planned=frozenset(n for n, i in listed.items() if PLANNED in i.labels),
            labelled_asked=frozenset(n for n, i in listed.items() if i.asked),
            incidents=frozenset(n for n, i in listed.items() if rules.incident in i.labels),
            unplaced={n: listed[n].kind for n in found.unplaced},
            apart=found.apart,
            here=here,
            flight=None if landed is None else landed[0],
            flight_at=None if landed is None else landed[1],
            launched=launched,
            landed_titles=titled,
            goals=goals,
            goals_read=found.goals_read,
            serves=known.serves,
            asked=asked_,
            requests={} if health is None else {n: health.listing.items[n] for n in health.requests},
            base=None if health is None else health.listing.default,
            skipped=skipped,
            unread=needs.gaps(unread),
            oldest=oldest_of(found.oldest, health if needs.listed else None),
            notes=tuple(notes),
        )
    answer = report(facts)
    if asked.section is not None:
        return StatusSection.of(answer, asked.section, asked.limit)
    return Status.of(answer, asked.limit)


def host_rows(
    repo: str, top: Path, now: dt.datetime, host: Host, sections: Sequence[str]
) -> tuple[tuple[WatchRow, ...], dict[str, str]]:
    """#745: this host's sections, each read on its own, as factory reads them, the repo's
    PLUGIN_SHADOWING alone (#764), and why each section that failed did, its check's error (S-044-4)"""
    found: list[WatchRow] = []
    failed = {}
    for section in sections:
        try:
            found += host.watch(WatchAsked(repo, host=section), top, now, None).rows
        except CHECK_FAILURES as exc:
            failed[section] = first_line(exc)
    return tuple(found), failed


def dropped(args: argparse.Namespace) -> str | None:
    """S-161-17, D-205: the refusal of a dropped flag, naming what to run instead; None for none"""
    cmd = cli_command()
    named = "" if args.slug is None else f" -R {args.slug}"
    if args.item is not None:
        goal = re.fullmatch(r"G-[1-9][0-9]*", args.item.strip(), re.ASCII)
        number = re.search(r"([1-9][0-9]*)/?$", args.item.strip(), re.ASCII)
        item_ = args.item.strip() if goal else (number.group(1) if number else "N")
        return f"status --item is dropped (spec 161): run `{cmd} items show {item_}{named}`"
    if args.summary or args.full:
        repo = "" if args.slug is None else f" {args.slug}"  # #4036: the repository it was asked about
        return f"status --summary is dropped (spec 161): run `{cmd} status{repo}`, whose verdict and summary say it"
    return None


ALL = "all"


def limit_of(text: str) -> Limit:
    """--limit's value: a count, 0 for the totals alone, or `all`"""
    if text == ALL:
        return None
    if not text.isdecimal() or not text.isascii():
        raise argparse.ArgumentTypeError(f"a number, or {ALL!r} for every item, not {text!r}")
    return int(text)


def run(argv: Sequence[str], host: Host | None = None) -> Status | StatusSection | StatusSchema | StatusRows:
    parser = arguments(
        NAME,
        f"{HELP[0].upper()}{HELP[1:]}. Exit 1 when something waits to be done, by you or an agent."
        " The settings are read at origin/HEAD. --schema describes each field of the JSON.",
    )
    parser.add_argument(
        "slug", nargs="?", metavar="owner/name", help="the GitHub repo (default: origin's); --repo is its checkout"
    )
    parser.add_argument(
        "--limit",
        type=limit_of,
        metavar="N",
        default=argparse.SUPPRESS,
        help=f"how many items each part lists: a number, 0 for the totals alone, or {ALL} (default: {DEFAULT_LIMIT})",
    )
    parser.add_argument(
        "--section",
        type=Section,
        choices=tuple(Section),
        metavar="NAME",
        help=f"print one part alone, reading only what it needs: {', '.join(Section)}",
    )
    parser.add_argument("--schema", action="store_true", help="print the JSON Schema of the answer, reading nothing")
    parser.add_argument(
        "--rows", action="store_true", help="print the watch's rows, this host's included, instead, read live"
    )
    parser.add_argument(
        "--fresh",
        action="store_true",
        help="read everything live from GitHub, which takes minutes on a large repo, and keep it for the next run"
        " (default: what this host's gate keeps, with its age)",
    )
    # S-161-17: dropped (D-205), each refused naming what to run instead
    parser.add_argument("--item", metavar="REF", help=argparse.SUPPRESS)
    parser.add_argument("--summary", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--full", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    gone = dropped(args)
    if gone is not None:
        raise ops.refuse(ops.Code.BAD_ARGUMENTS, gone)
    parts = [flag for flag, given in (("--limit", "limit" in args), ("--section", args.section)) if given]
    if args.rows and args.json:
        parser.error("--rows goes without --json: it prints the watch's rows, as JSON off a terminal")
    if args.schema and (args.rows or args.fresh or parts):
        parser.error("--schema goes alone: it describes every form of the answer")
    if args.rows and parts:
        parser.error(f"--rows goes without {' and '.join(parts)}: it prints every row")
    if args.schema:
        return StatusSchema(NAME, schema())
    return read(
        Asked(args.slug, args.rows, args.fresh, args.section, getattr(args, "limit", DEFAULT_LIMIT)), args.repo, host
    )
