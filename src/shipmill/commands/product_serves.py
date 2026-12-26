"""`shipmill product serves` (spec 071): the product goals a component's goal serves"""

import functools
from collections.abc import Sequence

from shipmill.commands import arguments
from shipmill.host import checkout
from shipmill.host.line_files import direction_files
from shipmill.ops.direction_edit import DirectionEdit
from shipmill.ops.line_edit import LineEdited
from shipmill.policy.direction import ItemId, Serves

NAME = "product serves"
HELP = "in a component, write or replace a goal's serves line, or remove it with --clear (spec 071)"


def run(argv: Sequence[str]) -> LineEdited:
    parser = arguments(NAME, f"{HELP[0].upper()}{HELP[1:]}.")
    parser.add_argument("id", help="the component goal's id, such as G-3")
    what = parser.add_mutually_exclusive_group(required=True)
    what.add_argument("goals", nargs="*", default=[], help="the ids of the product home's goals it serves, such as G-2")
    what.add_argument("--clear", action="store_true", help="remove the goal's serves line")
    args = parser.parse_args(argv)
    root = checkout.top(args.repo)
    edits = DirectionEdit(NAME, direction_files(root), functools.partial(checkout.product, root))
    return edits.serves(ItemId.parse(args.id), None if args.clear else Serves.of(args.goals))
