"""`shipmill review add-rule` (spec 024): a new Important rule"""

from collections.abc import Sequence

from shipmill.commands import arguments
from shipmill.host import checkout
from shipmill.host.line_files import review_files
from shipmill.host.review_files import review_in
from shipmill.ops.line_edit import LineEdited, LineText
from shipmill.ops.rubric_edit import RubricEdit

NAME = "review add-rule"
HELP = "append `- I-n: <text>` to Important, n one above any id the file's history held (spec 024)"


def run(argv: Sequence[str]) -> LineEdited:
    parser = arguments(NAME, f"{HELP[0].upper()}{HELP[1:]}.")
    parser.add_argument("text", help="the rule, one line")
    parser.add_argument("--dir", help="edit DIR/REVIEW.md instead of the root's, a missing file made by the edit")
    args = parser.parse_args(argv)
    root = checkout.top(args.repo)
    edits = RubricEdit(NAME, review_files(root), review_in(root, args.dir))
    return edits.add_rule(LineText(args.text))
