"""`shipmill script ids reserve` (spec 177): reserve numbers already written, such as a fork's or one taken
offline"""

from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum

from shipmill import ops
from shipmill.commands import arguments
from shipmill.commands.frame import At, desk
from shipmill.domain.gate.reserved import ReservedId
from shipmill.forge.id_refs import IdRefs
from shipmill.ops import ids
from shipmill.ops.ids import InUse

NAME = "script ids reserve"
HELP = "reserve ids already written, such as D-250; exits 1 when one is taken (spec 177)"


class Outcome(StrEnum):
    """Whether every id given is reserved now"""

    RESERVED = "reserved"
    TAKEN = "taken"


@dataclass(frozen=True, slots=True)
class IdsReserved(ops.Result):
    """The ids this run reserved, and those that were taken: their ref was there, or the default branch
    uses the number"""

    outcome: Outcome
    reserved: tuple[str, ...]
    taken: tuple[str, ...]


def run(argv: Sequence[str], at: At[object] = desk) -> IdsReserved:
    parser = arguments(NAME, f"{HELP[0].upper()}{HELP[1:]}.")
    parser.add_argument("ids", nargs="+", metavar="ID", help="an id, <prefix>-<n>, such as D-250 or S-178")
    args = parser.parse_args(argv)
    asked = [ReservedId.parse(text) for text in args.ids]
    here = at(args.repo, NAME, write=True)
    ours, taken = ids.reserve(InUse(IdRefs(here.top, here.writer, work=False)), asked)
    outcome = Outcome.TAKEN if taken else Outcome.RESERVED
    return IdsReserved(NAME, outcome, tuple(map(str, ours)), tuple(map(str, taken)))
