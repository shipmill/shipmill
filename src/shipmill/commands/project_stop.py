"""`shipmill project stop`: stop a project, with its reason"""

import argparse
from collections.abc import Sequence

from shipmill import ops
from shipmill.commands.frame import At, Desk, desk, desk_relay, relay_arguments
from shipmill.commands.project_focus import ReadHeads
from shipmill.commands.project_focus import read as heads_of
from shipmill.forge.move_hub import MoveHub as Reads
from shipmill.ops.moves import MoveHub
from shipmill.ops.project_moves import ProjectMove, Verb, move
from shipmill.ops.relay import Relay

NAME = "project stop"
HELP = "stop a project, with its reason"


def run(argv: Sequence[str], at: At[MoveHub] = desk, heads: ReadHeads = heads_of) -> ops.Effect[ops.Recorded]:
    parser = relay_arguments(NAME, f"{HELP[0].upper()}{HELP[1:]}.")
    parser.add_argument("--reason", help="why it stops, which its stop record gives")
    parser.add_argument("--note", help="a Note: line after the move, which no reader reads")

    def record(here: Desk[MoveHub], given: Relay, args: argparse.Namespace) -> ops.Effect[ops.Recorded]:
        said = ProjectMove(relay=given, verb=Verb.STOP, reason=args.reason, note=args.note)
        return move(here.hub, Reads(here.writer), here.maintainers(), said, lambda viewer: heads(here, viewer))

    return desk_relay(parser, record, argv, at)
