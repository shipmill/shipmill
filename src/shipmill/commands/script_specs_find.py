"""`shipmill script specs find`: the specs whose Behaviour touches a path or a word, such as the files of a
diff (spec 013)"""

from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

from shipmill import ops
from shipmill.commands import arguments
from shipmill.domain.gate.spec_format import touches
from shipmill.host.spec_folder import DEFAULT_DIR, SpecFolder

NAME = "script specs find"
HELP = "the specs whose Behaviour touches a path or a word; exits 1 when none does"


class Outcome(StrEnum):
    """Whether a spec matched"""

    FOUND = "found"
    NONE = "none"


@dataclass(frozen=True, slots=True)
class FoundSpec:
    """A spec that matched"""

    id: str
    title: str
    path: str


@dataclass(frozen=True, slots=True)
class Matches(ops.Result):
    """The specs that match a term"""

    outcome: Outcome
    specs: tuple[FoundSpec, ...]


def run(argv: Sequence[str]) -> Matches:
    parser = arguments(NAME, f"Print {HELP}. A path matches a backticked path, glob or folder there.")
    parser.add_argument("--dir", type=Path, default=DEFAULT_DIR, help="the specs folder (default: docs/specs)")
    parser.add_argument("terms", nargs="+", metavar="TERM")
    args = parser.parse_args(argv)
    specs, _ = SpecFolder(args.repo, args.dir).load()
    found = tuple(FoundSpec(s.id, s.title, str(s.path)) for s in specs if any(touches(s, t) for t in args.terms))
    return Matches(NAME, Outcome.FOUND if found else Outcome.NONE, found)
