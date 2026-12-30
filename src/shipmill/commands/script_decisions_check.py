"""`shipmill script decisions check`: the decisions log is well formed. No id is there twice, its supersede links agree
both ways, each Zone names a zone of the decision policy (spec 030), and no git conflict marker is left in it"""

from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

from shipmill import ops
from shipmill.commands import arguments
from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate import decision_log
from shipmill.host.decision_file import DecisionFile
from shipmill.policy.decide import ZONES

NAME = "script decisions check"
HELP = "the decisions log's format, ids and links; exits 1 on a problem"


class Outcome(StrEnum):
    """Whether the log is well formed"""

    PASSED = "passed"
    PROBLEMS = "problems"


@dataclass(frozen=True, slots=True)
class LogChecked(ops.Result):
    """The log's file and each problem in it"""

    outcome: Outcome
    file: str
    problems: tuple[str, ...]


def run(argv: Sequence[str]) -> LogChecked:
    parser = arguments(NAME, f"Check {HELP}.")
    parser.add_argument("--file", type=Path, help="the log (default: DECISIONS.md or docs/decisions.md)")
    args = parser.parse_args(argv)
    log = DecisionFile.found(args.repo, args.file)
    if log is None:
        raise ShipmillError(f"no {' or '.join(decision_log.LOGS)}: nothing has been decided yet")
    entries, problems = decision_log.parse(log.text())
    problems += decision_log.check(entries, tuple(ZONES))
    return LogChecked(NAME, Outcome.PROBLEMS if problems else Outcome.PASSED, str(log.path), tuple(problems))
