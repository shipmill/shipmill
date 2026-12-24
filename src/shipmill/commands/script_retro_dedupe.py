"""`shipmill script retro dedupe` (D-10): each proposed issue title against the repo's open issues, a
DUPLICATE of the one whose title matches; else, searching the closed issues by the title's words,
DECLINED by the newest one closed as not planned whose title matches; else NEW. It exits 1 when a title
is a duplicate or was declined, so the retro opens only the new ones. It reads GitHub at the report's
priority and writes nothing"""

from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum

from shipmill import ops
from shipmill.commands import arguments
from shipmill.commands._script_retro import proposal_titles
from shipmill.commands._script_retro.proposal_titles import Verdict as Verdict
from shipmill.commands._script_retro.proposal_titles import normal
from shipmill.domain.errors import ShipmillError
from shipmill.domain.grammar import RepoName
from shipmill.forge import finding_reads, retro_reads
from shipmill.forge.run_reads import Command

NAME = "script retro dedupe"
HELP = "each proposed title against the open issues and the declined ones (D-10)"


class Outcome(StrEnum):
    NEW = "new"
    FILED = "filed or declined"


@dataclass(frozen=True, slots=True)
class Deduped(ops.Result):
    """Each proposed title's verdict, and whether every one is new"""

    outcome: Outcome
    verdicts: tuple[Verdict, ...]


def read(repo: RepoName, titles: Sequence[str], command: Command = retro_reads.run_report) -> Deduped:
    """The verdicts: the open issues read once, and the closed ones searched for each title no open
    issue matches"""
    issues = finding_reads.open_issues(command, repo)
    closed = [
        found
        for v in proposal_titles.dedupe(titles, issues)
        if v.duplicate is None
        for found in finding_reads.closed_matching(command, repo, normal(v.title))
    ]
    verdicts = tuple(proposal_titles.dedupe(titles, issues, closed))
    filed = any(v.duplicate is not None or v.declined is not None for v in verdicts)
    return Deduped(NAME, Outcome.FILED if filed else Outcome.NEW, verdicts)


def run(argv: Sequence[str], command: Command = retro_reads.run_report) -> Deduped:
    parser = arguments(NAME, f"Print {HELP}.")
    parser.add_argument("dedupe", metavar="owner/name", help="the repo")
    parser.add_argument("--title", action="append", required=True, help="a proposed issue's title")
    args = parser.parse_args(argv)
    try:
        repo = RepoName(args.dedupe)
        proposal_titles.check(args.title)  # an empty or repeated title, before any read
    except ShipmillError as exc:
        raise ops.refuse(ops.Code.BAD_ARGUMENTS, str(exc)) from exc
    return read(repo, args.title, command)
