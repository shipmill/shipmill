"""`shipmill revert open`: back out the merges that turned the default branch red (spec 079)"""

from collections.abc import Sequence

from shipmill import ops
from shipmill.commands import arguments
from shipmill.commands.frame import At, desk, item_number
from shipmill.forge.revert_hub import RevertHub
from shipmill.forge.writer import owners_choice
from shipmill.ops.revert_open import NAME, RevertOpen, RevertOpened, revert_open
from shipmill.policy.agents import WriteAs
from shipmill.policy.autonomy import Autonomy
from shipmill.store.revert_tree import RevertTree

HELP = "push the reverts of the merges that turned the default branch red, and open their pull request"


def run(argv: Sequence[str], at: At[object] = desk) -> ops.Effect[RevertOpened]:
    parser = arguments(NAME, f"{HELP[0].upper()}{HELP[1:]}; reopen the issues those merges closed.")
    add = parser.add_argument
    add("pulls", metavar="PR", type=item_number, nargs="+", help="a merged pull request's number to revert")
    add("--run", required=True, help="the URL of the failed run on the default branch's head it repairs")
    add(
        "--session",
        metavar="UUID|none",
        help="outside a gate session, the pull request's origin (spec 119): your Claude Code session's id writes "
        "Shipmill-Origin: steered, none writes hand; required there, refused in a gate session",
    )
    args = parser.parse_args(argv)
    given = RevertOpen(pulls=tuple(args.pulls), run=args.run, session=args.session)
    here = at(args.repo, NAME, write=False)

    def level() -> Autonomy:
        found = here.settings()
        if found is not None and found.agents is not None and found.agents.identity is WriteAs.NONE:
            raise owners_choice(here.repo)
        return Autonomy.OBSERVE if found is None else found.autonomy.revert

    tree = RevertTree(here.top, f"shipmill {NAME}")
    return here.carry(lambda: revert_open(RevertHub(here.writer), tree, level, given, here.writer.environ))
