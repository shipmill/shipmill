"""`shipmill script specs check` (specs 013, 024 and 106): every spec is well formed, the decisions it names stand
in the log, and the goals it serves are the direction's and still open. CI runs it"""

from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

from shipmill import ops
from shipmill.commands import arguments
from shipmill.host import spec_check
from shipmill.host.spec_folder import DEFAULT_DIR

NAME = "script specs check"
HELP = "every spec's format, decisions and goals; exits 1 on a problem"


class Outcome(StrEnum):
    """NO_SPECS: the repo has no specs folder, which is no problem"""

    PASSED = "passed"
    NO_SPECS = "no_specs"
    PROBLEMS = "problems"


@dataclass(frozen=True, slots=True)
class Checked(ops.Result):
    """Each problem as `<file>:<line>: <what>`"""

    outcome: Outcome
    problems: tuple[str, ...]


def read(root: Path, directory: Path = DEFAULT_DIR, decisions: Path | None = None) -> Checked:
    """The specs of the checkout at root"""
    found = spec_check.problems(root, directory, decisions)
    if found is None:
        return Checked(NAME, Outcome.NO_SPECS, ())
    return Checked(NAME, Outcome.PROBLEMS if found else Outcome.PASSED, found)


def run(argv: Sequence[str]) -> Checked:
    parser = arguments(NAME, f"Check {HELP}.")
    parser.add_argument("--dir", type=Path, default=DEFAULT_DIR, help="the specs folder (default: docs/specs)")
    parser.add_argument("--decisions", type=Path, help="the decisions log (default: DECISIONS.md or docs/decisions.md)")
    args = parser.parse_args(argv)
    return read(args.repo, args.dir, args.decisions)
