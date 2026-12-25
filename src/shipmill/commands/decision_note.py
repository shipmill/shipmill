"""`shipmill decision note`: record the maintainer's choice on an item with no open question"""

import argparse
from collections.abc import Sequence

from shipmill import ops
from shipmill.commands.frame import At, desk, relay, relay_arguments
from shipmill.ops.decision_note import Choice, note
from shipmill.ops.relay import Relay, RelayHub

NAME = "decision note"
HELP = "record a maintainer's choice on an item with no open question"
OWN_TEXT = True


def run(argv: Sequence[str], at: At[RelayHub] = desk) -> ops.Effect[ops.Recorded]:
    parser = relay_arguments(NAME, f"{HELP[0].upper()}{HELP[1:]}.", own_text=True)
    parser.add_argument("--text", required=True, help="the choice, on one line")
    parser.add_argument("--until", help="the condition under which it may be looked at again, on one line")

    def record(
        hub: RelayHub, maintainers: frozenset[str], given: Relay, args: argparse.Namespace
    ) -> ops.Effect[ops.Recorded]:
        return note(hub, maintainers, Choice(relay=given, text=args.text, until=args.until))

    return relay(parser, record, argv, at)
