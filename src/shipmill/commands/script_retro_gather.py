"""`shipmill script retro gather` (specs 027, 030, 075 and 112): what the weekly retro starts from, this
week's measures beside the week before's with the pull requests refused or reworked, and, when asked,
the report per goal of the direction, the decision policy's counts and the review records. It writes
nothing on GitHub; it keeps the closed weeks' measures in the checkout's state folder.
`goals report` runs the same `read`"""

import datetime as dt
import hashlib
from collections.abc import Callable, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field, replace
from pathlib import Path

from shipmill import ops, policy
from shipmill.commands import arguments
from shipmill.commands.script_metrics import Counted
from shipmill.commands.script_metrics import read as measures_of
from shipmill.domain.errors import ShipmillError
from shipmill.domain.grammar import RepoName
from shipmill.domain.items.label import BLOCKER, INCIDENT
from shipmill.domain.measures import decision_tally, review_tally
from shipmill.domain.measures.decision_tally import DecisionsReport, ZoneLevel
from shipmill.domain.measures.goal_rows import NO_DIRECTION, GoalsReport
from shipmill.domain.measures.goal_work import served, spec_goals
from shipmill.domain.measures.measured import Window
from shipmill.domain.measures.retro_weeks import (
    Change,
    PullWhy,
    Week,
    WeekReport,
    classify,
    compare,
    open_window,
    weeks,
)
from shipmill.domain.measures.retro_weeks import window_before as before
from shipmill.domain.measures.review_tally import ReviewsReport
from shipmill.forge import permission, retro_reads
from shipmill.forge.graphql_pages import Runner, gh_graphql
from shipmill.forge.run_reads import Command
from shipmill.policy import direction, goal_report, requires
from shipmill.policy.decide import DecisionPolicy, zones
from shipmill.policy.direction import DIRECTION, Direction
from shipmill.policy.role_flags import maintainer_logins
from shipmill.store import report_lock, week_measures
from shipmill.store.origin_head import Git, OriginHead, origin_head, run_git, state_folder
from shipmill.store.week_measures import WeekMeasures

NAME = "script retro gather"
HELP = "what the weekly retro starts from: this week's measures beside the last, and what it asks for besides"

DIRECTION_FOLDER = "docs/product"
SPECS = "docs/specs"
DAYS = 7

MEASURED_IN = (
    "commands/script_metrics.py",
    "domain/author.py",
    "domain/errors.py",
    "domain/grammar.py",
    "domain/items/allowed_files.py",
    "domain/items/closing.py",
    "domain/items/credit.py",
    "domain/items/label.py",
    "domain/items/label_registry.py",
    "domain/items/origin.py",
    "domain/items/plan_section.py",
    "domain/marks/agent_marker.py",
    "domain/marks/codec.py",
    "domain/marks/question_family.py",
    "domain/measures/deciders.py",
    "domain/measures/measured.py",
    "domain/measures/weekly.py",
    "domain/reference.py",
    "forge/graphql_pages.py",
    "forge/measure_reads.py",
    "forge/permission.py",
)
"""The package's files that work a week's measures out, whose content a kept week's key hashes: the
domain's modules the measures reach, and the reads that say what is counted and whom the repo trusts"""


@dataclass(frozen=True, slots=True)
class Compared:
    """The week the retro is about, and the start of the one before it, which ends where it starts"""

    start: dt.datetime
    end: dt.datetime
    previous_start: dt.datetime


@dataclass(frozen=True, slots=True)
class Gathered(ops.Result):
    """The two weeks' measures, the week's refused and reworked pull requests, and each report asked
    for, null when it wasn't"""

    repo: str
    days: int
    window: Compared
    metrics: tuple[Change, ...]
    refused: tuple[PullWhy, ...]
    reworked: tuple[PullWhy, ...]
    goals: GoalsReport | None
    decisions: DecisionsReport | None
    reviews: ReviewsReport | None


