"""`shipmill script pr-gate`: whether each pull request may merge (spec 055). It reads the pull request and
its threads from GitHub, and the repo's direction, REVIEW.md and config from the checkout at the default
branch, never from the pull request, and gives each one a verdict, the worst one's code as the exit.

The rules stand in `domain.gate` and `ops.gate_*`; this puts them together. `Pull` judges one pull request as
far as its review, once a pass, and `Run.judged` adds what only an otherwise READY one is asked. It writes
nothing to GitHub but for `--park`; each verdict is kept in the checkout's item cache under the key of every
input it read (spec 159). `github-pr-triage`'s `references/merge-gate.md` states the rules"""

import argparse
import contextlib
import functools
import io
import json
import sys
import time
from collections.abc import Callable, Iterable, Iterator, Sequence
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from enum import IntEnum
from pathlib import Path
from typing import Any, TextIO

from shipmill import ops
from shipmill.commands import arguments
from shipmill.domain import author
from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate import merge_verdict, patch
from shipmill.domain.gate.check_entries import base_checks, newest_checks
from shipmill.domain.gate.fork_first import FORK_FIRST, First, ready
from shipmill.domain.gate.incident import is_revert, lands_through
from shipmill.domain.gate.merge_verdict import MAINTAINER_ONLY, READY, VERDICT_NAMES, Gate, GateError, moment
from shipmill.domain.gate.review_facts import PullCommit
from shipmill.domain.gate.spec_text import APPROVED_STATUSES, SPEC_PATH, spec_status
from shipmill.domain.gate.verdict_inputs import INPUTS, Inputs, unkeyed
from shipmill.domain.gate.zone_reads import WindowRead, ZoneFound
from shipmill.domain.items import item_text
from shipmill.domain.items.closing import title_closes
from shipmill.domain.items.label import Labels
from shipmill.domain.items.pull_plan import plan_problems, plan_serves
from shipmill.domain.items.pull_text import repairs_of, spec_refs
from shipmill.domain.items.verdict import StoredVerdict, VerdictKey, VerdictStore
from shipmill.domain.items.window import queued
from shipmill.domain.marks import question_family
from shipmill.domain.marks.codec import Marker
from shipmill.forge import item_facts
from shipmill.forge.check_reads import rollup_entries
from shipmill.forge.gate_base import BaseRead, base_head, behind
from shipmill.forge.gate_files import added_specs, all_files, changed_paths, modified_specs
from shipmill.forge.gate_forks import GateForks
from shipmill.forge.gate_gh import EXECUTE, PAUSE, Execute, issues_of
from shipmill.forge.gate_incidents import Incidents, open_holds
from shipmill.forge.gate_probe import Probe
from shipmill.forge.gate_pulls import (
    FIELDS,
    author_of,
    carried_by,
    docs_only,
    fetch,
    labels_of,
    pull_commits,
    reviews_of,
)
from shipmill.forge.gate_shipmill import GateShipmill
from shipmill.forge.gate_threads import ISSUE_BODY, threads_of
from shipmill.forge.maintainers import Maintainers, gate_permission
from shipmill.host.disk import mounts
from shipmill.host.merge_base import Base, Bases, git, quiet
from shipmill.host.origin_head import kept_folder
from shipmill.host.plugin_pin import running_cli, shipmill_cli, verdict_rules
from shipmill.host.pull_ci import runs_pr_ci
from shipmill.host.same_change import (
    HeadChange,
    file_in,
    has_commit,
    own_lines,
    pull_base,
    same_change,
    since,
    spec_comparison,
)
from shipmill.ops import gate_answer, gate_closing, gate_files, gate_plan, gate_review, gate_specs
from shipmill.ops.gate_answer import ACCEPTED_SPEC, Answer
from shipmill.ops.gate_files import Outside
from shipmill.ops.gate_forks import fork_first
from shipmill.ops.gate_lines import held_by_no_checks, lines, polls, refusals, worst
from shipmill.ops.gate_reason import Reason
from shipmill.ops.gate_specs import CHANGES_APPROVED
from shipmill.ops.gate_thread import (
    Issues,
    body_reading,
    branch_issue,
    closing_refs,
    dig_repo,
    named_issues,
    parts_of,
    scoped_issues,
)
from shipmill.ops.gate_vetoes import unread_of, vetoes_of
from shipmill.ops.refusal import HOLD_CODES, Code
from shipmill.ops.result import Reported
from shipmill.ops.verdict_key import BaseTip, Rules, key_tool, stored_verdict, verdict_args, verdict_key
from shipmill.policy.autonomy import HOLD_LABEL, Autonomy
from shipmill.policy.direction import edits as direction_edits
from shipmill.store import cache

NAME = "script pr-gate"
HELP = "whether each pull request may merge: its verdict, why, and what clears it"

SPEC_STATE = "state updatedAt"
"""The state read of a spec's `Spec for` issue, its updatedAt for a kept verdict's key (S-159-1)"""
CLOSED_ISSUE = (
    "state body updatedAt createdAt lastEditedAt author { __typename login } authorAssociation comments(last: 100) { "
    "nodes { databaseId author { __typename login } authorAssociation body createdAt lastEditedAt } }"
)
"""An issue a closing keyword names, with its body's facts and its comments, so a person's body is told to have
a check by its `read check=yes` reading alone (spec 160 section 3)"""
PULL_FACT_KEYS = ("number", "state", "updatedAt", "labels", "headRefOid", "mergeStateStatus", "repository")
EDITS_DIRECTION = "{file} edits the product's direction, which only the maintainer changes (D-34)"
REVERT_LEVEL = "[autonomy] revert is {level}; a person merges it"
MAINTAINER_LABEL = "role:maintainer"  # a person's item, the maintainer role's (spec 036)
LEGACY_LABEL = "human"  # the label before roles, which reads as role:maintainer
HAND_MERGE = "it waits on their hand merge"  # a MAINTAINER_ONLY pull request's wait (#2341)
NO_PR_CI = (  # #2712: a reviewed one's, held PENDING only because the repo runs no pull-request CI
    "no workflow under .github/workflows/ runs on pull_request, pull_request_target, or merge_group, so its head"
    " gets no checks: it waits on pull-request CI or their hand merge"
)
MAINTAINER_ACCEPTED_GONE = (
    "--maintainer-accepted is gone (spec 055): the maintainer's acceptance is read from their answer on GitHub, "
    "the newest trusted reply to the newest needs-decision question taking its (recommended) option at the head "
    "its needs-decision marker names; ask that question and run the gate again"
)
PASS_LOGIN = "pass --bot-login '<slug>[bot]', the App's login, so its relayed answers count (D-62)"
NO_APP_LOGIN = (
    "{where} sets [agents] app_id {app_id}, but the App's login can't be read here (its key isn't on this host, "
    "or the App didn't answer), and without it the App's relayed answers would be left out: " + PASS_LOGIN
)


