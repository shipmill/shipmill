"""`shipmill review retire` (spec 024): an Important rule or a Protected areas item taken out"""

from collections.abc import Sequence

from shipmill.commands import arguments
from shipmill.host import checkout
from shipmill.host.line_files import review_files
from shipmill.host.review_files import review_in
from shipmill.ops.line_edit import LineEdited
from shipmill.ops.rubric_edit import RubricEdit

NAME = "review retire"
HELP = "remove an Important rule by its id (I-n) or a Protected areas item by its glob (spec 024)"


def run(argv: Sequence[str]) -> LineEdited:
    parser = arguments(NAME, f"{HELP[0].upper()}{HELP[1:]}.")
    parser.add_argument("target", metavar="I-n|GLOB", help="the rule's id or the protected glob")
    parser.add_argument("--dir", help="edit DIR/REVIEW.md instead of the root's, a missing file made by the edit")
    args = parser.parse_args(argv)
    root = checkout.top(args.repo)
    edits = RubricEdit(NAME, review_files(root), review_in(root, args.dir))
    return edits.retire(args.target)
