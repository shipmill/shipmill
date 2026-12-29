"""`shipmill script decisions check`: the decisions log is well formed. No id is there twice, each entry
of a folder is in the file named by its id, its supersede links agree
both ways, each Zone names a zone of the decision policy (spec 030), and no git conflict marker is left in it"""

from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

from shipmill import ops
from shipmill.commands import arguments
from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.decision_log import NO_LOG
from shipmill.host.decision_file import LOG_HELP, DecisionFile
from shipmill.policy.decide import ZONES

NAME = "script decisions check"
HELP = "the decisions log's format, ids and links; exits 1 on a problem"


class Outcome(StrEnum):
    """Whether the log is well formed"""

    PASSED = "passed"
    PROBLEMS = "problems"


@dataclass(frozen=True, slots=True)
class LogChecked(ops.Result):
    """The log's file or folder, and each problem in it"""

    outcome: Outcome
    file: str
    problems: tuple[str, ...]


def run(argv: Sequence[str]) -> LogChecked:
    parser = arguments(NAME, f"Check {HELP}.")
    parser.add_argument("--file", type=Path, help=LOG_HELP)
    args = parser.parse_args(argv)
    log = DecisionFile.found(args.repo, args.file)
    if log is None:
        raise ShipmillError(f"{NO_LOG}: nothing has been decided yet")
    problems = log.log().problems(tuple(ZONES))
    return LogChecked(NAME, Outcome.PROBLEMS if problems else Outcome.PASSED, str(log.path), tuple(problems))
