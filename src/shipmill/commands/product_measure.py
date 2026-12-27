"""`shipmill product measure` (spec 027): a goal's measure line"""

import functools
from collections.abc import Sequence

from shipmill.commands import arguments
from shipmill.host import checkout
from shipmill.host.line_files import direction_files
from shipmill.ops.direction_edit import DirectionEdit
from shipmill.ops.line_edit import LineEdited, LineText
from shipmill.policy.direction import ItemId, Measure

NAME = "product measure"
HELP = "write or replace a goal's measure line, or remove it with --clear (spec 027)"


def run(argv: Sequence[str]) -> LineEdited:
    parser = arguments(NAME, f"{HELP[0].upper()}{HELP[1:]}.")
    parser.add_argument("id", help="the goal's id, such as G-3")
    what = parser.add_mutually_exclusive_group(required=True)
    what.add_argument("measure", nargs="?", help='"<metric> <comparison> <target>", such as "human_touch <= 20%%"')
    what.add_argument("--clear", action="store_true", help="remove the goal's measure line")
    args = parser.parse_args(argv)
    root = checkout.top(args.repo)
    edits = DirectionEdit(NAME, direction_files(root), functools.partial(checkout.product, root))
    written = None if args.clear else Measure.parse(str(LineText(args.measure)))
    return edits.measure(ItemId.parse(args.id), written)
