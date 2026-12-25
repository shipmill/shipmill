"""GitHub's claim refs in memory, for the tests of a gate's tick (spec 102)"""

import hashlib
from collections.abc import Sequence
from dataclasses import dataclass, field

from shipmill.domain.gate.claim import Claim
from shipmill.domain.gate.claim_hub import ClaimsHub, RefNotMoved, RefTip
from shipmill.ops.claim import read_claims, swap


def take(hub: ClaimsHub, claim: Claim) -> None:
    """The claim put on its number, over the one that stands there"""
    stands = next((read for read in read_claims(hub) if read.number == claim.number), None)
    assert swap(hub, stands, claim) is not None


@dataclass
class Commit:
    message: str
    parents: tuple[str, ...]


@dataclass
class FakeHub:
    """GitHub's git refs and commits in memory. race, when set, is a commit another writer moves
    the ref to just before this writer's updateRefs, which GitHub then refuses"""

    refs: dict[str, str] = field(default_factory=dict)
    commits: dict[str, Commit] = field(default_factory=dict)
    calls: list[str] = field(default_factory=list)
    race: str | None = None
    delete_refused: frozenset[str] = frozenset()  # S-102-18: refs whose delete GitHub refuses, whatever their tip

    def create_commit(self, message: str, parents: Sequence[str]) -> str:
        self.calls.append("commit")
        sha = hashlib.sha1(f"{message}{parents}{len(self.commits)}".encode()).hexdigest()
        self.commits[sha] = Commit(message, tuple(parents))
        return sha

    def create_ref(self, ref: str, sha: str) -> bool:
        self.calls.append("create")
        if ref in self.refs:
            return False
        self.refs[ref] = sha
        return True

    def update_ref(self, ref: str, before: str, after: str) -> None:
        self.calls.append("update")
        if self.race is not None:
            self.refs[ref] = self.race
        if self.refs.get(ref) != before:
            raise RefNotMoved(f"updateRefs moving {ref} from {before} to {after} failed: Something went wrong")
        self.refs[ref] = after

    def ref_tip(self, ref: str) -> str | None:
        self.calls.append("read-back")
        return self.refs.get(ref)

    def matching_refs(self, prefix: str) -> list[RefTip]:
        self.calls.append("matching-refs")
        return [RefTip(ref, sha) for ref, sha in self.refs.items() if ref.startswith(prefix)]

    def commit_messages(self, shas: Sequence[str]) -> dict[str, str]:
        self.calls.append("messages")
        return {sha: self.commits[sha].message for sha in shas}

    def delete_refs(self, tips: Sequence[RefTip]) -> None:
        """S-102-18: updateRefs deleting each ref at its tip, all or none: refused when any tip moved"""
        self.calls.append("delete")
        if any(t.ref in self.delete_refused or self.refs.get(t.ref) != t.sha for t in tips):
            raise RefNotMoved(f"updateRefs deleting {', '.join(t.ref for t in tips)} failed: Something went wrong")
        for t in tips:
            del self.refs[t.ref]
