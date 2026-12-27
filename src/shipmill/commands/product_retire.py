"""`shipmill product retire` (spec 024): an item taken out of the direction"""

import functools
from collections.abc import Sequence

from shipmill.commands import arguments
from shipmill.host import checkout
from shipmill.host.line_files import direction_files
from shipmill.ops.direction_edit import DirectionEdit
from shipmill.ops.line_edit import LineEdited
from shipmill.policy.direction import ItemId

NAME = "product retire"
HELP = "remove one item; its id is never handed out again (spec 024)"


def run(argv: Sequence[str]) -> LineEdited:
    parser = arguments(NAME, f"{HELP[0].upper()}{HELP[1:]}.")
    parser.add_argument("id", help="the item's id, such as G-3")
    args = parser.parse_args(argv)
    root = checkout.top(args.repo)
    edits = DirectionEdit(NAME, direction_files(root), functools.partial(checkout.product, root))
    return edits.retire(ItemId.parse(args.id))
