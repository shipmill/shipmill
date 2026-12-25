"""`shipmill pool review`: read the open pool and propose its moves. `PoolDesk` is what the three pool
commands share"""

import datetime as dt
import hashlib
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from shipmill import ops
from shipmill.commands import Arguments, arguments
from shipmill.commands.frame import At, Desk, desk
from shipmill.domain.errors import ShipmillError
from shipmill.domain.items.pool_findings import PoolDirection
from shipmill.domain.items.pool_hub import PoolHub, PoolReads
from shipmill.domain.items.pull_plan import plan_serves
from shipmill.forge.item_hub import ItemHub
from shipmill.forge.pool_hub import PoolReader, PoolWriter
from shipmill.ops.pool_record import Terms
from shipmill.ops.pool_review import NAME, PoolReviewed, review
from shipmill.policy.agents import ProductConfig
from shipmill.policy.autonomy import Autonomy
from shipmill.policy.direction import DIRECTION, GoalForm, MeasureForm
from shipmill.policy.table import CONFIG_PATH
from shipmill.store.checkout import own_direction
from shipmill.store.origin_head import origin_head

HELP = "read the open pool, propose its moves, and print the open proposals with their seeds (spec 145)"


@dataclass(frozen=True, slots=True)
class PoolDesk:
    """What a pool command runs with"""

    here: Desk[ItemHub]
    reads: PoolReads
    hub: PoolHub
    terms: Terms

    @staticmethod
    def arguments(command: str, about: str) -> Arguments:
        """The parser of a pool command, whose help is `about`"""
        parser = arguments(command, f"{about[0].upper()}{about[1:]}.")
        parser.add_argument("--dry-run", action="store_true", help="print what it would write; write nothing")
        return parser

    @classmethod
    def at(
        cls,
        at: At[ItemHub],
        root: Path,
        command: str,
        now: dt.datetime | None,
        *,
        dry_run: bool,
        product: bool = False,
    ) -> PoolDesk:
        """The desk with its settings read: refused before any read of GitHub without a config, for
        `--product` outside a product's home, and where the command would write and no identity allows it.
        Under `[autonomy] triage = "observe"` it writes nothing (S-145-15), so it needs none"""
        here = at(root, command, write=False)
        settings = here.settings()
        if settings is None:
            raise ShipmillError(f"{command} goes by [autonomy], and {here.top} has no {CONFIG_PATH} on origin/HEAD")
        if product and (settings.product is None or not settings.product.repos):
            said = f"{command} --product runs in a product's home, whose {CONFIG_PATH} sets [product] repos"
            raise ShipmillError(said)
        if not dry_run and settings.autonomy.triage is not Autonomy.OBSERVE:
            here.writer.ready()
        agents = settings.agents
        terms = Terms(
            autonomy=settings.autonomy,
            decisions=settings.decisions,
            now=now or dt.datetime.now(dt.UTC),
            slots=None if agents is None else agents.projects,
            self_found_since=None if agents is None else agents.self_found_held_since,
            maintainers=tuple(sorted(here.maintainers())),
            direction=direction_of(here.top, settings.product),
        )
        reads = PoolReader.of(here.writer, settings.product if product else None, sys.stderr.write)
        return cls(here, reads, PoolWriter(here.writer), terms)


def direction_of(top: Path, product: ProductConfig | None) -> PoolDirection | None:
    """The goals docs/product.md lists on the default branch, None without the file"""
    path = DIRECTION.as_posix()
    head = origin_head(top, (path, DIRECTION.with_suffix("").as_posix()))
    text = head.text(path)
    if text is None:
        return None
    goals = own_direction(top, lambda: product, head).goals
    return PoolDirection(
        frozenset(str(g.id) for g in goals if isinstance(g.form, GoalForm) and g.form.end is None),
        frozenset(str(g.id) for g in goals if isinstance(g.form, MeasureForm)),
        hashlib.sha256(text.encode("utf-8")).hexdigest()[:8],
    )


def run(argv: Sequence[str], at: At[ItemHub] = desk, now: dt.datetime | None = None) -> ops.Effect[PoolReviewed]:
    parser = PoolDesk.arguments(NAME, HELP)
    listed = "in a product's home, read each [product] repos repo too"
    parser.add_argument("--product", action="store_true", help=listed)
    args = parser.parse_args(argv)
    pool = PoolDesk.at(at, args.repo, NAME, now, dry_run=args.dry_run, product=args.product)
    return pool.here.carry(lambda: review(pool.reads, pool.hub, pool.terms, plan_serves, args.dry_run))
