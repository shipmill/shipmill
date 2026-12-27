"""`shipmill script specs same-approval` (D-81): whether a trusted answer given at one head of a spec's pull
request still covers its head now. The pull request's own change at each head is compared, past what is only
format, by the rule the merge gate judges by (`host.same_change`)"""

from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

from shipmill import ops
from shipmill.commands import arguments
from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.merge_verdict import GateError
from shipmill.domain.gate.spec_format import is_spec
from shipmill.host.git import Git
from shipmill.host.same_change import file_in, spec_comparison
from shipmill.host.spec_code import commit_of

NAME = "script specs same-approval"
HELP = "whether an answer at one head of a spec's pull request covers another; exits 1 when it doesn't"


class Outcome(StrEnum):
    """LANDED: the same text, whose change is part of the answered one, the rest landed on the base"""

    SAME = "same"
    LANDED = "landed"
    CHANGED = "changed"


@dataclass(frozen=True, slots=True)
class SectionChange:
    """What changed in a section since the answer: `-` at the answer, `+` now"""

    section: str
    lines: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class SameApproval(ops.Result):
    """The spec at the answered head against the head now"""

    outcome: Outcome
    spec: str
    answered: str
    head: str
    changes: tuple[SectionChange, ...]


def run(argv: Sequence[str]) -> SameApproval:
    parser = arguments(NAME, f"Say {HELP}.")
    parser.add_argument("--base", default="origin/main", help="the default branch (default: origin/main)")
    parser.add_argument("spec", metavar="SPEC", help="the spec file, docs/specs/NNN-<slug>.md")
    parser.add_argument("answered", metavar="ANSWERED_HEAD", help="the pull request's head when the answer was given")
    parser.add_argument("head", metavar="HEAD", help="its head now")
    args = parser.parse_args(argv)
    path, root = Path(args.spec), str(args.repo)
    if not is_spec(path.name) or path.is_absolute():
        raise ShipmillError(f"{path} is not a spec: a spec is docs/specs/NNN-<slug>.md, relative to the repo")
    git = Git(args.repo)
    answered, head, base = (commit_of(git, ref) for ref in (args.answered, args.head, args.base))
    try:
        read = file_in(root)
        for ref, commit in ((args.answered, answered), (args.head, head)):
            if read(commit, args.spec) is None:
                raise ShipmillError(f"{path} is not a spec at {ref}: the commit hasn't the file")
        found = spec_comparison(root, base, args.spec, answered, head)
    except GateError as exc:
        raise ShipmillError(str(exc)) from None
    assert found is not None  # both commits hold the file, and its name is a spec's
    changes = tuple(SectionChange(section, tuple(lines)) for section, lines in found.differences.items())
    outcome = Outcome.CHANGED if not found.same else Outcome.LANDED if changes else Outcome.SAME
    return SameApproval(NAME, outcome, args.spec, args.answered, args.head, changes)
