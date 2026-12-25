"""`shipmill script metrics` (specs 078, 109, 112 and 119): a repo's issue-to-release line measured
over a window, from what GitHub already holds. It writes nothing"""

import datetime as dt
from collections.abc import Sequence
from dataclasses import dataclass

from shipmill import ops
from shipmill.commands import arguments
from shipmill.domain.errors import ShipmillError
from shipmill.domain.grammar import RepoName
from shipmill.domain.measures.measured import Window, ending, moment_of
from shipmill.domain.measures.weekly import Measure, measures
from shipmill.forge import permission
from shipmill.forge.graphql_pages import Runner, gh_graphql
from shipmill.forge.measure_reads import fetch

NAME = "script metrics"
HELP = "a repo's issue-to-release line over a window: the DORA measures and the factory's own"

DAYS = 30
"""The window's length when neither --days nor --since is given"""


@dataclass(frozen=True, slots=True)
class Metrics(ops.Result):
    """The window, its length in days, and each measure over it"""

    repo: str
    days: float
    start: dt.datetime
    end: dt.datetime
    measures: tuple[Measure, ...]


@dataclass(frozen=True, slots=True)
class MetricsTable(ops.Result):
    """`--markdown`: the measures as a table to post on an issue"""

    markdown: str

    @classmethod
    def of(cls, found: Metrics) -> MetricsTable:
        lines = [
            f"**Factory metrics: {found.repo}, the {found.days} days to {found.end:%Y-%m-%d}**",
            "",
            "| Measure | Value | Detail |",
            "|---|---|---|",
            *(f"| {m.measure} | {m.text} | {m.detail} |" for m in found.measures),
        ]
        return cls(NAME, "\n".join(lines))


@dataclass(frozen=True, slots=True)
class Counted:
    """What a repo's own setup changes in the count: the environments whose deployments count, every
    one for none, its incident and blocker labels, the blocker's None where its gate is off, and the logins that are
    machines"""

    environments: frozenset[str] = frozenset()
    incident_label: str = "incident"
    blocker_label: str | None = "release-blocker"
    bots: frozenset[str] = frozenset()


PLAIN = Counted()
"""A repo that sets none of them"""


def read(repo: RepoName, window: Window, counted: Counted = PLAIN, graphql: Runner = gh_graphql) -> Metrics:
    """Every measure of the repo over the window"""
    with permission.reading(repo.value):  # D-223: an outsider by association is asked once this run
        data = fetch(
            repo,
            window,
            counted.environments,
            counted.incident_label,
            counted.blocker_label,
            run=graphql,
            bots=counted.bots,
            decided=True,
        )
        found = measures(data, window)
    return Metrics(NAME, repo.value, days_of(window), window.start, window.end, found)


def days_of(window: Window) -> float:
    """The window's length in days: whole days as an int, else rounded to 2 places"""
    days = (window.end - window.start) / dt.timedelta(days=1)
    return int(days) if days == int(days) else round(days, 2)


def bounds(days: int | None, since: str | None, until: str | None, now: dt.datetime) -> Window:
    """The days before --until (default now), or --since to --until (spec 112)"""
    end = ending(until, now)
    if since is None:
        days = DAYS if days is None else days
        if days < 1:
            raise ShipmillError("--days must be at least 1")
        return Window(end - dt.timedelta(days=days), end)
    if days is not None:
        raise ShipmillError("--since and --days both set the window's start; give one")
    start = moment_of(since, "--since")
    if start >= end:
        raise ShipmillError(f"--since must be before the window's end, {end.isoformat()}; got {since}")
    return Window(start, end)


def run(argv: Sequence[str]) -> Metrics | MetricsTable:
    parser = arguments(NAME, f"Print {HELP}.")
    parser.add_argument("measured", metavar="owner/name", help="the repo to measure")
    parser.add_argument("--days", type=int, help=f"the window, in days before --until (default {DAYS})")
    parser.add_argument("--since", help="the window's start: a date (its 00:00 UTC) or a time with its offset")
    parser.add_argument("--until", help="the window's end: a date or a time with its offset (default now)")
    parser.add_argument("--environment", action="append", default=[], help="count only this one's deployments")
    parser.add_argument("--incident-label", default=PLAIN.incident_label, help="[operate] incident_label")
    parser.add_argument("--blocker-label", default=PLAIN.blocker_label)
    parser.add_argument("--bot", action="append", default=[], help="a machine user's login, not a person")
    parser.add_argument("--markdown", action="store_true", help="a table to post on the tracking issue")
    args = parser.parse_args(argv)
    if args.markdown and args.json:
        parser.error("--markdown and --json each choose the output; give one")
    try:
        repo = RepoName(args.measured)
        window = bounds(args.days, args.since, args.until, dt.datetime.now(dt.UTC))
    except ShipmillError as exc:
        raise ops.refuse(ops.Code.BAD_ARGUMENTS, str(exc)) from exc
    counted = Counted(frozenset(args.environment), args.incident_label, args.blocker_label, frozenset(args.bot))
    found = read(repo, window, counted)
    return MetricsTable.of(found) if args.markdown else found
