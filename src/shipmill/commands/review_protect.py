"""`shipmill review protect` (spec 024): a new Protected areas item"""

from collections.abc import Sequence

from shipmill.commands import arguments
from shipmill.host import checkout
from shipmill.host.line_files import review_files
from shipmill.host.review_files import review_in
from shipmill.ops.line_edit import LineEdited, LineText
from shipmill.ops.rubric_edit import RubricEdit
from shipmill.policy.rubric import Glob

NAME = "review protect"
HELP = "append a Protected areas item, ``- `<glob>`: <why>``; refuses a glob already listed (spec 024)"


def run(argv: Sequence[str]) -> LineEdited:
    parser = arguments(NAME, f"{HELP[0].upper()}{HELP[1:]}.")
    parser.add_argument("glob", help="the path pattern, such as src/shipmill/ops/merge.py or skills/**")
    parser.add_argument("--why", required=True, help="why a change to it needs the maintainer, one line")
    parser.add_argument("--dir", help="edit DIR/REVIEW.md instead of the root's, a missing file made by the edit")
    args = parser.parse_args(argv)
    root = checkout.top(args.repo)
    edits = RubricEdit(NAME, review_files(root), review_in(root, args.dir))
    return edits.protect(Glob(args.glob), LineText(args.why))