@dataclass(frozen=True, slots=True)
class Decisions:
    """`--decisions`: when the counts propose a change, and the maintainer's logins"""

    bounds: decision_tally.Bounds = decision_tally.Bounds()
    maintainers: frozenset[str] = frozenset()


@dataclass(frozen=True, slots=True)
class Asked:
    """What a report is asked for: the week's length, what its measures count, and each report
    besides, None when not asked. With configured, incidents and blockers are counted by the config's
    labels at origin/HEAD, whatever counted says"""

    days: int = DAYS
    counted: Counted = Counted()
    goals: goal_report.Bounds | None = None
    decisions: Decisions | None = None
    reviews: bool = False
    configured: bool = False

    @property
    def bots(self) -> frozenset[str]:
        return self.counted.bots

    def arguments(self) -> tuple[str, ...]:
        """What the measures were asked with, as a kept week's key holds it"""
        named = [f"--environment={e}" for e in self.counted.environments]
        labels = (
            f"--incident-label={self.counted.incident_label}",
            f"--blocker-label={self.counted.blocker_label or ''}",
        )
        return (*named, *(f"--bot={b}" for b in self.bots), *labels)


def digest() -> str:
    package = Path(__file__).resolve().parents[1]
    return hashlib.sha256(b"".join((package / name).read_bytes() for name in MEASURED_IN)).hexdigest()


def now() -> dt.datetime:
    return dt.datetime.now(dt.UTC).replace(microsecond=0)


type Measured = Callable[[RepoName, Window, Counted, Runner], WeekReport]
"""A window's measures of a repo, as `script metrics` works them out"""


def measured(repo: RepoName, window: Window, counted: Counted, graphql: Runner) -> WeekReport:
    found = measures_of(repo, window, counted, graphql)
    return WeekReport(found.start, found.end, found.measures)


@dataclass(frozen=True, slots=True)
class Sources:
    """Where a report reads: the measures, GitHub's GraphQL, gh, git, the clock, and the host's
    report lock"""

    measure: Measured = measured
    graphql: Runner = gh_graphql
    command: Command = retro_reads.run_report
    git: Git = run_git
    now: Callable[[], dt.datetime] = now
    lock: Path = field(default_factory=report_lock.path_of)
    digest: Callable[[], str] = digest


def read(repo: RepoName, asked: Asked, checkout: Path, sources: Sources | None = None) -> Gathered:
    """The report, one at a time on a host (S-112-8). The
    direction, the specs and the config are read at the checkout's origin/HEAD, whatever its own
    HEAD (#1876)"""
    at = Sources() if sources is None else sources
    with report_lock.held(repo.value, at.lock), permission.reading(repo.value):  # D-223
        return _gathered(repo, asked, checkout, at)


def _gathered(repo: RepoName, asked: Asked, checkout: Path, at: Sources) -> Gathered:
    moment = at.now()
    head = None
    if asked.goals is not None or asked.decisions is not None or asked.configured:
        head = origin_head(checkout, (str(DIRECTION), DIRECTION_FOLDER, SPECS, requires.FILE), at.git)
    if head is not None and asked.configured:
        asked = labelled(asked, head)
    state = state_folder(checkout, at.git)
    folder = None if state is None else state / week_measures.FOLDER

    def measure(window: Window) -> WeekReport:
        return at.measure(repo, window, asked.counted, at.graphql)

    week = WeekMeasures(repo, asked.arguments(), at.digest(), folder, moment, measure)
    week.prune()
    served_by = None if head is None or asked.goals is None else product(head)
    levels = None if head is None or asked.decisions is None else policy_at(head)

    window = open_window(moment, asked.days)
    reports = [week(window), week(before(window.start, asked.days))]
    current, previous = reports
    refused, reworked = classify(retro_reads.closed_pulls(at.command, repo, current.start), window)
    metrics = compare(previous, current)

    goals = None
    if head is not None and asked.goals is not None:
        goals = NO_DIRECTION
        if served_by is not None:
            goals = _goals(repo, asked, asked.goals, head, served_by, reports, week, at)
    decisions = None
    if levels is not None and asked.decisions is not None:
        decisions = _decisions(repo, asked, asked.decisions, levels, window, at)
    reviews = None
    if asked.reviews:
        found = retro_reads.reviews_since(at.graphql, repo, window.start)
        reviews = review_tally.report(found, asked.bots, window)
    compared = Compared(current.start, current.end, previous.start)
    return Gathered(NAME, repo.value, asked.days, compared, metrics, refused, reworked, goals, decisions, reviews)