class Exit(IntEnum):
    """The gate's verdicts, each its exit code; 2 is a refusal's"""

    READY = merge_verdict.READY
    FAILED = merge_verdict.FAILED
    PENDING = merge_verdict.PENDING
    BLOCKED = merge_verdict.BLOCKED
    NEEDS_DECISION = merge_verdict.NEEDS_DECISION
    REFUSED = merge_verdict.REFUSED
    MAINTAINER_ONLY = merge_verdict.MAINTAINER_ONLY
    DRAFT = merge_verdict.DRAFT
    UNREVIEWED = merge_verdict.UNREVIEWED
    QUEUED = merge_verdict.QUEUED


@dataclass(frozen=True, slots=True)
class PullVerdict:
    """One pull request: its verdict and exit code, what it was judged on, each refusal, and its lines"""

    number: int
    verdict: str
    exit: int
    state: str
    mergeable: str
    base: str
    head: str
    refusals: tuple[Reported, ...]
    lines: tuple[str, ...]

    @classmethod
    def of(cls, gate: Gate, cli: str) -> PullVerdict:
        word, found = VERDICT_NAMES[gate.verdict], tuple(map(Reported.of, refusals(gate, cli)))
        at = (gate.state, gate.mergeable, gate.base, gate.head)
        return cls(gate.number, word, gate.verdict, *at, found, lines(gate))


@dataclass(frozen=True, slots=True)
class PrGate(ops.Result):
    """The verdict of each pull request, and the exit code of the worst"""

    exit: Exit
    prs: tuple[PullVerdict, ...]


@dataclass(frozen=True, slots=True)
class Asked:
    """What a run is asked"""

    prs: tuple[int, ...]
    repo: str | None = None
    checkout: str | None = None
    bot_login: str | None = None
    agent: bool = False
    tool: str | None = None
    wait: bool = False
    interval: int = 30
    timeout: int = 1800
    park: bool = False
    cache: bool = True
    """Whether the pull requests' facts go to the item cache: the tick writes no row (S-158-8)"""
    app: bool = False
    """Whether, with no bot_login, the App's login is taken from the config's [agents] app_id, as the command
    takes it (#3960); an in-process caller passes the login it reads itself"""


type AppLogin = Callable[[Path, int, str | None], str | None]
"""The checkout, the config's [agents] app_id and -R's repo, to the App's bot login, None where it can't be read"""


def read_app_login(top: Path, app_id: int, repo: str | None) -> str | None:
    """The App's bot login by its id, read as `items show` reads it (#3960)"""
    from shipmill.commands.item_read import checkout_app_login  # here: only a run without --bot-login loads it

    return checkout_app_login(top, app_id, repo)


@dataclass(frozen=True, slots=True)
class Place:
    """Where a run reads and keeps, a test's its own: execute runs its gh and `uvx shipmill` calls, cwd is the
    checkout read without --checkout, notes takes what isn't the answer, store keeps the verdicts (default:
    the checkout's item cache), pause waits before a transient gh read's rerun (#3141), and app_login reads
    the App's login when the command runs without --bot-login in a repo with [agents] app_id (#3960)"""

    execute: Execute | None = None
    cwd: str = "."
    notes: TextIO | None = None
    store: VerdictStore | None = None
    pause: Callable[[float], None] = time.sleep
    app_login: AppLogin = read_app_login


@dataclass(frozen=True, slots=True)
class Judgment:
    """One pull request's judgment in a pass: its gate and base, the thread it read, and, but for a draft
    (None: nothing kept), the verdict before the land window's step, with its held labels and the window's
    last held merge, the one kept (S-159-8)"""

    gate: Gate
    base: Base
    data: dict[str, Any]
    read_at: datetime
    thread: dict[str, Any] | None = None
    before: Gate | None = None
    held: tuple[str, ...] = ()
    last: datetime | None = None


@dataclass(frozen=True, slots=True)
class Early:
    """A judgment up to its review, the same whether the pull request is judged as named or as a fork beside
    another (D-219), so a pass makes it once (#3260); review and behind are each read once too"""

    pull: Pull
    gate: Gate
    read_at: datetime
    thread: dict[str, Any] | None = None
    review: Callable[[], str] = str
    behind: Callable[[], str] = str


@dataclass(frozen=True, slots=True)
class PassReads:
    """What a pass reads once for every pull request it judges: each base branch's head (D-75), the fork that
    lands first into it (D-218), each judgment up to its review by its read (#3260), each base's land window
    (spec 056), and the latest deploys and open incidents (#1481)"""

    incidents: Incidents
    heads: dict[str, BaseRead] = field(default_factory=dict)
    firsts: dict[str, First] = field(default_factory=dict)
    early: dict[tuple[int, str], Early] = field(default_factory=dict)
    windows: dict[str, WindowRead | None] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class FilesLeft:
    """The files: lines an answer leaves: files, the ones still asked; asked, the same without S-167's lift;
    reviewed, whether the head's review lifted one; waiting, why that review isn't there yet"""

    files: tuple[str, ...]
    asked: tuple[str, ...]
    reviewed: bool = False
    waiting: str = ""


