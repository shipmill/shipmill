"""`shipmill script fleet queue` (spec 069): only what waits on the maintainer, across every repo of a fleet
file, oldest first, or with --order impact by how many open issues each item holds (spec 086). Each repo's
state reads run on a fresh clone and name the items, and GitHub times them. It keeps no state and writes
nothing"""

import datetime as dt
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

from shipmill import ops, policy
from shipmill.commands import arguments
from shipmill.commands._script_fleet import ordering, rows, specs, steps, waiting
from shipmill.commands._script_fleet.ordering import Order as Order
from shipmill.commands._script_fleet.steps import Outcome as Outcome
from shipmill.commands._script_fleet.steps import RepoError as RepoError
from shipmill.commands._script_fleet.steps import StepFailed
from shipmill.commands._script_fleet.waiting import Item
from shipmill.commands._script_fleet.waiting import Kind as Kind
from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.merge_verdict import GateError
from shipmill.domain.grammar import LOGIN, RepoName
from shipmill.domain.items.answers import answerers
from shipmill.domain.items.pull_text import spec_refs
from shipmill.forge import fleet_reads
from shipmill.forge.fleet_reads import Clones
from shipmill.host import checkout
from shipmill.ops.gate_answer import ACCEPTED_SPEC, newest_question
from shipmill.ops.gate_thread import comments_of
from shipmill.policy import direction
from shipmill.policy import fleet as fleet_file
from shipmill.policy.direction import DIRECTION
from shipmill.policy.fleet import FleetRepo
from shipmill.policy.role_flags import maintainer_logins
from shipmill.policy.table import CONFIG_PATH
from shipmill.policy.triage_settings import TriageSettings

NAME = "script fleet queue"
HELP = "what waits on the maintainer across a fleet file's repos, oldest first (spec 069)"


@dataclass(frozen=True, slots=True)
class Waiting:
    """One row of the queue: the item, what it asks of the maintainer, and how long it has waited; `holds` is
    how many open issues wait on it, null without --order impact"""

    repo: str
    kind: Kind
    number: int
    url: str
    asked: str
    title: str
    since: str
    waited_minutes: int
    holds: int | None

    @classmethod
    def of(cls, item: Item, now: dt.datetime) -> Waiting:
        since = f"{item.since.astimezone(dt.UTC):%Y-%m-%dT%H:%M:%SZ}"
        waited = item.waited(now)
        return cls(item.repo, item.kind, item.number, item.url, item.asked, item.title, since, waited, item.holds)


@dataclass(frozen=True, slots=True)
class Queue(ops.Result):
    """The rows in `order`, for the reader `login`, and each repo whose read failed; `impact_error` is why the
    walk of --order impact failed, which leaves the rows oldest first, else null"""

    outcome: Outcome
    login: str
    order: Order
    items: tuple[Waiting, ...]
    errors: tuple[RepoError, ...]
    impact_error: str | None


@dataclass(frozen=True, slots=True)
class Reader:
    """Whose queue it is: the reader's login, and the gate's App, whose items are trusted (D-16)"""

    login: str
    bot_login: str | None

    @classmethod
    def of(cls, login: str | None, bot_login: str | None, execute: fleet_reads.Run) -> Reader:
        """login, else the authenticated gh user's; one that is no GitHub login is refused"""
        if bot_login is not None and LOGIN.fullmatch(bot_login) is None:
            raise ops.refuse(ops.Code.BAD_ARGUMENTS, "--bot-login must be a GitHub login, such as <slug>[bot]")
        if login is None:
            ran = execute(fleet_reads.READER)
            if ran.returncode != 0:
                said = (fleet_reads.why(ran) or f"it exited {ran.returncode}").splitlines()[0]
                raise ops.refuse(ops.Code.FAILED, f"gh api user: {said}", "pass --login")
            login = ran.stdout.strip()
        if LOGIN.fullmatch(login) is None:
            raise ops.refuse(ops.Code.BAD_ARGUMENTS, f"{login!r} is not a GitHub login")
        return cls(login, bot_login)


def now() -> dt.datetime:
    return dt.datetime.now(dt.UTC).replace(microsecond=0)


