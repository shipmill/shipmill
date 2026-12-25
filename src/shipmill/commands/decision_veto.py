"""`shipmill decision veto`: relay the maintainer's veto of a decision taken at `notify`"""

import argparse
from collections.abc import Sequence

from shipmill import ops
from shipmill.commands.frame import At, desk, relay, relay_arguments
from shipmill.ops.decision_veto import Veto, veto
from shipmill.ops.relay import Relay, RelayHub

NAME = "decision veto"
HELP = "relay the maintainer's veto of a decision taken at notify"
OWN_TEXT = True


def run(argv: Sequence[str], at: At[RelayHub] = desk) -> ops.Effect[ops.Recorded]:
    parser = relay_arguments(NAME, f"{HELP[0].upper()}{HELP[1:]}.", own_text=True)
    parser.add_argument("--text", help="what the maintainer wants instead, on one line")
    parser.add_argument("--note", help="a Note: line after the veto, which no reader reads")

    def record(
        hub: RelayHub, maintainers: frozenset[str], given: Relay, args: argparse.Namespace
    ) -> ops.Effect[ops.Recorded]:
        return veto(hub, maintainers, Veto(relay=given, text=args.text, note=args.note))

    return relay(parser, record, argv, at)