def once[K, T](found: dict[K, T], key: K, read: Callable[[], T]) -> T:
    """read's answer for key, made the first time it is asked for"""
    if key not in found:
        found[key] = read()
    return found[key]


@contextlib.contextmanager
def judging(inputs: Inputs) -> Iterator[None]:
    """While the block runs, what a judgment reads goes to inputs (S-159-1)"""
    token = INPUTS.set(inputs)
    try:
        yield
    finally:
        INPUTS.reset(token)


@dataclass
class Run:
    """One run of the gate. Its dicts hold what a --wait reads once: by head and body, the refusals of a spec
    and of the closing references; by head, the approved specs changed (#1311) and the commits (S-118-15); by
    the config's maintainers, who a relayed answer may name; by number, each judgment's inputs"""

    asked: Asked
    bases: Bases
    shipmill: GateShipmill
    cli: str
    notes: TextIO
    specs: dict[tuple[int, str, str], tuple[str, ...]] = field(default_factory=dict)
    closings: dict[tuple[object, ...], tuple[str, ...]] = field(default_factory=dict)
    edits: dict[tuple[int, str], tuple[str, ...]] = field(default_factory=dict)
    commits: dict[tuple[int, str], tuple[PullCommit, ...]] = field(default_factory=dict)
    maintainers: dict[frozenset[str], Maintainers] = field(default_factory=dict)
    inputs: dict[int, Inputs] = field(default_factory=dict)
    policies: dict[str, str | None] = field(default_factory=dict)
    pr_ci: dict[str, bool] = field(default_factory=dict)

    def judged(self, number: int, reads: PassReads) -> Judgment:
        """Pull request number's judgment as the run was asked for it"""
        read_at = datetime.now(UTC)  # the facts' read time: before the reads (spec 158)
        with judging(self.inputs.setdefault(number, Inputs())):
            return self._judged(number, fetch(number, self.asked.repo), read_at, reads)

    def _fork(self, reads: PassReads, fork: int, data: dict[str, Any]) -> Judgment:
        """A fork's own judgment without the fork-first step (D-219): what it reads goes to the fork's own
        inputs, which name them when the fork is judged as named too (#3260)"""
        with judging(self.inputs.setdefault(fork, Inputs())):
            return self._judged(fork, data, datetime.now(UTC), reads, fork_step=False)

    def _judged(
        self, number: int, data: dict[str, Any], read_at: datetime, reads: PassReads, fork_step: bool = True
    ) -> Judgment:
        """The judgment of a pull request, data its read. fork_step False is a fork's own, which D-218's step
        reads: it takes no fork-first step and runs the READY-only steps on checks still running too"""
        read = (number, json.dumps({name: data.get(name) for name in FIELDS.split(",")}, sort_keys=True))
        early = once(reads.early, read, lambda: Pull(self, number, data).early(read_at, reads))
        pull, gate = early.pull, early.gate
        branch, settings = pull.branch, pull.base.settings
        made = functools.partial(Judgment, base=pull.base, data=pull.data, read_at=early.read_at, thread=early.thread)
        if gate.draft:
            return made(gate)
        # a review of the merging head (spec 055), before the window: QUEUED only takes READY's place
        if ready(gate, fork_step):
            gate = replace(gate, unreviewed=early.review() or gate.unreviewed)
        # a fork's approved one lands first, so no other landing or branch update moves its base under it
        # (D-218, #3166): before the behind check, so a held one asks no update
        if fork_step and gate.verdict == READY:
            gate = replace(gate, queued=self._behind_fork(number, branch, reads))
        # a head without its base's current tip is rebased first, so two green on stale bases never land
        # together (#1944); the tip is the one the base checks read
        if ready(gate, fork_step):
            gate = replace(gate, behind=early.behind())
        own_revert = pull.own and is_revert(pull.body)
        if ready(gate, fork_step) and own_revert:
            gate = replace(gate, revert=self._revert_hold(settings.revert, number))
        # an open incident on the latest deploy holds all but a revert or a hotfix (#1481)
        title = str(pull.data.get("title") or "")
        through = lands_through(title, branch, own_revert, settings.hotfix_lane)
        if ready(gate, fork_step) and settings.environments and not through:
            gate = replace(gate, incidents=reads.incidents.holds(settings, number))
        # one window per repo, for pull requests into the branch its config was read from (spec 056), read
        # for every one there: a failure stops them all. The verdict before it is the one kept (S-159-8), and
        # a fork the window holds can't land first, so it holds nobody (#3260)
        ref = pull.base.ref
        if pull.open and settings.window and ref is not None and ref == f"origin/{branch}":
            window = once(reads.windows, ref, functools.partial(self.shipmill.window, ref))
            if window is not None and ready(gate, fork_step):
                now = datetime.now(UTC)
                held = window.held(labels_of(number, self.asked.repo))
                waits = tuple(Reason(HOLD_CODES[line.hold], line.text) for line in queued(window.now, held, now))
                return made(replace(gate, queued=waits), before=gate, held=held, last=window.last_held_merge)
        return made(gate, before=gate)

    def _behind_fork(self, number: int, branch: str, reads: PassReads) -> tuple[str, ...]:
        asked = self.asked
        forks = GateForks(branch, number, asked.repo, asked.bot_login, FIELDS)
        first = once(reads.firsts, branch, lambda: fork_first(forks, functools.partial(self._fork, reads)))
        if first.forks:  # S-159-3: with no fork's pull request open the list holds nothing a key misses
            unkeyed(f"the open fork pull requests into {branch}")
        if first.holder is None or first.holder[0] == number:
            return ()
        return (Reason(Code.FORK_FIRST, FORK_FIRST.format(fork=first.holder[0], sha7=first.holder[1][:7])),)

    def _revert_hold(self, level: Autonomy, number: int) -> str:
        """Why the App's otherwise READY revert waits for a person (spec 079), or "" at act: an open
        shipmill-hold issue reads act as propose (D-15), read only at act"""
        if level != Autonomy.ACT:
            return REVERT_LEVEL.format(level=level)
        holds = open_holds(number, self.asked.repo)
        named = ", ".join(f"#{n}" for n in holds)
        return REVERT_LEVEL.format(level=f"act, propose under {HOLD_LABEL} {named}") if holds else ""

    def policy_of(self, base: Base) -> str | None:
        """S-159-1: the commit the policy was read at, read once a ref; None outside a checkout"""
        if base.ref is None or not self.bases.inside:
            return None
        commit = f"{base.ref}^{{commit}}"
        read = functools.partial(quiet, self.bases.checkout, "rev-parse", "--verify", "--quiet", commit)
        return once(self.policies, base.ref, read)

    def parked(self, found: Judgment) -> Gate:
        """--park: a MAINTAINER_ONLY pull request (#2341), or a reviewed one PENDING only because its repo
        runs no pull-request CI (#2712), labelled role:maintainer and assigned the maintainer, so the gate
        hands it to no session while it waits on a person"""
        gate = found.gate
        if gate.verdict == MAINTAINER_ONLY:
            return replace(gate, parked=self._park(gate.number, HAND_MERGE, 2341))
        return replace(gate, parked=self._park(gate.number, NO_PR_CI, 2712)) if self._no_ci(found) else gate

    def _no_ci(self, found: Judgment) -> bool:
        ref = found.base.ref
        if not held_by_no_checks(found.gate) or found.before is None or not self.bases.inside or ref is None:
            return False
        if once(self.pr_ci, ref, functools.partial(runs_pr_ci, self.bases.checkout, ref)):
            return False
        return not Pull(self, found.gate.number, found.data).unreviewed()

    def _park(self, number: int, waits: str, issue: int) -> str:
        """The parked: line, after adding what the pull request lacks: the label, and the maintainer's users
        when none of them is assigned; one carrying both is left as it is"""
        repo = self.asked.repo
        carried = carried_by(number, repo)
        names, assigned = Labels.of(filter(None, carried.labels)), {login.lower() for login in carried.assignees}
        users = self.shipmill.maintainers()
        edit = [] if MAINTAINER_LABEL in names or LEGACY_LABEL in names else ["--add-label", MAINTAINER_LABEL]
        if not assigned & {user.lower() for user in users}:
            edit += [word for user in users for word in ("--add-assignee", user)]
        logins = " ".join(f"`@{user}`" for user in users)
        if not edit:
            return f"left as it is: labelled {MAINTAINER_LABEL} and assigned {logins}; {waits}"
        target = ["-R", repo] if repo else []
        self.shipmill.park(["gh", "pr", "edit", str(number), *target, *edit], f"parks #{number}")
        return f"labelled {MAINTAINER_LABEL} and assigned {logins}; {waits} (#{issue})"


