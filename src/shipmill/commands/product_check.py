"""`shipmill product check` (specs 024, 034, 071): every rule the checkout's direction breaks, and in a
component each product goal a serves line names that the product's home doesn't list"""

import datetime as dt
import functools
import os
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from shipmill import ops
from shipmill.commands import arguments
from shipmill.forge.product_home import HomeReach, inherited
from shipmill.host import checkout
from shipmill.host.git import Git
from shipmill.host.ref_tree import GitRef, RefTree
from shipmill.policy import direction
from shipmill.policy.direction import DIRECTION, Direction, DirectionReading, Problem
from shipmill.store.token_files import TokenFiles

NAME = "product check"
HELP = f"exit 1 naming the file, line, and rule {DIRECTION} breaks (spec 024)"


@dataclass(frozen=True, slots=True)
class ProductCheck(ops.Result):
    """Whether the direction, file, is well formed, at the ref asked, null for the working tree; the number
    of its items, null when it isn't; and each rule it breaks, `<file>:<line>: <rule>`"""

    well_formed: bool
    file: str
    ref: str | None
    items: int | None
    problems: tuple[str, ...]


def unlisted(reading: DirectionReading, home: str, product: Direction) -> tuple[Problem, ...]:
    """S-071-3: each id a serves line names that is no goal of the product's home direction"""
    goals = {item.id for item in product.goals}
    return tuple(
        Problem(
            served.path,
            served.line,
            f"{goal} is not a goal of the product's direction, {home}:{DIRECTION} on its default branch; "
            f"name a goal its Goals list, or remove {goal}",
        )
        for served in reading.served
        for goal in served.serves.goals
        if goal not in goals
    )


def check(root: Path, ref: str | None, local: bool, reach: HomeReach, now: dt.datetime) -> ProductCheck:
    """The direction of the working tree, or as committed at ref. The product's home is read only for a
    direction with a serves line that breaks no rule of its own, and never with local (S-071-4)"""
    text = checkout.working_tree(root) if ref is None else RefTree(Git(root), GitRef.resolve(root, ref)).text
    settings = functools.cache(lambda: checkout.settings(root))
    if not local:
        settings()  # a config that can't be read stops a check that would go by it
    reading = direction.read_own(text, lambda: None if (found := settings()) is None else found.product, ref)
    problems = reading.problems
    if not problems and reading.served and not local:
        product = inherited(root, settings(), reach, now)
        problems = () if product is None else unlisted(reading, *product)
    items = None if problems or reading.direction is None else len(reading.direction.all_items())
    return ProductCheck(NAME, not problems, str(DIRECTION), ref, items, tuple(str(problem) for problem in problems))


def run(argv: Sequence[str], reach: HomeReach | None = None, now: dt.datetime | None = None) -> ProductCheck:
    parser = arguments(NAME, f"Check the product's direction: {HELP}.")
    parser.add_argument(
        "--ref",
        help=f"read {DIRECTION} and its moved sections' files as committed at this git ref, not the working tree "
        "(spec 034); exit 2 when git can't resolve it",
    )
    parser.add_argument(
        "--local", action="store_true", help="read only this checkout's direction, not its product's home (spec 071)"
    )
    args = parser.parse_args(argv)
    at = reach or HomeReach.of_host(os.environ, Path.home(), TokenFiles())
    return check(checkout.top(args.repo), args.ref, args.local, at, now or dt.datetime.now(dt.UTC))
