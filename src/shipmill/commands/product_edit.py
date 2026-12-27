"""`shipmill product edit` (spec 024): an item's new text"""

import functools
from collections.abc import Sequence

from shipmill.commands import arguments
from shipmill.host import checkout
from shipmill.host.line_files import direction_files
from shipmill.ops.direction_edit import DirectionEdit
from shipmill.ops.line_edit import LineEdited, LineText
from shipmill.policy.direction import ItemId

NAME = "product edit"
HELP = "rewrite one item's text; its id stays (spec 024)"


def run(argv: Sequence[str]) -> LineEdited:
    parser = arguments(NAME, f"{HELP[0].upper()}{HELP[1:]}.")
    parser.add_argument("id", help="the item's id, such as G-3")
    parser.add_argument("text", help="the item's new text, one line")
    args = parser.parse_args(argv)
    root = checkout.top(args.repo)
    edits = DirectionEdit(NAME, direction_files(root), functools.partial(checkout.product, root))
    return edits.edit(ItemId.parse(args.id), LineText(args.text))
