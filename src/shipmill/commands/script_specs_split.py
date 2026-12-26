"""`shipmill script specs split` (specs 013, 099 and 160): the build issues proposed for an approved spec's
criteria that no issue delivers yet. It writes nothing: a session files them, links each to those it depends on
with `shipmill link`, and puts their numbers in the spec's Issues section. The spec split is the text merged at
the base (#2343), held against the code there once more, since it may have moved"""

from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

from shipmill import ops
from shipmill.commands import arguments
from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.spec_format import UNASSIGNED
from shipmill.domain.gate.spec_split import SplitIssue, task_graph, unsplit
from shipmill.host.spec_code import approved_text, contradictions
from shipmill.host.spec_folder import DEFAULT_DIR, SpecFolder

NAME = "script specs split"
HELP = "the build issues proposed for an approved spec; exits 1 on a spec that must be settled first"


class Outcome(StrEnum):
    """DONE: every criterion is in a build issue already. PROBLEMS: the spec doesn't pass check.
    CONTRADICTED: it names what the base or the decisions log lacks"""

    SPLIT = "split"
    DONE = "done"
    PROBLEMS = "problems"
    CONTRADICTED = "contradicted"


@dataclass(frozen=True, slots=True)
class Split(ops.Result):
    """The issues to file, in order; or what stops the split, a line each"""

    outcome: Outcome
    spec: str
    path: str
    base: str
    issues: tuple[SplitIssue, ...] = ()
    problems: tuple[str, ...] = ()


def run(argv: Sequence[str], here: Path = Path(".")) -> Split:
    parser = arguments(NAME, f"Print {HELP}.", checkout=False)
    parser.add_argument("--dir", type=Path, default=DEFAULT_DIR, help="the specs folder (default: docs/specs)")
    parser.add_argument("--repo", metavar="OWNER/REPO", help="name the issues OWNER/REPO#N (default: #N)")
    parser.add_argument("--group", action="append", default=[], metavar="K,K", help="one build issue's criteria")
    parser.add_argument("--after", action="append", default=[], metavar="B:A", help="build issue B depends on A")
    parser.add_argument("--milestone", metavar="TITLE", help="put every build issue in this milestone")
    parser.add_argument(
        "--base", default="origin/main", help="the code the spec is held against (default: origin/main)"
    )
    parser.add_argument("spec", metavar="NNN", help="the spec: NNN, 7, or S-007")
    args = parser.parse_args(argv)
    spec, found = SpecFolder(here, args.dir).named(args.spec)
    if spec.status == "stopped":  # S-106-20: its project was stopped; nothing is built for it
        raise ShipmillError(f"{spec.id} is stopped; a stopped spec is never split into build issues")
    path = Path(spec.path)

    def answer(outcome: Outcome, issues: tuple[SplitIssue, ...] = (), problems: Sequence[str] = ()) -> Split:
        return Split(NAME, outcome, spec.id, path.as_posix(), args.base, issues, tuple(problems))

    # a criterion in no build issue yet is what split is for; any other problem stops it
    problems = [problem for problem in found if not problem.endswith(UNASSIGNED)]
    if problems:
        return answer(Outcome.PROBLEMS, problems=problems)
    if spec.status == "approved" and not unsplit(spec):
        if args.group or args.after:
            raise ShipmillError(f"every criterion of {spec.id} is in a build issue already; there is nothing to group")
        return answer(Outcome.DONE)
    issues = task_graph(spec, args.group, args.after, args.repo, args.milestone)
    findings = contradictions(here, path, args.base, text=approved_text(here, path, args.base))
    if findings:
        return answer(Outcome.CONTRADICTED, problems=[finding.at(path.as_posix()) for finding in findings])
    return answer(Outcome.SPLIT, issues)