def product(head: OriginHead) -> Direction | None:
    """The repo's own direction at the commit, None without docs/product.md, refused when it breaks a
    rule. A component's product home is never read here, so one it can't read stops nothing (#1417)"""
    if str(DIRECTION) not in head.files:
        return None
    found = direction.read(head.text, "origin/HEAD")
    if found.direction is None:
        raise ShipmillError(
            f"{head.where(str(DIRECTION))} breaks a rule of the direction: {'; '.join(map(str, found.problems))}",
            f"run `product check --ref origin/HEAD --repo {head.checkout}`",
        )
    return found.direction


def policy_at(head: OriginHead) -> DecisionPolicy:
    """The [decisions] of the config at the commit: levels are read from the default branch (D-48);
    every zone's default without a config"""
    text = head.text(requires.FILE)
    return DecisionPolicy() if text is None else policy.load(text, head.where(requires.FILE)).decisions


def labelled(asked: Asked, head: OriginHead) -> Asked:
    """The report counting incidents by [operate] incident_label and blockers by [gates] blocker_label of
    the config at the commit, by the defaults without a config"""
    text = head.text(requires.FILE)
    incident: str = INCIDENT
    blocker: str | None = BLOCKER
    if text is not None:
        settings = policy.load(text, head.where(requires.FILE))
        incident, blocker = settings.operate.incident_label, settings.blocker_label
    return replace(asked, counted=replace(asked.counted, incident_label=incident, blocker_label=blocker))


def _goals(
    repo: RepoName,
    asked: Asked,
    bounds: goal_report.Bounds,
    head: OriginHead,
    served_by: Direction,
    reports: list[WeekReport],
    week: WeekMeasures,
    at: Sources,
) -> GoalsReport:
    start, end = reports[0].start, reports[0].end  # from a UTC midnight to now (spec 112)
    windows = [Week(start, end), *weeks(start, asked.days, max(2, bounds.stalled_weeks) - 1)]
    since = windows[-1].start
    with ThreadPoolExecutor(max_workers=1) as side:  # #2256: two paged reads, neither needing the other
        merged = side.submit(retro_reads.merged_since, at.graphql, repo, since)
        issues = retro_reads.issues_since(at.graphql, repo, since, asked.bots)
        pulls = merged.result()  # a failed issues read above is raised once this one ends

    def back(k: int) -> WeekReport:
        while len(reports) <= k:
            reports.append(week(before(reports[-1].start, asked.days)))
        return reports[k]

    def entered(goal: str) -> dt.datetime | None:
        return head.first_listed(f"^- {goal}: ", (str(DIRECTION), DIRECTION_FOLDER))

    reads = goal_report.Reads(back, entered, lambda pull: retro_reads.agent_pull(at.graphql, repo, pull))
    specs = spec_goals(head.folder(SPECS), repo.value)
    work = served(issues, pulls, windows, specs, asked.bots)
    return goal_report.report(served_by.goals, issues, pulls, windows, work, asked.days, bounds, reads, asked.bots)


def _decisions(
    repo: RepoName, asked: Asked, given: Decisions, levels: DecisionPolicy, window: Window, at: Sources
) -> DecisionsReport:
    rows = [
        ZoneLevel(zone.value, levels.level(zone).value, None if rule.floor is None else rule.floor.value)
        for zone, rule in zones().items()
    ]
    windows = weeks(window.end, asked.days, given.bounds.lower_after)
    threads = retro_reads.talks_since(at.graphql, repo, windows[-1].start)
    hours = int(levels.veto_hours)
    return decision_tally.report(threads, windows, rows, hours, given.bounds, asked.bots, given.maintainers, repo.value)


