"""#4035 (D-96): a pull request stacked on another open one. Its base branch is the head branch of another open
pull request of the same repo, so merging it lands it in that pull request's branch, not in the default branch:
it waits on that pull request until the pull request merges and it is retargeted. One rule, asked by the watch's
placing of the open pull requests (`watch_landing.placed`) and a pull request's waiting row over its facts
(`item_rules.pull_row`), so the watch, `status` and `items show` agree. It reads branch names alone, GitHub's
native fields (D-198): a pull request's `baseRefName`, and each open one's `headRefName` and `isCrossRepository`.
"""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from types import MappingProxyType

from shipmill.domain.items.kind import Kind
from shipmill.domain.items.listing import Listing


@dataclass(frozen=True, slots=True)
class OpenHeads:
    """One repo's open pull requests by their head branch, each branch with the numbers whose head it is,
    ascending; a fork's head is another repo's branch and is never one of them. default is the repo's default
    branch, None where the reader doesn't know it: a pull request based on it merges where it should, whatever
    pull request has it as its head"""

    default: str | None = None
    branches: Mapping[str, tuple[int, ...]] = field(default_factory=lambda: MappingProxyType({}))


NO_HEADS = OpenHeads()


def heads_of(pulls: Iterable[tuple[int, str | None, bool]], default: str | None = None) -> OpenHeads:
    """The OpenHeads of a repo's open pull requests, each given as its number, its head branch (None where the read
    gave none) and whether its head is in a fork"""
    found: dict[str, list[int]] = {}
    for number, branch, fork in pulls:
        if branch and not fork:
            found.setdefault(branch, []).append(number)
    return OpenHeads(default, MappingProxyType({b: tuple(sorted(ns)) for b, ns in found.items()}))


def listing_heads(listing: Listing) -> OpenHeads:
    """The OpenHeads of a kept listing's open pull requests, with the default branch its query read"""
    pulls = ((n, item.branch, item.fork) for n, item in listing.items.items() if item.kind is Kind.PULL)
    return heads_of(pulls, None if listing.default is None else listing.default.branch)


def stacked_on(number: int, base: str | None, heads: OpenHeads) -> int | None:
    """The open pull request pull request number is stacked on: the lowest other one of the same repo whose head
    branch is its base. None when its base is the default branch, no open pull request's head, or unread, which
    reads as the default branch"""
    if not base or base == heads.default:
        return None
    return next((n for n in heads.branches.get(base, ()) if n != number), None)
