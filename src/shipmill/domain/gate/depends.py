"""What the open pull requests a change check read depend on (specs 092, 137 and 141), from that read and the
one read of the items it named"""

import datetime as dt
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass

from shipmill.domain.gate.gate_records import WaitedItem
from shipmill.domain.grammar import WAITED_NAME
from shipmill.domain.items.item_text import HUMAN_LABEL, MAINTAINER, ROLE_PREFIX
from shipmill.domain.items.label import Labels
from shipmill.domain.reference import ItemRef

MAINTAINER_LABELS = frozenset({HUMAN_LABEL, f"{ROLE_PREFIX}{MAINTAINER}"})  # D-153: human counts as it


@dataclass(frozen=True, slots=True)
class ListedPull:
    """An open pull request as the change check listed it. depends: none for a draft or a fork's, whose body is
    an outsider's text (D-16)"""

    number: int
    depends: tuple[ItemRef, ...]
    labels: Labels
    assignees: tuple[str, ...]

    def merger(self, maintainers: Collection[str]) -> str | None:
        """D-153: the maintainer it is assigned to when it is labelled role:maintainer or human, whose merge
        alone lands it; maintainers in lower case"""
        if not any(name in self.labels for name in MAINTAINER_LABELS):
            return None
        return next((login for login in self.assignees if login.lower() in maintainers), None)


def readable(ref: ItemRef) -> bool:
    """Whether GitHub can have a repo of this name"""
    return WAITED_NAME.fullmatch(ref.repo) is not None


def by_number(ref: ItemRef) -> tuple[str, int]:
    return ref.repo, ref.number


def held_items(pulls: Sequence[ListedPull], listed: Collection[int], repo: str) -> list[ItemRef]:
    """S-092-17: each item to read, once. A pull request of the repo in listed, the change check's
    open ones, is left out, since its signature carries that state"""
    found = {
        ref
        for pull in pulls
        for ref in pull.depends
        if readable(ref) and not (ref.repo.lower() == repo.lower() and ref.number in listed)
    }
    return sorted(found, key=by_number)


def pull_waits(pulls: Sequence[ListedPull], read: Mapping[ItemRef, WaitedItem]) -> dict[int, tuple[ItemRef, ...]]:
    """S-141-1, S-094-3: each pull request's dependencies that weren't read closed"""

    def closed(ref: ItemRef) -> bool:
        seen = read.get(ref) if readable(ref) else None
        return seen is not None and seen.closed

    waits = {p.number: [r for r in p.depends if not closed(r)] for p in pulls}
    return {number: tuple(dict.fromkeys(refs)) for number, refs in waits.items() if refs}


def cleared_pulls(pulls: Sequence[ListedPull], read: Mapping[ItemRef, WaitedItem]) -> dict[int, dt.datetime]:
    """S-137-7, S-137-8: the latest close of each pull request's dependencies, once every one closed"""

    def close(ref: ItemRef) -> dt.datetime | None:
        seen = read.get(ref) if readable(ref) else None
        return seen.closed_at if seen is not None and seen.closed else None

    found: dict[int, dt.datetime] = {}
    for pull in pulls:
        closes = [close(ref) for ref in pull.depends]
        dates = [at for at in closes if at is not None]
        if dates and len(dates) == len(closes):
            found[pull.number] = max(dates)
    return found
