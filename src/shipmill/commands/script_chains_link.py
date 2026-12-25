"""`shipmill script chains link`: `shipmill link` for a skill's script, which names both items whole"""

from collections.abc import Sequence

from shipmill import ops
from shipmill.commands._script_chains.options import login_name, reference
from shipmill.commands.frame import At, desk
from shipmill.commands.link import Hub, LinkCommand
from shipmill.forge.item_hub import ItemHub
from shipmill.forge.relation import Relations
from shipmill.ops.link import Linking, link

NAME = "script chains link"
HELP = "write a link between two items, recording the wait where the forge refuses the relation"


def run(argv: Sequence[str], at: At[ItemHub] = desk, hub: Hub = Relations) -> ops.Effect[Linking]:
    command = LinkCommand(name=NAME, about=HELP, operate=link, whole=reference, login=login_name)
    return command.run(argv, at, hub)
