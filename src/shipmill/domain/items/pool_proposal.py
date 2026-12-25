"""A pool review's proposal (spec 145): its kind, its items, what it was read from, and the id and
fingerprint a later run knows it by"""

import datetime as dt
import hashlib
import json
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from enum import StrEnum
from typing import Any, TypedDict

from shipmill.domain.errors import ShipmillError
from shipmill.domain.reference import ItemRef

_HEX = frozenset("0123456789abcdef")


def _is_digest(text: str) -> bool:
    return len(text) == 8 and set(text) <= _HEX


def is_proposal_id(text: str) -> bool:
    """Whether text is `P-` and eight lowercase hex digits"""
    return text.startswith("P-") and _is_digest(text[2:])


def refused(what: str, found: object) -> ShipmillError:
    return ShipmillError(f"the pool can't be read: {what}, got {json.dumps(found, default=str)[:200]}")


def ref_of(repo: str, number: int) -> ItemRef:
    """An open item of the pool: S-153-1, a `model.ItemRef` whose repository is lowercased as
    GitHub compares it, so the record, the proposal ids and the fingerprints, which hash its text,
    spell it as they always have (S-153-8)"""
    return ItemRef(repo.lower(), number)


@dataclass(frozen=True, slots=True)
class ProposalId:
    """`P-` and eight hex digits of the SHA-256 of a proposal's kind and sorted items"""

    value: str

    def __post_init__(self) -> None:
        if not is_proposal_id(self.value):
            raise ShipmillError(f"a proposal id is P- and eight lowercase hex digits; got {self.value!r}")

    def __str__(self) -> str:
        return self.value


@dataclass(frozen=True, slots=True)
class Fingerprint:
    """Eight hex digits of the SHA-256 of what a proposal's evidence was read from"""

    value: str

    def __post_init__(self) -> None:
        if not _is_digest(self.value):
            raise ShipmillError(f"a fingerprint is eight lowercase hex digits; got {self.value!r}")

    def __str__(self) -> str:
        return self.value


class ProposalKind(StrEnum):
    DUPLICATE = "duplicate"
    CLUSTER = "cluster"
    FOCUS = "focus"
    NO_GOAL = "no-goal"
    IDLE_GOAL = "idle-goal"
    HELD_STALE = "held-stale"  # spec 165: a self-found issue held and not updated for STALE_DAYS


# The order the record lists the kinds in, the most evidenced first: a cluster is a session's
# judgment with its case, a duplicate the command's count of shared phrases
KIND_RANK = {
    ProposalKind.CLUSTER: 0,
    ProposalKind.DUPLICATE: 1,
    ProposalKind.FOCUS: 2,
    ProposalKind.NO_GOAL: 3,
    ProposalKind.IDLE_GOAL: 4,
    ProposalKind.HELD_STALE: 5,
}
MAINTAINER_KINDS = frozenset(
    {ProposalKind.FOCUS, ProposalKind.NO_GOAL, ProposalKind.IDLE_GOAL}
)  # spec 108: the maintainer's moves


def digest(*parts: str) -> str:
    return hashlib.sha256("\n".join(parts).encode("utf-8")).hexdigest()[:8]


def proposal_id(kind: ProposalKind, items: Iterable[ItemRef]) -> ProposalId:
    """The same kind over the same items keeps its id from run to run"""
    return ProposalId("P-" + digest(kind.value, *sorted(str(r) for r in items)))


def fingerprint(*parts: str) -> Fingerprint:
    return Fingerprint(digest(*parts))


type Evidence = Mapping[str, Any]  # JSON: strings, numbers, lists and objects of them


class ProposalRow(TypedDict):
    """A proposal, as `proposals` lists it"""

    id: str
    kind: str
    items: list[str]
    evidence: Evidence
    fingerprint: str
    state: str


@dataclass(frozen=True, slots=True)
class Proposal:
    """One proposal: its id, kind, items (for a duplicate the one to close first, for a cluster
    its root first, for focus the head to focus first), evidence, fingerprint, and the score it
    ranks by within its kind (higher first)"""

    id: ProposalId
    kind: ProposalKind
    items: tuple[ItemRef, ...]
    evidence: Evidence
    fingerprint: Fingerprint
    score: float = 0.0

    def rank(self) -> tuple[int, float, str]:
        return (KIND_RANK[self.kind], -self.score, self.id.value)

    def record(self, home: str, state: str) -> ProposalRow:
        return {
            "id": self.id.value,
            "kind": self.kind.value,
            "items": [r.shown(home) for r in self.items],
            "evidence": dict(self.evidence),
            "fingerprint": self.fingerprint.value,
            "state": state,
        }


def ranked(proposals: Iterable[Proposal]) -> list[Proposal]:
    return sorted(proposals, key=Proposal.rank)


def stamp(at: dt.datetime) -> str:
    return at.astimezone(dt.UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