class Pull:
    """One pull request on its read: each step adds what one rule found to its gate"""

    def __init__(self, run: Run, number: int, data: dict[str, Any]) -> None:
        self.run, self.number, self.data = run, number, data
        self.repo, self.bot = run.asked.repo, run.asked.bot_login
        self.checkout, self.inside = run.bases.checkout, run.bases.inside
        self.branch, self.head = str(data["baseRefName"]), str(data["headRefOid"])
        self.body, self.open = str(data.get("body") or ""), data["state"] == "OPEN"
        self.base = run.bases.base(self.branch)
        self.author = author_of(data.get("author") or {})
        self.own = self.bot is not None and self.author == self.bot
        # the agent marker on a line of its own makes it an agent's, whoever opened it (spec 055, D-62);
        # --agent names the ones judged, not a fork read beside them (D-219)
        handed = run.asked.agent and number in run.asked.prs
        self.agent = handed or gate_review.by_agent(self.author, self.bot, item_text.by_agent(self.body))

    def early(self, read_at: datetime, reads: PassReads) -> Early:
        """The judgment up to the review. A draft's files and zones aren't read (D-67)"""
        if self.data["isDraft"]:
            return Early(self, self.first(draft=True, own=self.own), read_at)
        if self.base.ids is not None or self.base.reviews:
            self.data["files"] = all_files(self.data, self.number, self.repo)
        spec = self.links() if self.open else ()
        zones: tuple[ZoneFound, ...] | None = None
        if self.base.settings.agents and self.base.ref is not None:
            zones = self.run.shipmill.zones(self.number, self.base.ref, self.head)
        gate = self.by_policy(zones, spec)
        if not self.open:  # it reads BLOCKED: nothing more to read for it
            return Early(self, gate, read_at)
        if self.inside:
            edits = once(self.run.edits, (self.number, self.head), self.approved_edits)
            gate = replace(gate, spec_asks=edits)
        thread, issues = self.threads()
        if self.run.asked.cache and self.inside:
            record_pull(thread, self.checkout, read_at, self.run.notes, self.bot)
        gate = self.by_threads(gate, thread, issues)
        outside: Outside | None = None
        if self.agent:
            gate, outside = self.by_issues(gate, thread, issues)
        if any(z.zone == ACCEPTED_SPEC and z.level == "notify" for z in zones or ()):  # spec 067
            why = gate_answer.decided(self.number, thread, self.bot, self.change)
            if why is not None:
                gate = replace(gate, asks=(*gate.asks, gate_answer.undecided(why)))
        gate = self.on_base(self.answered(gate, thread, issues, outside), thread, reads)
        lacks = functools.partial(behind, self.branch, reads.heads[self.branch].sha, self.head, self.number, self.repo)
        return Early(self, gate, read_at, thread, functools.cache(self.review), functools.cache(lacks))

    @functools.cached_property
    def threads(self) -> Callable[[], tuple[dict[str, Any], Issues]]:
        """The pull request's thread and its issues', read once a pass"""

        def named(thread: dict[str, Any]) -> list[int]:
            return named_issues(self.data, self.number, thread, self.bot)

        return functools.cache(functools.partial(threads_of, self.number, self.repo, named))

    def specs_added(self) -> tuple[str, ...]:
        return added_specs(self.data, self.number, self.repo)

    def base_ref(self) -> str:
        return pull_base(self.checkout, self.branch)

    @functools.cached_property
    def change(self) -> HeadChange:
        return HeadChange(self.checkout, self.head, self.base_ref, self.specs_added, self.approved_on_base)

    @property
    def who(self) -> Maintainers:
        listed = self.base.settings.maintainers
        return once(self.run.maintainers, listed, lambda: Maintainers(listed, self.repo))

    # -- its own text and files ------------------------------------------------------------------------

    def first(self, **found: Any) -> Gate:
        """Its gate with its state and its head's checks"""
        data = self.data
        checks = newest_checks(rollup_entries(data.get("statusCheckRollup")))
        return Gate(self.number, data["state"], data["mergeable"], data["baseRefName"], self.head, checks, **found)

    def links(self) -> tuple[str, ...]:
        """Why a spec's pull request is refused (spec 053), and, into `closes`, why its closing references are
        (D-76, #987, #3318): each read once for its head and body, the last for its title and links too"""
        key = (self.number, self.head, self.body)
        spec = once(self.run.specs, key, self.spec_problems)
        thread, _ = self.threads()
        written_for = self.spec_issue(thread)
        links = (tuple(closing_refs(thread, self.number)), tuple(parts_of(self.data, thread, self.bot)))
        closing = (*key, str(self.data.get("title") or ""), links, written_for)

        def read(numbers: list[int]) -> Issues:
            return issues_of(numbers, self.number, self.repo, CLOSED_ISSUE, "state")[1]

        def problems() -> tuple[str, ...]:
            found = gate_closing.closing_problems(self.data, self.number, thread, read, self.bot, written_for)
            return tuple(found)

        self.data["closes"] = once(self.run.closings, closing, problems)
        return spec

    def spec_problems(self) -> tuple[str, ...]:
        """A pull request that adds a spec names an open issue of the repo; one that edits a spec isn't checked"""
        if not self.specs_added():
            return ()

        def reading() -> Marker | None:
            return body_reading(self.threads()[0], self.bot)

        def read(numbers: list[int]) -> tuple[str, Issues]:
            return issues_of(numbers, self.number, self.repo, SPEC_STATE)

        def refusal() -> str:
            return gate_specs.own_refusal(self.body, self.author, self.number, self.bot, self.run.cli)

        return tuple(gate_specs.spec_problems(self.body, refusal, reading, read))

    def spec_issue(self, thread: dict[str, Any]) -> int | None:
        """The issue of its repo the spec it adds was written for (S-053-15)"""
        if not self.specs_added():
            return None
        home = dig_repo(thread, self.number).lower()
        refs = spec_refs(self.body, body_reading(thread, self.bot))
        return next((n for of, n in refs if of is None or of.lower() == home), None)

    def by_policy(self, zones: tuple[ZoneFound, ...] | None, spec: tuple[str, ...]) -> Gate:
        """What the plan, the closing references and the policy say. The zones, given when the base's config
        has [agents] (spec 030), replace the direction and Protected areas checks"""
        base, files = self.base, self.data["files"]
        refused: list[str] = []
        if self.agent and base.ids is not None:
            refused = [Reason(Code.PLAN_REFUSED, problem) for problem in plan_problems(self.body, base.ids)]
        refused += self.data.get("closes") or ()  # whoever opened it (D-76)
        if zones is not None:
            return self.first(
                refused=tuple(refused),
                asks=tuple(Reason(Code.ZONE_ASK, z.line()) for z in zones if z.level == "ask"),
                never=tuple(z.line() for z in zones if z.level == "never"),  # no answer lifts it (D-48)
                notices=tuple(z.line() for z in zones if z.level == "notify"),
                spec=spec,
            )
        asked: list[str] = []
        if base.ids is not None or base.reviews:
            asked = [Reason(Code.DIRECTION_EDIT, EDITS_DIRECTION.format(file=f)) for f in direction_edits(files)]
            asked += [
                Reason(Code.PROTECTED_AREA, f"{f} matches `{area.glob}` ({area.file}): {area.why}")
                for area in base.protected(files)
                for f in files
                if area.covers(f)
            ]
        return self.first(refused=tuple(refused), asks=tuple(asked), spec=spec)

    def approved_edits(self) -> tuple[str, ...]:
        """Each approved or built spec on its base it changes past its format (D-81, #1311, D-233): its own
        change to it, base against head, the merge-base as the answered head, whose own change is none"""
        approved, moved = self.approved_on_base()
        if not approved:
            return tuple(gate_specs.approved_edits((), moved, lambda spec: False))
        base_ref = self.base_ref()
        if not has_commit(self.checkout, self.head):
            fetching = f"git -C {self.checkout} fetch origin refs/pull/{self.number}/head"  # a fork's (#3260)
            raise GateError(f"#{self.number}'s head {self.head[:7]} is not in {self.checkout}: run `{fetching}`")
        merge_base = git(self.checkout, "merge-base", base_ref, self.head).strip()

        def changed(spec: str) -> bool:
            found = spec_comparison(self.checkout, base_ref, spec, merge_base, self.head)
            if found is None:
                raise GateError(f"{spec} can't be compared for #{self.number}: a commit hasn't the file")
            return not found.same

        return tuple(gate_specs.approved_edits(approved, moved, changed))

    def approved_on_base(self) -> tuple[list[str], list[str]]:
        """The approved or built specs it edits, by their text on its base: the ones it modifies, and the old
        paths of the ones it renames"""
        candidates = modified_specs(self.data, self.number, self.repo)
        moved = [path for path in self.data.get("previous") or () if SPEC_PATH.fullmatch(path)]
        if not candidates and not moved:
            return [], []
        read, base_ref = file_in(self.checkout), self.base_ref()

        def approved(spec: str) -> bool:
            return spec_status(read(base_ref, spec) or "") in APPROVED_STATUSES

        return list(filter(approved, candidates)), list(filter(approved, moved))

    # -- the threads -----------------------------------------------------------------------------------

    def by_threads(self, gate: Gate, thread: dict[str, Any], issues: Issues) -> Gate:
        """The unhandled vetoes of a decision taken at notify (D-48, #1309), a relayed one included (D-103);
        the issues it names that wait on their question (#1942); and the texts owed a reading (S-160-13)"""
        closes = {*title_closes(str(self.data.get("title") or "")), *closing_refs(thread, self.number)}

        def recorded() -> tuple[datetime, ...]:
            return gate_review.recorded_at(self.number, reviews_of(self.number, self.repo), self.bot)

        return replace(
            gate,
            vetoes=vetoes_of(self.number, thread, issues, closes, self.bot, self.who.vetoing),
            questions=gate_answer.open_questions(issues, self.bot, self.who),
            unread=unread_of(self.number, thread, issues, self.bot, recorded),
        )

    def by_issues(self, gate: Gate, thread: dict[str, Any], issues: Issues) -> tuple[Gate, Outside | None]:
        """An agent's: the files its issues don't allow (spec 085), the issue its branch names among them
        (#1943), and a plan that serves none of their verdicts' goals (#1767)"""
        extra = branch_issue(thread, self.number)
        scoped = issues
        if extra is not None and extra not in issues:
            scoped = {**issues, **issues_of([extra], self.number, self.repo, ISSUE_BODY)[1]}
        opened = moment(thread.get("createdAt"), f"#{self.number}'s createdAt")
        nodes = {n: scoped.get(n) for n in scoped_issues(self.data, self.number, thread, self.bot)}
        changed = functools.partial(changed_paths, self.data, self.number, self.repo)
        ask = f"{self.run.cli} decision ask {self.number} --to <maintainer> --zone {gate_answer.SCOPE}"
        fragments = self.base.settings.fragments
        files, outside = gate_files.files_hold(nodes, opened, changed, fragments, self.bot, ask)
        if outside is not None and outside.paths and self.inside:  # S-122-7, S-122-8, D-139
            outside = self.spec_allowed(outside, list(nodes.values()))
            files = outside.lines()
        refused = gate.refused
        if self.base.ids is not None:
            named = {n: issues.get(n) for n in named_issues(self.data, self.number, thread, self.bot)}
            serves = plan_serves(self.body)
            refused = (*refused, *gate_plan.serves_missed(serves, named, opened, self.bot, self.base.ids))
        return replace(gate, files=files, refused=refused), outside

    def spec_allowed(self, outside: Outside, nodes: list[dict[str, Any] | None]) -> Outside:
        """outside without the paths an approved spec on its base allows its build. A head the checkout can't
        read lifts no test file"""
        base_ref = self.base_ref()
        own = functools.cache(lambda: own_lines(self.checkout, base_ref, self.head) or {})

        def added(path: str) -> str:
            change = own().get(patch.diff_key(path))
            return "" if change is None else b"\n".join(change[2]).decode("utf-8", "replace")

        read = functools.partial(file_in(self.checkout), base_ref)
        return gate_files.spec_allowed(outside, nodes, self.bot, read, added)

    # -- the answer ------------------------------------------------------------------------------------

    def answered(self, gate: Gate, thread: dict[str, Any], issues: Issues, outside: Outside | None) -> Gate:
        """The asks the maintainer's answer on GitHub lifts (spec 055), whatever else holds the pull request:
        an ask already answered at a head that conflicts is no ask (#3152)"""
        if not asks(gate):
            return gate
        answer = gate_answer.acceptance(self.number, thread, issues, self.bot, self.who, self.change)
        left = self.files_left(gate, answer, outside)
        gate = replace(gate, files=left.files)
        if answer.covered:  # why, on a covered answer, says it was carried (S-055-20)
            return replace(gate, asks=(), spec_asks=(), carried=answer.why or "")
        if answer.named is not None:  # S-122-10, D-140: the spec asks lift on the spec alone
            paths = (*(self.data.get("files") or ()), *(self.data.get("previous") or ()))
            gate = gate_answer.spec_asks_lifted(
                gate, paths, answer.named, answer.question, self.change, lambda spec: CHANGES_APPROVED.format(spec=spec)
            )
        if asks(gate):  # S-167-4: anything else left asks, with every files: line
            why = (answer.why,) if answer.why else ()
            return replace(gate, files=left.asked if left.waiting else gate.files, asks=(*gate.asks, *why))
        if left.waiting:  # S-167-4: the head waits for its review, nothing is asked
            return replace(gate, unreviewed=left.waiting)
        if answer.named is None:
            return gate
        said = gate_answer.REVIEWED_SCOPE if left.reviewed else gate_answer.SAME_ASKED
        return replace(gate, carried=said.format(sha7=answer.named[:7], head7=self.head[:7]))

    def files_left(self, gate: Gate, answer: Answer, outside: Outside | None) -> FilesLeft:
        """S-085-14, D-131: a file whose own change is the same as at the head the answered question names
        lifts its files: line; security and protected paths are asks, which only a covering answer lifts.
        S-167-1, D-221: a file the answered head touched keeps the answered scope once the judged head's
        independent review passes"""
        files = () if answer.at_head else gate.files
        if answer.at_head or answer.named is None or outside is None:
            return FilesLeft(files, files)
        read = since(self.checkout, self.base_ref(), answer.named, self.head)
        if read is None:
            return FilesLeft(files, files)
        same = {path for path in outside.paths if read.same(path, answer.pins)}
        touched = {path for path in outside.paths if path not in same and read.touched(path)}
        waiting, reviewed = "", False
        if touched and not answer.covered and question_family.zone(answer.question) == gate_answer.SCOPE:
            record = self.unreviewed(approvals=False)
            reviewed = not record
            refused = isinstance(record, Reason) and record.code in gate_review.REVIEW_REFUSALS
            waiting = "" if refused else record
        lifted = outside.lines(lifted=same | touched, answered=answer.named)
        asked = lifted if reviewed else outside.lines(lifted=same, answered=answer.named)
        return FilesLeft(lifted if waiting else asked, asked, reviewed, waiting)

    # -- its base and its review -----------------------------------------------------------------------

    def on_base(self, gate: Gate, thread: dict[str, Any], reads: PassReads) -> Gate:
        """The failures of its base branch's head (D-75), less the ones it repairs"""
        workflows = self.base.release_workflows
        read = functools.partial(base_head, self.branch, self.number, self.repo, workflows)
        head = once(reads.heads, self.branch, read)
        named = repairs_of(self.body, body_reading(thread, self.bot))
        found = base_checks(self.branch, head.sha, head.entries, named)
        return replace(gate, base_red=found.red, base_repairs=found.repairs, base_pending=found.pending)

    def review(self) -> str:
        """Why an agent's code, or code a session pushed a commit to whoever opened it (D-132, #3956), has no
        review record covering its head (spec 055), "" when none is owed: the step `shipmill state watch` asks
        too (gate_review.owed, #2857). Only the review widens: the plan and files checks stay an agent's"""
        docs = functools.partial(docs_only, self.data, self.number, self.repo)
        reviews = functools.partial(reviews_of, self.number, self.repo)
        listed = tuple(listed_message(commit) for commit in self.data.get("commits") or ())
        pushed = functools.partial(gate_review.pushed_by_session, listed, self.commits)
        return gate_review.owed(self.agent, docs, self.at_head(), reviews, pushed)

    def unreviewed(self, approvals: bool = True) -> str:
        """Why no review on record covers the head"""
        return self.at_head().missing(reviews_of(self.number, self.repo), approvals)

    def at_head(self) -> gate_review.HeadReview:
        """Its head as its reviews are read against: one covers the head it names and, in a checkout of the
        repo, a head whose own change is the same"""

        @functools.cache
        def covers(commit: str) -> bool:
            if not self.inside:
                return False
            return same_change(self.checkout, self.base_ref(), commit, self.head, self.specs_added())

        return gate_review.HeadReview(self.number, self.head, self.bot, covers, self.commits)

    def commits(self) -> tuple[PullCommit, ...]:
        """Its commits list, read once for its head in the run (S-118-15)"""
        return once(self.run.commits, (self.number, self.head), lambda: pull_commits(self.number, self.repo))


