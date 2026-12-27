"""`shipmill product held` (spec 105): a goal written as a standing measure"""

import functools
from collections.abc import Sequence

from shipmill.commands import arguments
from shipmill.host import checkout
from shipmill.host.line_files import direction_files
from shipmill.ops.direction_edit import DirectionEdit
from shipmill.ops.line_edit import LineEdited, LineText
from shipmill.policy.direction import ItemId

NAME = "product held"
HELP = "rewrite a goal as `Held: <statement>. Threshold: <threshold>. Source: <source>` (spec 105)"


def run(argv: Sequence[str]) -> LineEdited:
    parser = arguments(NAME, f"{HELP[0].upper()}{HELP[1:]}.")
    parser.add_argument("id", help="the goal's id, such as G-3")
    parser.add_argument("--threshold", required=True, help="the level it is held at, one line")
    parser.add_argument("--source", required=True, help="where its value is read, one line")
    args = parser.parse_args(argv)
    root = checkout.top(args.repo)
    edits = DirectionEdit(NAME, direction_files(root), functools.partial(checkout.product, root))
    return edits.held(ItemId.parse(args.id), LineText(args.threshold), LineText(args.source))
