"""`shipmill product drop` (spec 106): the maintainer's record that a goal is dropped"""

import datetime as dt
import functools
from collections.abc import Sequence

from shipmill.commands import arguments
from shipmill.domain.items.goal import GoalEnd
from shipmill.host import checkout
from shipmill.host.line_files import direction_files
from shipmill.ops.direction_edit import DirectionEdit
from shipmill.ops.line_edit import LineEdited, LineText
from shipmill.policy.direction import ItemId

NAME = "product drop"
HELP = "record a goal of kind goal as dropped: append `. Dropped: <today>: <reason>` to its text (spec 106)"


def run(argv: Sequence[str], now: dt.datetime | None = None) -> LineEdited:
    parser = arguments(NAME, f"{HELP[0].upper()}{HELP[1:]}.")
    parser.add_argument("id", help="the goal's id, such as G-3")
    parser.add_argument("--reason", required=True, help="why it was dropped, one line")
    args = parser.parse_args(argv)
    root = checkout.top(args.repo)
    edits = DirectionEdit(NAME, direction_files(root), functools.partial(checkout.product, root))
    today = (now or dt.datetime.now(dt.UTC)).date()
    return edits.end(ItemId.parse(args.id), GoalEnd(today, str(LineText(args.reason))))
