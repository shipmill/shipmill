"""`shipmill opportunity decline`: decline an opportunity in the maintainer's name"""

import argparse
import datetime as dt
from collections.abc import Sequence

from shipmill import ops
from shipmill.commands.frame import At, Desk, desk, desk_relay, relay_arguments
from shipmill.forge.move_hub import MoveHub as Reads
from shipmill.ops.moves import MoveHub
from shipmill.ops.opportunity_moves import Decline, decline
from shipmill.ops.relay import Relay

NAME = "opportunity decline"
HELP = "decline an opportunity with its reason, and close it"


def run(argv: Sequence[str], at: At[MoveHub] = desk, now: dt.datetime | None = None) -> ops.Effect[ops.Recorded]:
    parser = relay_arguments(NAME, f"{HELP[0].upper()}{HELP[1:]}.")
    parser.add_argument("--reason", required=True, help="why it is declined, which intake keeps")
    parser.add_argument("--note", help="a Note: line after the reason, which no reader reads")

    def record(here: Desk[MoveHub], given: Relay, args: argparse.Namespace) -> ops.Effect[ops.Recorded]:
        said = Decline(relay=given, reason=args.reason, note=args.note)
        return decline(here.hub, Reads(here.writer), here.maintainers(), said, now or dt.datetime.now(dt.UTC))

    return desk_relay(parser, record, argv, at)
