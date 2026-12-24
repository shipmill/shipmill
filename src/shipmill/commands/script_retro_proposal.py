"""`shipmill script retro proposal` (spec 077): a rule proposal's body checked before it is filed. A
malformed body is refused naming its first fault; a well-formed one is a duplicate when its title
matches an earlier proposal's in any state, or waits while --max-open proposals wait on an answer
(exit 1, S-077-8); else it is new, under its title. It reads GitHub at the report's priority and writes
nothing"""

from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

from shipmill import cli_command, ops
from shipmill.commands import arguments
from shipmill.commands._script_retro import proposals
from shipmill.commands._script_retro.proposal_titles import normal
from shipmill.commands._script_retro.proposals import Proposed as Proposed
from shipmill.commands._script_retro.proposals import State as State
from shipmill.domain.errors import ShipmillError
from shipmill.domain.grammar import RepoName
from shipmill.domain.items.label import NEEDS_DECISION
from shipmill.forge import finding_reads, gh_call, permission, retro_reads
from shipmill.forge.run_reads import Command

NAME = "script retro proposal"
HELP = "check a rule proposal's body before it is filed (spec 077)"
MAX_OPEN = 3
FIX = "fix the body and check it again"


class Outcome(StrEnum):
    NEW = "new"
    DUPLICATE = "duplicate"
    FULL = "full"


@dataclass(frozen=True, slots=True)
class ProposalCheck(ops.Result):
    """A well-formed proposal's title, the earlier proposal it repeats, and how many open proposals wait
    on an answer"""

    outcome: Outcome
    title: str
    duplicate: Proposed | None
    waiting: int


def body_of(file: Path) -> str:
    try:
        return file.read_text(encoding="utf-8")
    except OSError as exc:
        raise ops.refuse(ops.Code.BAD_ARGUMENTS, f"proposal: can't read {file}: {exc.strerror}") from exc
    except UnicodeDecodeError as exc:
        raise ops.refuse(ops.Code.BAD_ARGUMENTS, f"proposal: {file} isn't UTF-8 text; write the body as UTF-8") from exc


def checked(body: str) -> str:
    """The title of a well-formed body; a malformed one refused naming its first fault"""
    render = f"`{cli_command()} marker render rule-proposal pulls=N,M place=P`"
    fault = proposals.fault(body, render)
    if fault is not None:
        raise ops.refuse(ops.Code.BAD_ARGUMENTS, f"proposal: {fault}", FIX)
    return proposals.title(body)


def read(
    title: str,
    repo: RepoName,
    bots: frozenset[str],
    max_open: int = MAX_OPEN,
    command: Command = retro_reads.run_report,
    gh: permission.Read = gh_call.run,
) -> ProposalCheck:
    """The well-formed proposal's title against the repo's rule proposals"""
    with permission.reading(repo.value, gh):  # D-223
        found = proposals.proposals(finding_reads.proposal_issues(command, repo), bots)
    waiting = sum(1 for entry, labels in found if entry.state is State.OPEN and NEEDS_DECISION in labels)
    for entry, _ in found:
        if normal(entry.title) == normal(title):
            return ProposalCheck(NAME, Outcome.DUPLICATE, title, entry, waiting)
    outcome = Outcome.FULL if waiting >= max_open else Outcome.NEW
    return ProposalCheck(NAME, outcome, title, None, waiting)


def run(
    argv: Sequence[str], command: Command = retro_reads.run_report, gh: permission.Read = gh_call.run
) -> ProposalCheck:
    parser = arguments(NAME, f"{HELP[0].upper()}{HELP[1:]}.", checkout=False)
    parser.add_argument("body_file", metavar="body-file", type=Path, help="the proposal's body, as it would be filed")
    parser.add_argument("--repo", required=True, help="owner/name")
    parser.add_argument("--bot", action="append", default=[], help="the App's login: its proposals count")
    parser.add_argument(
        "--max-open", type=int, default=MAX_OPEN, help="open proposals with needs-decision that hold back another"
    )
    args = parser.parse_args(argv)
    if args.max_open < 1:
        parser.error(f"--max-open must be at least 1, {MAX_OPEN} by default")
    try:
        repo = RepoName(args.repo)
    except ShipmillError as exc:
        raise ops.refuse(ops.Code.BAD_ARGUMENTS, str(exc)) from exc
    title = checked(body_of(args.body_file))  # a malformed body reads nothing
    return read(title, repo, frozenset(args.bot), args.max_open, command, gh)
