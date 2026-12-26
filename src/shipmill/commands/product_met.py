"""`shipmill product met` (spec 106): the maintainer's record that a goal is met"""

import datetime as dt
import functools
from collections.abc import Sequence

from shipmill.commands import arguments
from shipmill.domain.items.goal import GoalEnd
from shipmill.host import checkout
from shipmill.host.line_files import direction_files
from shipmill.ops.direction_edit import DirectionEdit
from shipmill.ops.line_edit import LineEdited
from shipmill.policy.direction import ItemId, end_day

NAME = "product met"
HELP = "record a goal of kind goal as met: append `. Met: <date>` to its text (spec 106)"


def run(argv: Sequence[str], now: dt.datetime | None = None) -> LineEdited:
    parser = arguments(NAME, f"{HELP[0].upper()}{HELP[1:]}.")
    parser.add_argument("id", help="the goal's id, such as G-3")
    parser.add_argument("--on", metavar="YYYY-MM-DD", help="the date it was met (default: today in UTC)")
    args = parser.parse_args(argv)
    root = checkout.top(args.repo)
    edits = DirectionEdit(NAME, direction_files(root), functools.partial(checkout.product, root))
    on = (now or dt.datetime.now(dt.UTC)).date() if args.on is None else end_day(args.on)
    return edits.end(ItemId.parse(args.id), GoalEnd(on, None))
