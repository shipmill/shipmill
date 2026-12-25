"""`shipmill project focus`: put a project's head in focus"""

import argparse
import datetime as dt
from collections.abc import Callable, Sequence

from shipmill import ops
from shipmill.commands.frame import At, Desk, desk, desk_relay, relay_arguments
from shipmill.commands.state_intake import Asked
from shipmill.commands.state_intake import read as intake
from shipmill.forge.move_hub import MoveHub as Reads
from shipmill.ops.moves import MoveHub
from shipmill.ops.project_moves import Heads, ProjectMove, Verb, move
from shipmill.ops.relay import Relay

NAME = "project focus"
HELP = "put a project's head in focus"


type ReadHeads = Callable[[Desk[MoveHub], str], Heads]
"""The heads of a desk's repo, given the login shipmill writes as"""


def read(here: Desk[MoveHub], viewer: str) -> Heads:
    """The repo's heads and the product's slots, as `state intake --projects` reads them now"""
    asked = Asked(here.repo, bot_login=viewer, maintainers=here.maintainers(), projects=True)
    found = intake(asked, here.top, dt.datetime.now(dt.UTC), here.settings())
    return Heads({head.number: head for head in found.heads or ()}, found.projects)


def run(argv: Sequence[str], at: At[MoveHub] = desk, heads: ReadHeads = read) -> ops.Effect[ops.Recorded]:
    parser = relay_arguments(NAME, f"{HELP[0].upper()}{HELP[1:]}.")
    parser.add_argument("--note", help="a Note: line after the move, which no reader reads")

    def record(here: Desk[MoveHub], given: Relay, args: argparse.Namespace) -> ops.Effect[ops.Recorded]:
        said = ProjectMove(relay=given, verb=Verb.FOCUS, note=args.note)
        return move(here.hub, Reads(here.writer), here.maintainers(), said, lambda viewer: heads(here, viewer))

    return desk_relay(parser, record, argv, at)
