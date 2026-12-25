"""`shipmill goal-plan answer`: relay the maintainer's answer to a goal's plan"""

import argparse
from collections.abc import Sequence

from shipmill import ops
from shipmill.commands.frame import At, Desk, desk, desk_relay, relay_arguments
from shipmill.forge.move_hub import MoveHub as Reads
from shipmill.ops.goal_plan_answer import PlanAnswer, Verb, answer
from shipmill.ops.moves import MoveHub
from shipmill.ops.relay import Relay

NAME = "goal-plan answer"
HELP = (
    "answer a goal's plan in the maintainer's name: accept, decline, hold or send back; not a release's plan (`plan`)"
    " nor the plan rows (`product plans`)"
)


def run(argv: Sequence[str], at: At[MoveHub] = desk) -> ops.Effect[ops.Recorded]:
    parser = relay_arguments(NAME, f"{HELP[0].upper()}{HELP[1:]}.")
    parser.add_argument("verb", type=Verb, choices=tuple(Verb), help="the answer")
    parser.add_argument("--only", metavar="W-1,W-3", help="accept: keep only these items")
    parser.add_argument("--except", dest="excepted", metavar="W-2", help="accept: drop these items")
    parser.add_argument("--until", help="hold: the wake condition, YYYY-MM-DD, #N, owner/repo#N, or release")
    parser.add_argument("--reason", help="decline: why; send-back: the change to make")
    parser.add_argument("--note", help="a Note: line after the answer, which no reader reads")

    def record(here: Desk[MoveHub], given: Relay, args: argparse.Namespace) -> ops.Effect[ops.Recorded]:
        said = PlanAnswer(
            relay=given,
            verb=args.verb,
            only=args.only,
            excepted=args.excepted,
            until=args.until,
            reason=args.reason,
            note=args.note,
        )
        return answer(here.hub, Reads(here.writer), here.maintainers(), said)

    return desk_relay(parser, record, argv, at)
