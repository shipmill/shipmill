"""`shipmill pool take`: take an open proposal the App may take"""

import datetime as dt
from collections.abc import Sequence

from shipmill import ops
from shipmill.commands.frame import At, desk
from shipmill.commands.pool_review import PoolDesk
from shipmill.forge.item_hub import ItemHub
from shipmill.ops.pool_take import NAME, PoolTaken, take

HELP = "take an open proposal the App may take: a cluster's links, or an issue's close (spec 145)"


def run(argv: Sequence[str], at: At[ItemHub] = desk, now: dt.datetime | None = None) -> ops.Effect[PoolTaken]:
    parser = PoolDesk.arguments(NAME, HELP)
    parser.add_argument("id", metavar="P-id", help="the proposal's id, as the record lists it")
    args = parser.parse_args(argv)
    pool = PoolDesk.at(at, args.repo, NAME, now, dry_run=args.dry_run)
    return pool.here.carry(lambda: take(pool.reads, pool.hub, pool.terms, args.id, args.dry_run))
