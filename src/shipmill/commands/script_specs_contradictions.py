"""`shipmill script specs contradictions` (spec 099): what one spec's Behaviour and Acceptance criteria name in
code spans that the code at a ref or the decisions log lacks. `script specs split` and `shipmill spec open` run
the same check. The code is read through git at the ref, never from the working tree"""

from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

from shipmill import ops
from shipmill.commands import arguments
from shipmill.domain.gate.spec_names import Finding
from shipmill.host.spec_code import contradictions

NAME = "script specs contradictions"
HELP = "what a spec names that the code at a ref or the decisions log lacks; exits 1 on a finding"


class Outcome(StrEnum):
    """Whether the spec names anything the code or the log lacks"""

    NONE = "none"
    FOUND = "found"


@dataclass(frozen=True, slots=True)
class Contradictions(ops.Result):
    """The findings, by the spec's line"""

    outcome: Outcome
    spec: str
    base: str
    findings: tuple[Finding, ...]


def run(argv: Sequence[str]) -> Contradictions:
    parser = arguments(NAME, f"Print {HELP}. A name on a Behaviour line starting `Adds:` is never missing.")
    parser.add_argument("--base", default="origin/main", help="the code to read, through git (default: origin/main)")
    parser.add_argument("--decisions", type=Path, help="the decisions log (default: DECISIONS.md or docs/decisions.md)")
    parser.add_argument(
        "--new-only", action="store_true", help="only the findings the spec's copy at the base doesn't also yield"
    )
    parser.add_argument("spec", type=Path, metavar="SPEC", help="the spec file, docs/specs/NNN-<slug>.md")
    args = parser.parse_args(argv)
    found = contradictions(args.repo, args.spec, args.base, args.decisions, new_only=args.new_only)
    return Contradictions(NAME, Outcome.FOUND if found else Outcome.NONE, args.spec.as_posix(), args.base, found)
