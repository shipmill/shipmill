"""`shipmill unlink`: take off a link that `shipmill link` wrote, and every record of it"""

from collections.abc import Sequence

from shipmill import ops
from shipmill.commands.frame import At, desk
from shipmill.commands.link import Hub, LinkCommand
from shipmill.forge.item_hub import ItemHub
from shipmill.forge.relation import Relations
from shipmill.ops.link import Linking, unlink

NAME = "unlink"
HELP = "take off a link between two items, and every record of it"


def run(argv: Sequence[str], at: At[ItemHub] = desk, hub: Hub = Relations) -> ops.Effect[Linking]:
    return LinkCommand(name=NAME, about=HELP, operate=unlink, takes_off=True).run(argv, at, hub)
