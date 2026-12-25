"""`shipmill script chains impact` (spec 086, S-171-21): the items of the chains that others wait on, most held
first. It writes nothing"""

import datetime as dt
from collections.abc import Sequence
from dataclasses import dataclass

from shipmill import ops
from shipmill.commands import arguments
from shipmill.commands._script_chains.options import add_starts, scope_of
from shipmill.domain.items.chain import ChainRow, ChainScope, held_rows
from shipmill.forge.chain_reads import GH, ChainGh, starts_of, walked

NAME = "script chains impact"
HELP = "the items others wait on, most held first"


@dataclass(frozen=True, slots=True)
class Impact(ops.Result):
    """The items one or more open issues wait on; `notes` say what GitHub refused to give"""

    rows: tuple[ChainRow, ...]
    notes: tuple[str, ...]


def read(scope: ChainScope, gh: ChainGh = GH, now: dt.datetime | None = None) -> Impact:
    """The held items of the scope's chains, their idle days counted to now"""
    found = walked(scope, starts_of(scope, gh), gh, now or dt.datetime.now(dt.UTC))
    return Impact(NAME, held_rows(found.rows), found.notes)


def run(argv: Sequence[str], gh: ChainGh = GH, now: dt.datetime | None = None) -> Impact:
    parser = arguments(NAME, f"Print {HELP}.", checkout=False)
    add_starts(parser)
    return read(scope_of(parser, parser.parse_args(argv)), gh, now)
