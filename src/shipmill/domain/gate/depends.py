"""What the open pull requests a change check read depend on (specs 092, 137 and 141), from that read and the
one read of the items it named. A fork's pull request names nothing: its body is an outsider's text (D-16)"""

import datetime as dt
from collections.abc import Mapping
from typing import Any

from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.change_check import Changes
from shipmill.domain.gate.gate_records import WaitedItem
from shipmill.domain.grammar import WAITED_NAME
from shipmill.domain.reference import ItemRef


def pulls_known(changes: Changes) -> list[Mapping[str, Any]]:
    """The open pull requests as the change check listed them; none from a source that reads none"""
    prs = changes.known.get("prs", [])
    if not isinstance(prs, list):
        raise ShipmillError(f"the change check's pull requests are {str(prs)[:200]}, not a list")
    return prs


def own_pulls(changes: Changes) -> list[Mapping[str, Any]]:
    """The open non-draft pull requests, none from a fork"""
    return [p for p in pulls_known(changes) if not p["isDraft"] and not p["isCrossRepository"]]


def pull_depends(pull: Mapping[str, Any]) -> tuple[ItemRef, ...]:
    """What a pull request depends on, as its reading and its waits-on pairs name it (S-160-23)"""
    found = pull["depends"]
    if not isinstance(found, list) or not all(isinstance(r, str) for r in found):
        raise ShipmillError(f"the change check's #{pull['number']} depends on {str(found)[:200]}, not a list of items")
    return tuple(ItemRef.parse(r) for r in found)


def readable(ref: ItemRef) -> bool:
    """Whether GitHub can have a repo of this name"""
    return WAITED_NAME.fullmatch(ref.repo) is not None


def by_number(ref: ItemRef) -> tuple[str, int]:
    return ref.repo, ref.number


def held_items(changes: Changes, repo: str) -> list[ItemRef]:
    """S-092-17: each item to read, once. An open pull request the change check lists is left out, since
    its signature carries that state"""
    found = {
        ref
        for pull in own_pulls(changes)
        for ref in pull_depends(pull)
        if readable(ref) and not (ref.repo.lower() == repo.lower() and ref.number in changes.pulls)
    }
    return sorted(found, key=by_number)


def pull_waits(changes: Changes, read: Mapping[ItemRef, WaitedItem]) -> dict[int, tuple[ItemRef, ...]]:
    """S-141-1, S-094-3: each pull request's dependencies that weren't read closed"""

    def closed(ref: ItemRef) -> bool:
        seen = read.get(ref) if readable(ref) else None
        return seen is not None and seen.closed

    waits = {int(p["number"]): [r for r in pull_depends(p) if not closed(r)] for p in own_pulls(changes)}
    return {number: tuple(dict.fromkeys(refs)) for number, refs in waits.items() if refs}


def cleared_pulls(changes: Changes, read: Mapping[ItemRef, WaitedItem]) -> dict[int, dt.datetime]:
    """S-137-7, S-137-8: the latest close of each pull request's dependencies, once every one closed"""

    def close(ref: ItemRef) -> dt.datetime | None:
        seen = read.get(ref) if readable(ref) else None
        return seen.closed_at if seen is not None and seen.closed else None

    found: dict[int, dt.datetime] = {}
    for pull in own_pulls(changes):
        closes = [close(ref) for ref in pull_depends(pull)]
        dates = [at for at in closes if at is not None]
        if dates and len(dates) == len(closes):
            found[int(pull["number"])] = max(dates)
    return found
