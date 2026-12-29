"""What `shipmill gh` and every write read of a checkout's [agents] (spec 037)"""

from __future__ import annotations

from dataclasses import dataclass

from shipmill.policy.agents import Author, MergeMethod, WriteAs, trailer_setting
from shipmill.policy.refused_key import KeyCode, RefusedKey
from shipmill.policy.settings import agents_alone
from shipmill.policy.table import CONFIG_PATH, Invalid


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
    def unknown(self) -> tuple[RefusedKey, ...]:
        """The keys of [agents] no release of shipmill knew"""
        return tuple(key for key in self.refused if key.code is KeyCode.UNKNOWN)

    def refuse_unknown(self) -> None:
        """No write goes out past a key no release knew: a mistyped `identity = "none"` would write as the App
        where the owner said no (D-234, D-247). A key shipmill removed stops none"""
        if self.unknown:
            named = ", ".join(f"{key.table} {key.key}" for key in self.unknown)
            raise Invalid(
                f"{named}: no key shipmill reads, so whom a write goes out as can't be told",
                f"correct the name or delete it in {CONFIG_PATH}",
            )

    @property
    def trailer(self) -> str | None:
        """The setting that names a merge's deciders in Co-authored-by; None: no trailer"""
        return trailer_setting(self.author, None)

    @property
    def merge_method(self) -> MergeMethod:
        """The method a pull request lands with: [agents] merge, squash without the key (D-96)"""
        return self.merge or MergeMethod.SQUASH
