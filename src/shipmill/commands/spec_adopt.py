"""`shipmill spec adopt`: name the feature issue in the body of an older spec pull request"""

from collections.abc import Sequence

from shipmill import ops
from shipmill.commands import arguments
from shipmill.commands.frame import At, desk, item_number
from shipmill.forge.spec_hub import SpecHub
from shipmill.ops.spec_adopt import NAME, SpecAdopted, spec_adopt
from shipmill.store.spec_tree import SpecTree

HELP = "name the feature issue in the body of a spec pull request the App opened before spec open did"


def run(argv: Sequence[str], at: At[object] = desk) -> ops.Effect[SpecAdopted]:
    parser = arguments(NAME, f"{HELP[0].upper()}{HELP[1:]}.")
    parser.add_argument("number", type=item_number, help="the open pull request, whose `Spec for #N` line names it")
    parser.add_argument("--dry-run", action="store_true", help="make every check and print the body; write nothing")
    args = parser.parse_args(argv)
    here = at(args.repo, NAME, write=not args.dry_run)
    tree = SpecTree(here.top)
    return here.carry(lambda: spec_adopt(SpecHub(here.writer), tree, args.number, dry_run=args.dry_run))
