"""`shipmill product add` (spec 024): a new item of a section of the direction"""

import functools
from collections.abc import Sequence

from shipmill.commands import arguments
from shipmill.host import checkout
from shipmill.host.line_files import direction_files
from shipmill.ops.direction_edit import DirectionEdit
from shipmill.ops.line_edit import LineEdited, LineText
from shipmill.policy.direction import Section

NAME = "product add"
HELP = "append an item with the next id, one above any the direction's history held (spec 024)"


def run(argv: Sequence[str]) -> LineEdited:
    parser = arguments(NAME, f"{HELP[0].upper()}{HELP[1:]}.")
    parser.add_argument("section", choices=[s.option for s in Section if s.prefix is not None])
    parser.add_argument("text", help="the item's text, one line")
    args = parser.parse_args(argv)
    root = checkout.top(args.repo)
    edits = DirectionEdit(NAME, direction_files(root), functools.partial(checkout.product, root))
    return edits.add(Section.named(args.section), LineText(args.text))