def listed_message(commit: dict[str, Any]) -> str:
    """A commit's message as `gh pr view --json commits` prints it, its headline and its body"""
    return f"{commit.get('messageHeadline') or ''}\n\n{commit.get('messageBody') or ''}"


def asks(gate: Gate) -> bool:
    return bool(gate.asks or gate.spec_asks or gate.files or gate.questions)


def record_pull(
    thread: dict[str, Any], checkout: str, read_at: datetime, notes: TextIO, bot_login: str | None = None
) -> None:
    """Spec 158: the pull request's facts from its thread's read, written to the checkout's item cache, the
    --bot-login's App alone writing shipmill's own text (D-62). A thread read without them writes nothing, and
    neither does a cut-off one, since facts are read from a whole thread (#2960)"""
    if not all(key in thread for key in PULL_FACT_KEYS):
        return
    folder = kept_folder(Path(checkout))
    if folder is None:
        return
    owner, name = str(thread["repository"]["nameWithOwner"]).split("/")
    if (thread["comments"].get("pageInfo") or {}).get("hasPreviousPage") is not False:
        notes.write(f"item cache: not written: #{thread['number']}'s read holds only its newest comments\n")
        return
    whole = {**thread, "comments": {"nodes": thread["comments"]["nodes"]}}
    facts = item_facts.pull_facts(whole, (owner, name), bot_login)
    why = cache.record(
        folder, [facts], read_at, login=bot_login, mounts=mounts()
    )  # S-158-31: the login it extracted with
    if why is not None:
        notes.write(f"item cache: not written: {why}\n")


