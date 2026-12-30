"""`shipmill decision note`: record the maintainer's choice on an item with no open question"""

import argparse
from collections.abc import Sequence

from shipmill import ops
from shipmill.commands.frame import At, Desk, desk, desk_relay, relay_arguments
from shipmill.ops.decision_note import ACCEPTED, Choice, note
from shipmill.ops.relay import Relay, RelayHub

NAME = "decision note"
HELP = "record a maintainer's choice on an item with no open question"
OWN_TEXT = True


def run(argv: Sequence[str], at: At[RelayHub] = desk) -> ops.Effect[ops.Recorded]:
    parser = relay_arguments(NAME, f"{HELP[0].upper()}{HELP[1:]}.", own_text=True)
    parser.add_argument("--text", help=f"the choice, on one line; needed without --accept (with it: {ACCEPTED!r})")
    parser.add_argument("--until", help="the condition under which it may be looked at again, on one line")
    parser.add_argument(
        "--accept",
        action="store_true",
        help="accept a self-found issue, so the gate may work on it (spec 165); refused in a session the gate started",
    )

    def record(here: Desk[RelayHub], given: Relay, args: argparse.Namespace) -> ops.Effect[ops.Recorded]:
        text = ACCEPTED if args.text is None and args.accept else args.text
        if text is None:
            parser.error("the following arguments are required: --text (or --accept)")
        choice = Choice(relay=given, text=text, until=args.until, accept=args.accept)
        return note(here.hub, here.maintainers(), choice, here.writer.environ)

    return desk_relay(parser, record, argv, at)
