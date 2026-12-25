"""`shipmill pool propose cluster`: record a root-cause cluster a session judged, with its case"""

import datetime as dt
from collections.abc import Sequence

from shipmill import ops
from shipmill.commands.frame import At, desk
from shipmill.commands.pool_review import PoolDesk
from shipmill.forge.item_hub import ItemHub
from shipmill.ops.pool_propose_cluster import NAME, Cluster, ClusterProposed, propose_cluster

HELP = "record a root-cause cluster a session judged, with its case (spec 145)"


def run(argv: Sequence[str], at: At[ItemHub] = desk, now: dt.datetime | None = None) -> ops.Effect[ClusterProposed]:
    parser = PoolDesk.arguments(NAME, HELP)
    parser.add_argument("--root", required=True, metavar="N", help="the issue whose work removes the cause")
    parser.add_argument("--member", required=True, action="append", metavar="N", help="a symptom issue (repeatable)")
    parser.add_argument("--case", required=True, help="why they share the cause, on one line")
    args = parser.parse_args(argv)
    given = Cluster(root=args.root, members=tuple(args.member), case=args.case, dry_run=args.dry_run)
    pool = PoolDesk.at(at, args.repo, NAME, now, dry_run=given.dry_run)
    return pool.here.carry(lambda: propose_cluster(pool.reads, pool.hub, pool.terms, given))
