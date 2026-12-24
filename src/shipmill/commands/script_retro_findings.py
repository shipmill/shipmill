"""`shipmill script retro findings` (spec 077): what reviews raised on the pull requests closed, merged
or not, in the last --days, newest pull request first, each item with an F-n id, and every rule
proposal so far in any state. It reads GitHub at the report's priority and writes nothing"""

import datetime as dt
from collections.abc import Callable, Sequence
from dataclasses import dataclass

from shipmill import ops
from shipmill.commands import arguments
from shipmill.commands._script_retro import proposals, review_findings
from shipmill.commands._script_retro.proposals import Proposed as Proposed
from shipmill.commands._script_retro.review_findings import ClosedPull as ClosedPull
from shipmill.commands._script_retro.review_findings import Finding as Finding
from shipmill.domain.errors import ShipmillError
from shipmill.domain.grammar import RepoName
from shipmill.domain.measures.measured import timestamp
from shipmill.forge import finding_reads, gh_call, permission, retro_reads
from shipmill.forge.graphql_pages import Runner, gh_graphql
from shipmill.forge.run_reads import Command

NAME = "script retro findings"
HELP = "what reviews raised on the pull requests closed in the window, and the rule proposals so far (spec 077)"
DAYS = 28


@dataclass(frozen=True, slots=True)
class Since:
    """The window the closed pull requests are read in: --days to now"""

    start: dt.datetime
    end: dt.datetime
    days: int


@dataclass(frozen=True, slots=True)
class Findings(ops.Result):
    """The closed pull requests of the window with what their reviews raised, and the rule proposals"""

    repo: str
    window: Since
    findings: tuple[ClosedPull, ...]
    proposed: tuple[Proposed, ...]


def now() -> dt.datetime:
    return dt.datetime.now(dt.UTC).replace(microsecond=0)


@dataclass(frozen=True, slots=True)
class Sources:
    """Where findings read: gh's commands, GitHub's GraphQL, a trusted author's permission, the clock"""

    command: Command = retro_reads.run_report
    graphql: Runner = gh_graphql
    permission: permission.Read = gh_call.run
    now: Callable[[], dt.datetime] = now


def read(repo: RepoName, days: int, bots: frozenset[str], sources: Sources | None = None) -> Findings:
    """Everything read before anything is printed; a trusted author is asked about by permission where
    their association reads NONE or CONTRIBUTOR (D-223)"""
    at = Sources() if sources is None else sources
    end = at.now()
    start = end - dt.timedelta(days=days)
    with permission.reading(repo.value, at.permission):
        pulls = finding_reads.closed_since(at.command, repo, start)
        closed = [p for p in pulls if p["closedAt"] is not None and start <= timestamp(p["closedAt"]) <= end]
        closed.sort(key=lambda p: (timestamp(p["closedAt"]), p["number"]), reverse=True)
        items = finding_reads.pull_items(at.graphql, repo, closed)
        listed = review_findings.listed(closed, items, bots)
        issues = finding_reads.proposal_issues(at.command, repo)
        found = tuple(entry for entry, _ in proposals.proposals(issues, bots))
    return Findings(NAME, repo.value, Since(start, end, days), listed, found)


def run(argv: Sequence[str], sources: Sources | None = None) -> Findings:
    parser = arguments(NAME, f"Print {HELP}.")
    parser.add_argument("findings", metavar="owner/name", help="the repo")
    parser.add_argument("--days", type=int, default=DAYS, help=f"the window of closed pull requests (default {DAYS})")
    parser.add_argument("--bot", action="append", default=[], help="the App's login: its review records count")
    args = parser.parse_args(argv)
    if args.days < 1:
        parser.error(f"--days must be at least 1; give a whole number of days, {DAYS} by default")
    try:
        repo = RepoName(args.findings)
    except ShipmillError as exc:
        raise ops.refuse(ops.Code.BAD_ARGUMENTS, str(exc)) from exc
    return read(repo, args.days, frozenset(args.bot), sources)