type Kept = tuple[VerdictKey, StoredVerdict]


def put_all(store: VerdictStore, kept: Iterable[Kept]) -> None:
    """Each verdict into store; one that fails stops the recording and nothing else (S-159-5)"""
    with contextlib.suppress(ShipmillError):
        for key, verdict in kept:
            store.put(key.pull, key, verdict)


def stored(checkout: str, kept: Iterable[Kept]) -> None:
    """The verdicts into the checkout's item cache (spec 159 section 6); a run from a source checkout keeps
    none, since its version doesn't name its rules (S-159-3)"""
    from shipmill.host.installed import source_checkout

    folder = None if source_checkout() else kept_folder(Path(checkout))
    if folder is None:
        return
    with cache.verdict_store(folder, mounts()) as store:
        if store is not None:
            put_all(store, kept)


def kept_of(run: Run, by: Rules, found: Judgment, reads: PassReads) -> Kept | None:
    """S-159-4: the verdict to keep and its key; None for a draft and where an input can't be named"""
    if found.before is None:
        return None
    number, based = found.gate.number, reads.heads.get(str(found.data["baseRefName"]))
    tip = BaseTip() if based is None else BaseTip(based.sha, tuple(entry.check for entry in based.read))
    policy, inputs = run.policy_of(found.base), run.inputs[number]
    key = verdict_key(number, found.data, found.thread, inputs, policy, by, tip, found.before.checks)
    if key is None:
        return None
    return key, stored_verdict(found.before, found.held, found.last, found.read_at, run.cli)


