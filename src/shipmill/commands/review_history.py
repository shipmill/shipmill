"""`shipmill review history <N>` (spec 073): the history of the files a pull request touches, read
from the checkout and GitHub alone (D-6). Every read comes before the answer is made, so a failed
one prints a refusal and never a part of the history (S-073-8)"""

import datetime as dt
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from shipmill import ops, policy
from shipmill.commands import arguments
from shipmill.domain.errors import ShipmillError
from shipmill.domain.items import area_history
from shipmill.domain.items.area_history import Incident, OpenPullRequest, Revert, SettledDecision, Span, Trust, numbered
from shipmill.domain.items.label import INCIDENT
from shipmill.forge.area_reads import Gh, GhReads, Reads
from shipmill.policy import requires
from shipmill.store.area_log import AreaLog

NAME = "review history"
HELP = "the history of the files a pull request touches: reverts, settled decisions, incidents, open pull requests"
DAYS = 180
LIMIT = 10


@dataclass(frozen=True, slots=True)
class Matched:
    """How many items of each kind the span holds, shown or not"""

    reverts: int
    settled_decisions: int
    incidents: int
    open_pull_requests: int


@dataclass(frozen=True, slots=True)
class ReviewHistory(ops.Result):
    """A pull request's files, the span read, and the newest items of each kind, `H-1` on"""

    pull: int
    files: tuple[str, ...]
    days: int
    since: dt.datetime
    until: dt.datetime
    before: str | None
    reverts: tuple[Revert, ...]
    settled_decisions: tuple[SettledDecision, ...]
    incidents: tuple[Incident, ...]
    open_pull_requests: tuple[OpenPullRequest, ...]
    matched: Matched


@dataclass(frozen=True, slots=True)
class Configured:
    """What the checkout's config says of the history: the App its agents write as, and the label of
    its incident issues"""

    app_id: int | None = None
    incident_label: str = INCIDENT

    @classmethod
    def of(cls, checkout: Path) -> Configured:
        """The config read whole and strictly; the defaults with no config file"""
        path = checkout / requires.FILE
        if not path.is_file():
            return cls()
        settings = policy.load(path.read_text(encoding="utf-8"), str(path))
        app_id = None if settings.agents is None else settings.agents.app_id
        return cls(app_id, settings.operate.incident_label)


def span_of(log: AreaLog, days: int, before: str | None, now: dt.datetime) -> Span:
    """--days back from --before's committer date, or from now"""
    if before is None:
        return Span(now - dt.timedelta(days=days), now)
    found = log.commit(before)
    if found is None:
        raise ops.refuse(
            ops.Code.BAD_ARGUMENTS,
            f"--before {before!r} is no commit of the checkout {log.root}",
            f"name a commit's SHA it holds, or `git -C {log.root} fetch origin` first",
        )
    sha, at = found
    return Span(at - dt.timedelta(days=days), at, sha)


def read(
    number: int,
    log: AreaLog,
    span: Span,
    limit: int = LIMIT,
    configured: Configured | None = None,
    reads: Reads | None = None,
) -> ReviewHistory:
    """The history of the files pull request #number touches, at most limit items of a kind"""
    configured = Configured.of(log.root) if configured is None else configured
    github = GhReads(Gh.of(log.root)) if reads is None else reads
    touched = github.touched(number)
    if touched is None:
        raise ops.refuse(
            ops.Code.BAD_ARGUMENTS,
            f"GitHub has no pull request #{number} in this checkout's repo",
            "give the number of an open or merged pull request, as `gh pr list` names it",
        )
    repository = github.repository()
    trust = Trust(configured.app_id, github.app_id)
    commits = log.commits(repository.default, touched, span) if touched else []
    numbers = sorted({commit.pull for commit in commits if commit.pull not in (None, number)} - {None}, key=int)
    pulls = dict(github.pulls(numbers)) if numbers else {}
    quoted = sorted(area_history.named(commits, pulls, repository.slug, trust) - set(numbers))
    if quoted:
        pulls |= github.pulls(quoted)
    issues = github.incidents(configured.incident_label) if touched else ()
    postmortems = log.postmortems(repository.default, span) if touched else []

    def files_of(other: int) -> tuple[str, ...]:
        files = github.touched(other)
        if files is None:
            raise ShipmillError(f"GitHub listed open pull request #{other} and then had no files of it: run it again")
        return files

    reverts = area_history.reverts(commits, pulls, repository.slug, trust)
    settled = area_history.settled(commits, pulls, number, span, trust)
    incidents = area_history.incidents(issues, postmortems, touched, span, trust)
    others = area_history.open_pulls(repository.pulls, number, touched, span, files_of, trust)
    shown = numbered(reverts[:limit], 1)
    decided = numbered(settled[:limit], 1 + len(shown))
    broken = numbered(incidents[:limit], 1 + len(shown) + len(decided))
    opened = numbered(others[:limit], 1 + len(shown) + len(decided) + len(broken))
    return ReviewHistory(
        command=NAME,
        pull=number,
        files=touched,
        days=(span.end - span.start).days,
        since=span.start,
        until=span.end,
        before=span.before,
        reverts=shown,
        settled_decisions=decided,
        incidents=broken,
        open_pull_requests=opened,
        matched=Matched(len(reverts), len(settled), len(incidents), len(others)),
    )


def run(argv: Sequence[str], reads: Reads | None = None, now: dt.datetime | None = None) -> ReviewHistory:
    parser = arguments(NAME, f"Print {HELP} (spec 073).")
    parser.add_argument("number", type=int, metavar="N", help="the pull request")
    parser.add_argument("--days", type=int, default=DAYS, help=f"the days of history read (default {DAYS})")
    parser.add_argument("--limit", type=int, default=LIMIT, help=f"the most items per kind (default {LIMIT})")
    parser.add_argument(
        "--before", metavar="SHA", help="read the history as it stood at this commit: only items dated before it count"
    )
    args = parser.parse_args(argv)
    for name, given, what in (
        ("N", args.number, "the pull request's number"),
        ("--days", args.days, f"the days of history to read (default {DAYS})"),
        ("--limit", args.limit, f"the most items per kind (default {LIMIT})"),
    ):
        if given < 1:
            raise ops.refuse(ops.Code.BAD_ARGUMENTS, f"{name} {given}: give {what}, a whole number from 1")
    log = AreaLog.of(args.repo)
    span = span_of(log, args.days, args.before, now or dt.datetime.now(dt.UTC))
    return read(args.number, log, span, args.limit, reads=reads)