def gate_readers() -> specs.GateReaders:
    """The merge gate's own readers of a spec pull request"""

    def comments(node: dict[str, Any], where: str) -> list[dict[str, Any]]:
        try:
            return comments_of(node, where)[0]
        except GateError as exc:
            raise StepFailed(steps.GRAPHQL, f"error: {exc}") from None

    return specs.GateReaders(spec_refs, comments, newest_question, direction.edits, ACCEPTED_SPEC)


def triage_home(settings: policy.Settings | None, repo: RepoName) -> str | None:
    """The --home of the repo's triage read: its [product] home in a component, the repo itself in the home
    repo, whose coordinator routes its own upstream reports (#1487), else None"""
    if settings is None or settings.product is None:
        return None
    return settings.product.home or repo.value


def ended(step: str, ran: fleet_reads.Ran) -> steps.Ended:
    return steps.Ended(step, ran.returncode, ran.stdout, fleet_reads.why(ran))


@dataclass(frozen=True, slots=True)
class RepoRead:
    """One repo's reads on its clone"""

    entry: FleetRepo
    clone: Path
    execute: fleet_reads.Run
    reader: Reader
    gate: specs.GateReaders

    @property
    def repo(self) -> str:
        return self.entry.repo.value

    def items(self) -> tuple[Item, ...]:
        """The repo's rows: the clone's roles, the trusted watch and the state reads name the items, GitHub
        times them, and an item in QUESTION is in no other row (S-069-6). The roles come first: a queue is
        never read without them (#1409)"""
        roles = self.roles()
        with steps.step(str(CONFIG_PATH)):
            settings = checkout.settings(self.clone)
        bot = self.reader.bot_login
        cmd = fleet_reads.queue_watch_command(self.entry, self.clone, bot)
        seen = ended(steps.WATCH, self.execute(cmd)).answer("rows", "notes")["rows"]
        config = None if settings is None else (self.clone / CONFIG_PATH).absolute()
        home, own = triage_home(settings, self.entry.repo), TriageSettings.of(settings).incident
        cmd = fleet_reads.triage_command(self.entry.repo, bot, roles, home, config)
        triaged = ended(steps.TRIAGE, self.execute(cmd, cwd=self.clone)).answer("rows", "room", "notes")["rows"]
        cmd = fleet_reads.intake_command(self.entry.repo, bot, (self.clone / DIRECTION).is_file(), roles)
        answer = ended(steps.INTAKE, self.execute(cmd, cwd=self.clone)).answer("autonomy", "rows", "notes")
        taken_in = [*answer["rows"], *(answer.get("plans") or ())]

        kinds = waiting.wanted(rows.watch_rows(self.repo, seen))
        mine = waiting.person_items(triaged, self.repo, self.reader.login)
        intake = waiting.intake_items(taken_in, self.repo)
        unowned = dict.fromkeys(waiting.upstream_items(triaged, self.repo), Kind.UPSTREAM)
        for number, kind in (*dict.fromkeys(mine, Kind.YOUR_ITEM).items(), *intake.items(), *unowned.items()):
            kinds.setdefault(number, kind)
        given = {**waiting.plan_holds_met(taken_in, self.repo), **mine}  # in both: YOUR_ITEM, as kinds has it
        notes = waiting.intake_notes(taken_in, self.repo)
        with steps.step(steps.ROLES):
            maintainers = maintainer_logins(roles)
        with steps.step(steps.GRAPHQL):
            found = [
                # S-106-26: a note is its intake row's only, never a QUESTION's
                replace(item, note=notes.get(item.number)) if intake.get(item.number) is item.kind else item
                for item in self.timed(kinds, given, maintainers, self.entry.incident_label or own)
            ]
            return (*found, *self.spec_items(maintainers, {item.number for item in found}))

    def roles(self) -> list[str]:
        with steps.step(steps.ROLES):
            ran = fleet_reads.roles(self.execute, self.clone)
        return waiting.role_values(ended(steps.ROLES, ran).printed(), self.repo)

    def timed(
        self, kinds: dict[int, Kind], given: dict[int, dt.datetime], maintainers: frozenset[str], incident: str
    ) -> list[Item]:
        """The rows of the items the state reads named, from batched GraphQL reads; given holds the times a
        state read already gave"""
        found: list[Item] = []
        numbers = sorted(kinds)
        for start in range(0, len(numbers), fleet_reads.CHUNK):
            chunk = numbers[start : start + fleet_reads.CHUNK]
            cmd = fleet_reads.graphql_command(self.entry.repo, fleet_reads.items_query(chunk))
            answer = ended(steps.GRAPHQL, self.execute(cmd)).printed()
            nodes = waiting.repository(answer, f"{steps.GRAPHQL} for {self.repo}")
            for number in chunk:
                node = nodes.get(f"i{number}")
                if not isinstance(node, dict):
                    raise StepFailed(steps.GRAPHQL, f"#{number} is no issue or pull request")
                bot = self.reader.bot_login
                item = waiting.queue_item(
                    self.repo, kinds[number], node, bot, given.get(number), answerers(maintainers), incident
                )
                found += [] if item is None else [item]
        return found

    def spec_items(self, maintainers: frozenset[str], taken: set[int]) -> list[Item]:
        """The SPEC_TO_MERGE rows of every open pull request, a page at a time, save the items another row
        already holds"""
        found: list[Item] = []
        cursor: str | None = None
        while True:
            ran = self.execute(fleet_reads.pulls_command(self.entry.repo, cursor))
            pulls, cursor = specs.pulls_page(ended(steps.GRAPHQL, ran).printed(), self.repo)
            for node in pulls:
                item = specs.spec_item(self.repo, node, self.reader.bot_login, maintainers, self.gate)
                found += [] if item is None or item.number in taken else [item]
            if cursor is None:
                return found


