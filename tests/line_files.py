"""docs/product.md and the REVIEW.md files of a test's checkout, read as `product check --local` and
`review check` read them"""

from pathlib import Path

from shipmill.commands import review_check
from shipmill.host import checkout
from shipmill.host.git import Git
from shipmill.host.ref_tree import GitRef, RefTree
from shipmill.policy import direction
from shipmill.policy.direction import Direction, DirectionReading, Problem


def reading(root: Path, ref: str | None = None) -> DirectionReading:
    text = checkout.working_tree(root) if ref is None else RefTree(Git(root), GitRef.resolve(root, ref)).text
    return direction.read_own(text, lambda: checkout.product(root), ref)


def check(root: Path, ref: str | None = None) -> tuple[Problem, ...]:
    """Each rule the checkout's own direction breaks, in the working tree or at ref"""
    return reading(root, ref).problems


def read(root: Path) -> Direction:
    """The checkout's own direction, which is well formed"""
    found = reading(root)
    assert found.direction is not None, found.problems
    return found.direction


def review_problems(root: Path) -> list[str]:
    return list(review_check.read(root).problems)
