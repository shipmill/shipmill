"""`shipmill script chains show` (specs 017, 041 and 086, S-171-21): the chain an issue belongs to, every item
it waits on and every item that waits on it, across repos, a row each. It writes nothing. `state watch` reads
its CHAIN rows from `read`"""

import datetime as dt
from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum

from shipmill import ops
from shipmill.commands import arguments
from shipmill.commands._script_chains.options import add_trust, reference
from shipmill.domain.items.chain import ChainRow, ChainScope, ChainState
from shipmill.forge.chain_reads import GH, ChainGh, walked

NAME = "script chains show"
HELP = "the chain an issue belongs to: what it waits on and what waits on it, across repos"


class Outcome(StrEnum):
    """Whether a row asks for something: a ready issue in a repo with no gate, or a cycle"""

    CLEAR = "clear"
    ACTION = "action"


@dataclass(frozen=True, slots=True)
class Chain(ops.Result):
    """The chain's items, the starts first; `notes` say what GitHub refused to give"""

    outcome: Outcome
    rows: tuple[ChainRow, ...]
    notes: tuple[str, ...]


def read(scope: ChainScope, gh: ChainGh = GH, now: dt.datetime | None = None) -> Chain:
    """The chain of the scope's starts, its idle days counted to now"""
    found = walked(scope, scope.starts, gh, now or dt.datetime.now(dt.UTC))
    acting = any(row.gate is not None or row.state is ChainState.CYCLE for row in found.rows)
    return Chain(NAME, Outcome.ACTION if acting else Outcome.CLEAR, found.rows, found.notes)


def run(argv: Sequence[str], gh: ChainGh = GH, now: dt.datetime | None = None) -> Chain:
    parser = arguments(NAME, f"Print {HELP}.", checkout=False)
    parser.add_argument("issues", nargs="+", type=reference, metavar="OWNER/REPO#N", help="an issue to start from")
    add_trust(parser)
    args = parser.parse_args(argv)
    starts = tuple(dict.fromkeys(args.issues))
    return read(ChainScope(starts, trusted_only=args.trusted_only, bot_login=args.bot_login), gh, now)
