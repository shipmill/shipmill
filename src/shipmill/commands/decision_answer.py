"""`shipmill decision answer`: relay the maintainer's answer to an item's open question"""

import argparse
from collections.abc import Sequence

from shipmill import ops
from shipmill.commands.frame import At, desk, relay, relay_arguments
from shipmill.ops.decision_answer import Answer, Basis, answer
from shipmill.ops.relay import Relay, RelayHub

NAME = "decision answer"
HELP = "answer the item's open question with an option or the maintainer's own words"


def run(argv: Sequence[str], at: At[RelayHub] = desk) -> ops.Effect[ops.Recorded]:
    parser = relay_arguments(NAME, f"{HELP[0].upper()}{HELP[1:]}, and take needs-decision off.")
    parser.add_argument("option", nargs="?", help="the option's number, as the question lists it")
    parser.add_argument("--own", help="the maintainer's own words, in place of an option")
    parser.add_argument(
        "--basis",
        choices=tuple(Basis),
        help="how it was answered: this item, a round of several, or a standing approval",
    )
    parser.add_argument("--note", help="a Note: line after the answer, which no reader reads")

    def record(
        hub: RelayHub, maintainers: frozenset[str], given: Relay, args: argparse.Namespace
    ) -> ops.Effect[ops.Recorded]:
        basis = None if args.basis is None else Basis(args.basis)
        taken = Answer(relay=given, option=args.option, own=args.own, basis=basis, note=args.note)
        return answer(hub, maintainers, taken)

    return relay(parser, record, argv, at)
