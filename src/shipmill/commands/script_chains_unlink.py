"""`shipmill script chains unlink`: `shipmill unlink` for a skill's script, which names both items whole"""

from collections.abc import Sequence

from shipmill import ops
from shipmill.commands._script_chains.options import login_name, reference
from shipmill.commands.frame import At, desk
from shipmill.commands.link import Hub, LinkCommand
from shipmill.forge.item_hub import ItemHub
from shipmill.forge.relation import Relations
from shipmill.ops.link import Linking, unlink

NAME = "script chains unlink"
HELP = "take off a link between two items, and every record of it"


def run(argv: Sequence[str], at: At[ItemHub] = desk, hub: Hub = Relations) -> ops.Effect[Linking]:
    command = LinkCommand(name=NAME, about=HELP, operate=unlink, takes_off=True, whole=reference, login=login_name)
    return command.run(argv, at, hub)