def read(asked: Asked, place: Place | None = None) -> PrGate:
    """The verdict of each pull request asked for; what the gate can't judge, and a gh that fails, is refused"""
    at = place or Place()
    execute, pause = EXECUTE.set(at.execute), PAUSE.set(at.pause)
    try:
        with author.permissions(gate_permission(asked.repo)):  # D-223: once per author this run
            return _read(asked, at)
    except GateError as exc:
        raise ShipmillError(str(exc)) from None
    finally:
        PAUSE.reset(pause)
        EXECUTE.reset(execute)


def configured_login(bases: Bases, repo: str | None, read_login: AppLogin) -> str | None:
    """#3960, D-62: the App's bot login where the config at the default branch (origin/HEAD, as the gate reads
    its other settings) sets [agents] app_id, read by read_login; None without app_id, outside a checkout of
    the repo, and without origin/HEAD. An app_id whose login can't be read stops the run, naming --bot-login,
    so no reading leaves the App's relayed answers out unseen"""
    if not bases.inside or bases.default is None:
        return None
    settings = bases.base(bases.default.removeprefix("origin/")).settings
    try:
        app_id = settings.app_id()  # S-171-12: policy reads the config, the gate none of it
    except ShipmillError as exc:
        raise GateError(f"{exc}: {PASS_LOGIN}") from None
    if app_id is None:
        return None
    login = read_login(Path(bases.checkout), app_id, repo)
    if not login:
        raise GateError(NO_APP_LOGIN.format(where=settings.where, app_id=app_id))
    return login


