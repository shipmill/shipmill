"""`shipmill item done`: relay a person's done report on their item, said in a session (#3876)"""

import argparse
from collections.abc import Sequence

from shipmill import ops
from shipmill.commands.frame import At, Desk, desk, desk_relay, relay_arguments
from shipmill.forge.item_hub import ItemHub
from shipmill.forge.item_texts import TextHub
from shipmill.ops.item_done import Done, done
from shipmill.ops.relay import Relay

NAME = "item done"
HELP = "relay a person's done report on their handed-off item, so it reads VERIFY_DUE"


def run(argv: Sequence[str], at: At[ItemHub] = desk) -> ops.Effect[ops.Recorded]:
    about = (
        f"{HELP[0].upper()}{HELP[1:]}: the `done` pair its readers count from the App alone (D-62). A done "
        "report typed as a plain comment is read by no reader."
    )
    by = "who said it: an assignee of the item, the maintainer, or the App itself for steps merged PRs did"
    parser = relay_arguments(NAME, about, by=by)
    parser.add_argument("--note", help="a Note: line after the report, which no reader reads")

    def record(here: Desk[ItemHub], given: Relay, args: argparse.Namespace) -> ops.Effect[ops.Recorded]:
        return done(TextHub(here.writer), here.maintainers(), Done(relay=given, note=args.note))

    return desk_relay(parser, record, argv, at)
