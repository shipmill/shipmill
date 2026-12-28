"""What `shipmill gh` and every write read of a checkout's [agents] (spec 037)"""

from __future__ import annotations

from dataclasses import dataclass

from shipmill.policy.agents import Author, MergeMethod, WriteAs, trailer_setting
from shipmill.policy.refused_key import RefusedKey
from shipmill.policy.settings import agents_alone


@dataclass(frozen=True, slots=True)
class GhIdentity:
    """[agents] app_id, identity, author (spec 051) and merge (spec 072), whether the config file exists,
    which a refusal names, and the keys of [agents] that were read past"""

    config: bool  # .github/shipmill.toml exists
    app_id: int | None = None
    identity: WriteAs = WriteAs.APP
    author: Author | None = None
    merge: MergeMethod | None = None  # None: no key, which reads as squash
    refused: tuple[RefusedKey, ...] = ()

    @classmethod
    def of(cls, text: str | None, where: str) -> GhIdentity:
        """text None is no config file; without [agents] each is its default"""
        if text is None:
            return cls(config=False)
        agents, refused = agents_alone(text, where)
        if agents is None:
            return cls(config=True)
        return cls(True, agents.app_id, agents.identity, agents.author, agents.merge, refused)

    @property
    def trailer(self) -> str | None:
        """The setting that names a merge's deciders in Co-authored-by; None: no trailer"""
        return trailer_setting(self.author, None)

    @property
    def merge_method(self) -> MergeMethod:
        """The method a pull request lands with: [agents] merge, squash without the key (D-96)"""
        return self.merge or MergeMethod.SQUASH
