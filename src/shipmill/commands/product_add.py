"""`shipmill product add` (spec 024): a new item of a section of the direction"""

import functools
from collections.abc import Sequence

from shipmill.commands import arguments
from shipmill.commands.frame import At, desk
from shipmill.forge.id_refs import IdRefs
from shipmill.host import checkout
from shipmill.host.line_files import direction_files
from shipmill.ops.direction_edit import DirectionEdit
from shipmill.ops.ids import UNRESERVED, UNRESERVED_HELP, Counted, InUse, Reserving
from shipmill.ops.line_edit import LineAdded, LineText
from shipmill.policy.direction import Section

NAME = "product add"
HELP = "append an item with the next id, above any the direction's history held, reserved on GitHub (specs 024, 177)"


def run(argv: Sequence[str], at: At[object] = desk) -> LineAdded:
    parser = arguments(NAME, f"{HELP[0].upper()}{HELP[1:]}.")
    parser.add_argument("section", choices=[s.option for s in Section if s.prefix is not None])
    parser.add_argument("text", help="the item's text, one line")
    parser.add_argument(UNRESERVED, action="store_true", help=UNRESERVED_HELP)
    args = parser.parse_args(argv)

    def connect() -> InUse:
        here = at(args.repo, NAME, write=True)
        return InUse(IdRefs(here.top, here.writer, work=True))

    root = checkout.top(args.repo)
    edits = DirectionEdit(NAME, direction_files(root), functools.partial(checkout.product, root))
    return edits.add(
        Section.named(args.section), LineText(args.text), Counted() if args.unreserved else Reserving(connect)
    )
