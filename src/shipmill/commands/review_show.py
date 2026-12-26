"""`shipmill review show` (spec 024): the review rubric that applies to the files a change touches, for a
reviewer's brief"""

from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from shipmill import cli_command, ops
from shipmill.commands import arguments
from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.protected import Protected
from shipmill.host import checkout
from shipmill.host.review_files import applying, review_text
from shipmill.policy import rubric
from shipmill.policy.rubric import Free, Rubric

NAME = "review show"
HELP = "the rubric that applies to the changed files: the root's and their directories' merged (spec 024)"


@dataclass(frozen=True, slots=True)
class RuleShown:
    """An Important rule by the id a finding cites, a subdirectory's with its folder"""

    id: str
    text: str
    file: str


@dataclass(frozen=True, slots=True)
class RubricShown:
    important: tuple[RuleShown, ...]
    cap: int
    protected: tuple[Protected, ...]
    free: tuple[Free, ...]


@dataclass(frozen=True, slots=True)
class ReviewShow(ops.Result):
    rubric: RubricShown


def read(found: Rubric) -> ReviewShow:
    rules = tuple(RuleShown(rule.cited, rule.text, rule.file) for rule in found.important)
    return ReviewShow(NAME, RubricShown(rules, found.effective_cap, found.protected, found.free))


def merged(root: Path, paths: Sequence[str]) -> Rubric:
    """The rubric for changes to paths, the root's alone without any; refused when a REVIEW.md it reads
    breaks its format"""
    text = review_text(root)
    parsed = [rubric.parse(text(file) or "", file) for file in applying(root, paths)]
    problems = [str(problem) for _, found in parsed for problem in found]
    if problems:
        raise ShipmillError(
            "REVIEW.md is malformed:\n" + "\n".join(problems), f"fix it, then run `{cli_command()} review check`"
        )
    return rubric.merge(found for found, _ in parsed)


def run(argv: Sequence[str]) -> ReviewShow:
    parser = arguments(NAME, f"Print {HELP}.")
    parser.add_argument("--path", action="append", default=[], metavar="FILE", help="a changed file (repeatable)")
    args = parser.parse_args(argv)
    return read(merged(checkout.top(args.repo), args.path))
