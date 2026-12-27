"""`shipmill script specs criteria`: one spec's acceptance criteria, and the problems of its file (spec 013)"""

from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

from shipmill import ops
from shipmill.commands import arguments
from shipmill.host.spec_folder import DEFAULT_DIR, SpecFolder

NAME = "script specs criteria"
HELP = "one spec's acceptance criteria; exits 1 when its file has a problem"


class Outcome(StrEnum):
    """Whether the spec's file is well formed"""

    READ = "read"
    PROBLEMS = "problems"


@dataclass(frozen=True, slots=True)
class CriterionText:
    """A criterion as the spec states it"""

    id: str
    text: str


@dataclass(frozen=True, slots=True)
class Criteria(ops.Result):
    """The spec's criteria, and what is wrong in its file"""

    outcome: Outcome
    criteria: tuple[CriterionText, ...]
    problems: tuple[str, ...]


def run(argv: Sequence[str]) -> Criteria:
    parser = arguments(NAME, f"Print {HELP}.")
    parser.add_argument("--dir", type=Path, default=DEFAULT_DIR, help="the specs folder (default: docs/specs)")
    parser.add_argument("spec", metavar="NNN", help="the spec: NNN, 7, or S-007")
    args = parser.parse_args(argv)
    spec, problems = SpecFolder(args.repo, args.dir).named(args.spec)
    listed = tuple(CriterionText(f"{spec.id}-{c.number}", c.text) for c in spec.criteria)
    return Criteria(NAME, Outcome.PROBLEMS if problems else Outcome.READ, listed, tuple(problems))
