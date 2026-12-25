"""`shipmill script chains stalled` (spec 086, S-171-21): the heads of the chains, the open issues others wait on
that wait on no item themselves, with no event for days. It writes nothing"""

import argparse
import datetime as dt
from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum

from shipmill import ops
from shipmill.commands import arguments
from shipmill.commands._script_chains.options import add_starts, scope_of
from shipmill.domain.items.chain import STALL_DAYS, ChainRow, ChainScope, stalled_rows
from shipmill.forge.chain_reads import GH, ChainGh, starts_of, walked

NAME = "script chains stalled"
HELP = "the heads of chains idle for days, most held first"


class Outcome(StrEnum):
    """Whether a chain is stalled"""

    CLEAR = "clear"
    ACTION = "action"


@dataclass(frozen=True, slots=True)
class Stalled(ops.Result):
    """The heads idle for `days` or more; `notes` say what GitHub refused to give"""

    outcome: Outcome
    days: int
    rows: tuple[ChainRow, ...]
    notes: tuple[str, ...]


def read(scope: ChainScope, days: int = STALL_DAYS, gh: ChainGh = GH, now: dt.datetime | None = None) -> Stalled:
    """The heads of the scope's chains idle for days or more, counted to now"""
    found = walked(scope, starts_of(scope, gh), gh, now or dt.datetime.now(dt.UTC))
    rows = stalled_rows(found.rows, days)
    return Stalled(NAME, Outcome.ACTION if rows else Outcome.CLEAR, days, rows, found.notes)


def whole_days(text: str) -> int:
    if not text.isdecimal() or int(text) < 1:
        raise argparse.ArgumentTypeError(f"must be 1 or more, not {text}")
    return int(text)


def run(argv: Sequence[str], gh: ChainGh = GH, now: dt.datetime | None = None) -> Stalled:
    parser = arguments(NAME, f"Print {HELP}.", checkout=False)
    add_starts(parser)
    parser.add_argument(
        "--days", type=whole_days, default=STALL_DAYS, metavar="N", help=f"idle for at least N days ({STALL_DAYS})"
    )
    args = parser.parse_args(argv)
    return read(scope_of(parser, args), args.days, gh, now)
