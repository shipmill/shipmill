"""Spec 114: whose GitHub budget a gh call spends, and so which gates a pause on it holds. Lifted from
`forge.budget`, which imports both names back, since a host pause's journal line names a bucket too
(spec 115) and `domain` can't import `forge`"""

from dataclasses import dataclass

from shipmill.domain.errors import ShipmillError
from shipmill.domain.grammar import BUCKET


@dataclass(frozen=True, slots=True)
class Bucket:
    """S-114-1: `host`, or `app-<app id>-<owner>` with the owner in lower case"""

    name: str

    def __post_init__(self) -> None:
        if not BUCKET.fullmatch(self.name):
            raise ShipmillError(f"a GitHub budget's bucket is host or app-<app id>-<owner>, got {self.name!r}")

    def __str__(self) -> str:
        return self.name

    @property
    def owner(self) -> str | None:
        """The owner, in lower case, an App's bucket is on; None for the host's"""
        return None if self.name == "host" else self.name.split("-", 2)[2]

    @classmethod
    def app(cls, app_id: int, owner: str) -> Bucket:
        return cls(f"app-{app_id}-{owner.lower()}")

    @classmethod
    def of_gate(cls, app_id: int | None, repo: str) -> Bucket:
        """A gate's bucket: its App's on its repo's owner, else the host's login"""
        return HOST if app_id is None else cls.app(app_id, repo.partition("/")[0])


HOST = Bucket("host")
