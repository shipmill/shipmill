"""`shipmill product goal` (spec 105): a goal written in the goal form"""

import functools
from collections.abc import Sequence

from shipmill.commands import arguments
from shipmill.host import checkout
from shipmill.host.line_files import direction_files
from shipmill.ops.direction_edit import DirectionEdit
from shipmill.ops.line_edit import LineEdited, LineText
from shipmill.policy.direction import Horizon, ItemId

NAME = "product goal"
HELP = "rewrite a goal as `<outcome>. Check: <check>. By: <horizon>`, keeping its outcome (spec 105)"


def run(argv: Sequence[str]) -> LineEdited:
    parser = arguments(NAME, f"{HELP[0].upper()}{HELP[1:]}.")
    parser.add_argument("id", help="the goal's id, such as G-3")
    parser.add_argument("--check", required=True, help="what shows the goal is met, one line")
    parser.add_argument("--by", required=True, help="the horizon: a date, YYYY-MM-DD, or a release, X.Y.Z")
    args = parser.parse_args(argv)
    root = checkout.top(args.repo)
    edits = DirectionEdit(NAME, direction_files(root), functools.partial(checkout.product, root))
    horizon = Horizon.parse(str(LineText(args.by)))
    return edits.goal(ItemId.parse(args.id), LineText(args.check), horizon)
