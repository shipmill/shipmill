"""`shipmill review check` (spec 024): every line that breaks a structured section of a REVIEW.md"""

from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from shipmill import ops
from shipmill.commands import arguments
from shipmill.host import checkout
from shipmill.host.review_files import review_names, review_text
from shipmill.policy import rubric

NAME = "review check"
HELP = "exit 1 naming the file, line, and rule when a REVIEW.md's structured sections break (spec 024)"


@dataclass(frozen=True, slots=True)
class ReviewCheck(ops.Result):
    """Whether every REVIEW.md is well formed, the files read, none in a repo without one, and each
    rule they break, `<file>:<line>: <rule>`"""

    well_formed: bool
    files: tuple[str, ...]
    problems: tuple[str, ...]


def read(root: Path) -> ReviewCheck:
    text = review_text(root)
    files = tuple(review_names(root))
    problems = tuple(str(problem) for file in files for problem in rubric.parse(text(file) or "", file)[1])
    return ReviewCheck(NAME, not problems, files, problems)


def run(argv: Sequence[str]) -> ReviewCheck:
    return read(checkout.top(arguments(NAME, f"Check the review rubric: {HELP}.").parse_args(argv).repo))
