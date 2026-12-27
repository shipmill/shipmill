"""`shipmill review set-cap` (spec 024): the most nits a review raises"""

from collections.abc import Sequence

from shipmill.commands import arguments
from shipmill.host import checkout
from shipmill.host.line_files import review_files
from shipmill.host.review_files import review_in
from shipmill.ops.line_edit import LineEdited
from shipmill.ops.rubric_edit import RubricEdit

NAME = "review set-cap"
HELP = "set Nits' `cap: N` line, the most nits a review raises (spec 024)"


def run(argv: Sequence[str]) -> LineEdited:
    parser = arguments(NAME, f"{HELP[0].upper()}{HELP[1:]}.")
    parser.add_argument("cap", type=int, metavar="N", help="the cap, a whole number from 0")
    parser.add_argument("--dir", help="edit DIR/REVIEW.md instead of the root's, a missing file made by the edit")
    args = parser.parse_args(argv)
    root = checkout.top(args.repo)
    edits = RubricEdit(NAME, review_files(root), review_in(root, args.dir))
    return edits.set_cap(args.cap)
