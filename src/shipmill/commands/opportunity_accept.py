"""`shipmill opportunity accept`: accept an opportunity in the maintainer's name"""

import argparse
from collections.abc import Sequence

from shipmill import ops
from shipmill.commands.frame import At, Desk, desk, desk_relay, relay_arguments
from shipmill.forge.move_hub import MoveHub as Reads
from shipmill.ops.moves import MoveHub
from shipmill.ops.opportunity_moves import Accept, accept
from shipmill.ops.relay import Relay
from shipmill.policy.agents import ProductConfig
from shipmill.policy.direction import GoalForm, MeasureForm, Section
from shipmill.store.checkout import newest_direction

NAME = "opportunity accept"
HELP = "accept an opportunity, name the goal it serves and label it planned"


def goals_of(here: Desk[MoveHub]) -> frozenset[str]:
    """The goals an accept may name: each goal neither met nor dropped, and each standing measure"""

    def product() -> ProductConfig | None:
        found = here.settings()
        return None if found is None else found.product

    items = newest_direction(here.top, product).items(Section.GOALS)
    return frozenset(
        str(item.id)
        for item in items
        if isinstance(item.form, MeasureForm) or (isinstance(item.form, GoalForm) and item.form.end is None)
    )


def run(argv: Sequence[str], at: At[MoveHub] = desk) -> ops.Effect[ops.Recorded]:
    parser = relay_arguments(NAME, f"{HELP[0].upper()}{HELP[1:]}.")
    parser.add_argument("goal", metavar="G-n|new", help="the open goal or measure it serves, or `new` for a new goal")
    parser.add_argument("--note", help="a Note: line after the answer, which no reader reads")

    def record(here: Desk[MoveHub], given: Relay, args: argparse.Namespace) -> ops.Effect[ops.Recorded]:
        said = Accept(relay=given, goal=args.goal, note=args.note)
        return accept(here.hub, Reads(here.writer), here.maintainers(), said, lambda: goals_of(here))

    return desk_relay(parser, record, argv, at)
