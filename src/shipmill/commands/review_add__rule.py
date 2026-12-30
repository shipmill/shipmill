"""`shipmill review add-rule` (spec 024): a new Important rule"""

from collections.abc import Sequence

from shipmill.commands import arguments
from shipmill.commands.frame import At, desk
from shipmill.forge.id_refs import IdRefs
from shipmill.host import checkout
from shipmill.host.line_files import review_files
from shipmill.host.review_files import review_in
from shipmill.ops.ids import UNRESERVED, UNRESERVED_HELP, Counted, InUse, Reserving
from shipmill.ops.line_edit import LineAdded, LineText
from shipmill.ops.rubric_edit import RubricEdit

NAME = "review add-rule"
HELP = "append `- I-n: <text>` to Important, n above any the file's history held, reserved on GitHub (specs 024, 177)"


def run(argv: Sequence[str], at: At[object] = desk) -> LineAdded:
    parser = arguments(NAME, f"{HELP[0].upper()}{HELP[1:]}.")
    parser.add_argument("text", help="the rule, one line")
    parser.add_argument("--dir", help="edit DIR/REVIEW.md instead of the root's, a missing file made by the edit")
    parser.add_argument(UNRESERVED, action="store_true", help=UNRESERVED_HELP)
    args = parser.parse_args(argv)

    def connect() -> InUse:
        here = at(args.repo, NAME, write=True)
        return InUse(IdRefs(here.top, here.writer, work=True))

    root = checkout.top(args.repo)
    edits = RubricEdit(NAME, review_files(root), review_in(root, args.dir))
    return edits.add_rule(LineText(args.text), Counted() if args.unreserved else Reserving(connect))
