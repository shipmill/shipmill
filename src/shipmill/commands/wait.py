"""`shipmill wait`: put an item on hold until another closes"""

from collections.abc import Sequence

from shipmill import ops
from shipmill.commands import arguments
from shipmill.commands.frame import At, desk, item_number
from shipmill.commands.link import Hub
from shipmill.forge.item_hub import ItemHub
from shipmill.forge.relation import Reach, Relations
from shipmill.ops.wait import NAME, Wait, Waited, wait

HELP = "record that an issue or pull request waits on another item: the link, then the hold"


def run(argv: Sequence[str], at: At[ItemHub] = desk, hub: Hub = Relations) -> ops.Effect[Waited]:
    parser = arguments(NAME, f"{HELP[0].upper()}{HELP[1:]}.")
    parser.add_argument("number", type=item_number, help="the issue or pull request that waits")
    parser.add_argument("--on", required=True, metavar="OWNER/REPO#M", help="the item it waits on")
    parser.add_argument("--why", help="what it waits for, one line (needed without --turn)")
    parser.add_argument(
        "--turn", action="store_true", help="a pull request waiting its turn behind #M in the merge order: no link"
    )
    parser.add_argument("-R", dest="item_repo", metavar="OWNER/NAME", help="the item's repo (default: the checkout's)")
    parser.add_argument("--dry-run", action="store_true", help="print the link and the comment; write nothing")
    args = parser.parse_args(argv)
    here = at(args.repo, NAME, write=not args.dry_run, repo=args.item_repo)
    found = here.settings()
    home = None if found is None or found.product is None else found.product.home
    given = Wait(number=args.number, on=args.on, why=args.why, turn=args.turn, dry_run=args.dry_run)
    relations = hub(Reach(here.writer), None)
    return here.carry(lambda: wait(relations, given, home))