def of_repo(
    entry: FleetRepo, clones: Clones, execute: fleet_reads.Run, reader: Reader, gate: specs.GateReaders
) -> tuple[Item, ...] | RepoError:
    """One repo's rows, or the step of its read that failed (#3446)"""
    try:
        clone, cloned = clones.of(entry.repo)
        ended(steps.CLONE, cloned).printed()
        return RepoRead(entry, clone, execute, reader, gate).items()
    except StepFailed as failed:
        return RepoError.of(entry.repo.value, failed)


def impacted(
    items: tuple[Item, ...], fleet: Sequence[FleetRepo], execute: fleet_reads.Run, bot_login: str | None
) -> tuple[Item, ...]:
    """The rows by impact; a walk that fails raises StepFailed"""
    ran = execute(fleet_reads.impact_command([entry.repo for entry in fleet], bot_login))
    return ordering.by_impact(items, ordering.impact_counts(ended(ordering.IMPACT_STEP, ran).printed()))


def read(
    fleet: Sequence[FleetRepo],
    clones: Clones,
    reader: Reader,
    execute: fleet_reads.Run = fleet_reads.run,
    clock: Callable[[], dt.datetime] = now,
    order: Order = Order.AGE,
    jobs: int = 1,
) -> Queue:
    """Every repo's rows in one list, at most jobs repos read at once"""
    gate = gate_readers()
    found = fleet_reads.in_order(lambda entry: of_repo(entry, clones, execute, reader, gate), fleet, jobs)
    items, errors = ordering.gathered(found)
    failed: str | None = None
    if order is Order.IMPACT:
        try:
            items = impacted(items, fleet, execute, reader.bot_login)
        except StepFailed as exc:
            order, failed = Order.AGE, str(exc)
    at = clock()
    outcome = Outcome.of(bool(errors) or failed is not None, bool(items))
    return Queue(NAME, outcome, reader.login, order, tuple(Waiting.of(i, at) for i in items), errors, failed)


def run(
    argv: Sequence[str], execute: fleet_reads.Run = fleet_reads.run, clock: Callable[[], dt.datetime] = now
) -> Queue:
    parser = arguments(NAME, f"Print {HELP}.")
    parser.add_argument("--fleet", required=True, type=Path, help="the fleet file: [[repos]] tables of TOML")
    parser.add_argument("--login", help="the reader (default: the authenticated gh user)")
    parser.add_argument("--bot-login", help="the gate's App, <slug>[bot], whose items are trusted (D-16)")
    parser.add_argument(
        "--order",
        choices=[order.value for order in Order],
        default=Order.AGE.value,
        help="age: oldest first (default); impact: most open issues held first, then oldest (spec 086)",
    )
    args = parser.parse_args(argv)
    try:
        fleet = fleet_file.fleet(args.fleet)
    except ShipmillError as exc:
        raise ops.refuse(ops.Code.BAD_ARGUMENTS, str(exc)) from exc
    reader = Reader.of(args.login, args.bot_login, execute)
    with fleet_reads.clones(execute) as clones:
        return read(fleet, clones, reader, execute, clock, Order(args.order))