def run(argv: Sequence[str]) -> Gathered:
    parser = arguments(NAME, f"Print {HELP}.")
    parser.add_argument("gathered", metavar="owner/name", help="the repo the retro is about")
    parser.add_argument("--days", type=int, default=DAYS, help=f"each week's length in days (default {DAYS})")
    parser.add_argument("--environment", action="append", default=[], help="count only this one's deployments")
    parser.add_argument("--incident-label", default=Counted().incident_label, help="[operate] incident_label")
    parser.add_argument(
        "--bot", action="append", default=[], help="a machine user's login, trusted as shipmill's own writer"
    )
    parser.add_argument(
        "--checkout",
        type=Path,
        help="the repo's checkout: --goals and --decisions read its origin/HEAD, whatever its own HEAD, and its"
        " state folder keeps the closed weeks' measures (default: --repo's)",
    )
    parser.add_argument("--goals", action="store_true", help=f"add the report per goal of {DIRECTION}")
    limits = goal_report.Bounds()
    parser.add_argument(
        "--stalled-weeks",
        type=int,
        default=limits.stalled_weeks,
        help=f"with --goals: weeks unserved that make a goal stalled (default {limits.stalled_weeks})",
    )
    parser.add_argument(
        "--met-weeks",
        type=int,
        default=limits.met_weeks,
        help=f"with --goals: weeks met in a row counted up to (default {limits.met_weeks})",
    )
    parser.add_argument("--decisions", action="store_true", help="add the counts per zone of [decisions]")
    bounds = decision_tally.Bounds()
    for flag, default, about in (
        ("--raise-at", bounds.raise_at, "vetoes in the week that propose notify to ask"),
        ("--lower-after", bounds.lower_after, "weeks whose answered questions can propose ask to notify"),
        ("--lower-rate", bounds.lower_rate, "percent of them, 1 to 100, that took the recommended option"),
        ("--lower-min", bounds.lower_min, "answered questions a zone needs over those weeks"),
        ("--revert-days", bounds.revert_days, "days in which a revert or a reopening counts against a decided item"),
    ):
        parser.add_argument(flag, type=int, default=default, help=f"with --decisions: {about} (default {default})")
    parser.add_argument(
        "--role",
        action="append",
        default=[],
        help="with --decisions: a role's fillers as `roles --flags` prints them; a --bot login's relay"
        " is an answer only when it names a maintainer",
    )
    parser.add_argument("--reviews", action="store_true", help="add the --bot logins' review records of the week")
    args = parser.parse_args(argv)
    for flag in (
        "days",
        "stalled_weeks",
        "met_weeks",
        "raise_at",
        "lower_after",
        "lower_rate",
        "lower_min",
        "revert_days",
    ):
        if getattr(args, flag) < 1:
            parser.error(f"--{flag.replace('_', '-')} must be at least 1")
    if args.lower_rate > 100:
        parser.error("--lower-rate must be 1 to 100")
    if args.reviews and not args.bot:
        parser.error("--reviews counts the --bot logins' review records: give the App's login with --bot")
    try:
        repo = RepoName(args.gathered)
        maintainers = maintainer_logins(args.role)
    except ShipmillError as exc:
        raise ops.refuse(ops.Code.BAD_ARGUMENTS, str(exc)) from exc
    counted = Counted(
        environments=frozenset(args.environment),
        incident_label=args.incident_label,
        bots=frozenset(args.bot),
    )
    changes = decision_tally.Bounds(args.raise_at, args.lower_after, args.lower_rate, args.lower_min, args.revert_days)
    asked = Asked(
        args.days,
        counted,
        goal_report.Bounds(args.stalled_weeks, args.met_weeks) if args.goals else None,
        Decisions(changes, maintainers) if args.decisions else None,
        args.reviews,
    )
    return read(repo, asked, args.checkout or args.repo)
