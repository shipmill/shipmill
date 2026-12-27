"""`shipmill script decisions find`: the active decisions a path or a word falls under, such as the files of a diff,
which a design and a review hold the change to. A repo with no log has decided nothing, so none applies"""

from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

from shipmill import ops
from shipmill.commands import arguments
from shipmill.domain.gate import decision_log
from shipmill.host.decision_file import DecisionFile

NAME = "script decisions find"
HELP = "the active decisions a path or a word falls under; exits 1 when the log has none"


class Outcome(StrEnum):
    """NO_LOG: the repo has decided nothing yet, which is no failure"""

    FOUND = "found"
    NONE = "none"
    NO_LOG = "no_log"


@dataclass(frozen=True, slots=True)
class Decision:
    """An entry that matched"""

    id: str
    title: str
    rule: str


@dataclass(frozen=True, slots=True)
class Applying(ops.Result):
    """The entries that match a term"""

    outcome: Outcome
    decisions: tuple[Decision, ...]


def run(argv: Sequence[str]) -> Applying:
    parser = arguments(NAME, f"Print {HELP}. A path matches a path, glob or folder of an entry's Applies to.")
    parser.add_argument("--file", type=Path, help="the log (default: DECISIONS.md or docs/decisions.md)")
    parser.add_argument("--all", action="store_true", help="include superseded entries")
    parser.add_argument("terms", nargs="+", metavar="TERM")
    args = parser.parse_args(argv)
    log = DecisionFile.found(args.repo, args.file)
    if log is None:
        return Applying(NAME, Outcome.NO_LOG, ())
    entries, _ = decision_log.parse(log.text())
    found = tuple(
        Decision(f"D-{entry.number}", entry.title, entry.fields.get("Rule", ""))
        for entry in entries
        if (args.all or entry.active) and any(decision_log.matches(entry, term) for term in args.terms)
    )
    return Applying(NAME, Outcome.FOUND if found else Outcome.NONE, found)