def _read(asked: Asked, place: Place) -> PrGate:
    deadline = time.monotonic() + asked.timeout
    notes = place.notes or sys.stderr
    bases = Bases(asked.checkout, asked.repo, place.cwd, notes)
    if asked.app and asked.bot_login is None:
        asked = replace(asked, bot_login=configured_login(bases, asked.repo, place.app_login))
    shipmill = GateShipmill(functools.partial(shipmill_cli, asked.tool), bases.checkout, asked.tool)
    run = Run(asked, bases, shipmill, running_cli(), notes)
    by = Rules(verdict_rules(key_tool(asked.tool)), verdict_args(asked.bot_login, asked.agent, asked.tool))
    probe = Probe(asked.repo)
    if asked.wait:
        probe.moved(asked.prs)  # the ETags the first poll compares with, read before the first judgment
    while True:
        reads = PassReads(Incidents(asked.repo))
        found, kept = [], {}
        for number in asked.prs:
            found.append(run.judged(number, reads))
            kept[number] = kept_of(run, by, found[-1], reads)  # S-159-6: only this pass's judgment is kept
        gates = [judgment.gate for judgment in found]
        if not asked.wait or not polls(gates) or time.monotonic() >= deadline:
            break
        while True:  # #2790: the next judgment waits until something it reads moved, or the timeout
            time.sleep(asked.interval)
            if time.monotonic() >= deadline or probe.moved(asked.prs):
                break
    exits, keeping = Exit(worst(gates)), [one for one in kept.values() if one is not None]
    if asked.park:  # it writes, so it keeps nothing
        gates = [run.parked(judgment) for judgment in found]
    elif keeping and place.store is not None:
        put_all(place.store, keeping)
    elif keeping and bases.inside:
        stored(bases.checkout, keeping)
    return PrGate(NAME, exits, tuple(PullVerdict.of(gate, run.cli) for gate in gates))


def run(argv: Sequence[str], place: Place | None = None) -> PrGate:
    parser = arguments(NAME, f"Print {HELP}.", checkout=False)
    codes = ", ".join(f"{code.value} {code.name}" for code in Exit)
    parser.epilog = f"exit code, the worst pull request's: {codes}; 2 when the gate refuses to judge"
    parser.add_argument("prs", nargs="+", type=int, help="pull request numbers")
    parser.add_argument("-R", "--repo", help="owner/name (default: the current checkout's repo)")
    parser.add_argument(
        "--wait",
        action="store_true",
        help="poll until no check is pending, on a NEEDS_DECISION pull request's head too, so its question waits for"
        " CI; between judgments, conditional reads that spend no rate limit while nothing moved (#2790)",
    )
    parser.add_argument("--interval", type=int, default=30, help="seconds between polls (default 30)")
    parser.add_argument("--timeout", type=int, default=1800, help="seconds before --wait gives up (default 1800)")
    parser.add_argument(
        "--checkout",
        help="the repo's checkout, read at origin/HEAD, else at the pull request's base branch on origin (default: ., "
        "and outside a checkout nothing is read)",
    )
    parser.add_argument(
        "--bot-login",
        help="the login agents write as, such as <slug>[bot]; its PRs are agents' (default: the App's, read by the "
        "config's [agents] app_id at the default branch, exit 2 when it can't be read; none without app_id)",
    )
    parser.add_argument("--agent", action="store_true", help="every pull request named is an agent's (a handover)")
    parser.add_argument("--maintainer-accepted", action="store_true", help=argparse.SUPPRESS)  # gone: refused by name
    parser.add_argument(
        "--tool",
        help="with [agents] on the base: where uvx gets shipmill for `zone classify` (default: "
        "shipmill==<the plugin.json version>)",
    )
    parser.add_argument(
        "--park",
        action="store_true",
        help="label each MAINTAINER_ONLY pull request role:maintainer and assign the maintainer through shipmill gh, "
        "so the gate stops handing it (#2341), and each reviewed one PENDING only for no checks in a repo with "
        "no workflow on pull_request, pull_request_target, or merge_group, its verdict kept (#2712); a "
        "land-stage write: pass it at land act or propose",
    )
    parser.add_argument(
        "--no-cache",
        action="store_true",
        help="write no pull request's facts to the item cache: the gate's tick reads and writes no row (S-158-8)",
    )
    args = parser.parse_args(argv)
    if args.maintainer_accepted:
        parser.error(MAINTAINER_ACCEPTED_GONE)
    if args.interval < 1 or args.timeout < 1:
        parser.error("--interval and --timeout must be positive")
    if args.bot_login is not None and not args.bot_login.strip():
        parser.error("--bot-login names a login, such as <slug>[bot]")
    asked = Asked(
        prs=tuple(args.prs),
        repo=args.repo,
        checkout=args.checkout,
        bot_login=args.bot_login,
        agent=args.agent,
        tool=args.tool,
        wait=args.wait,
        interval=args.interval,
        timeout=args.timeout,
        park=args.park,
        cache=not args.no_cache,
        app=True,
    )
    at = place or Place()
    return read(asked, replace(at, notes=io.StringIO()) if args.json else at)  # S-154-7: nothing on stderr
