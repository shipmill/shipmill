"""What the permission notice (spec 060) reads of the App's installation: its repos, and the issues it filed"""

from dataclasses import dataclass

from shipmill.domain.marks import config_marks


@dataclass(frozen=True, slots=True)
class PermissionItem:
    """An issue of the installation by the App labelled shipmill-permission: the permission its
    pair asks for, None for an unread one with no pair (spec 160 D3)"""

    repo: str
    number: int
    mark: config_marks.PermissionMark | None
    open: bool

    def asks(self, permission: config_marks.PermissionMark) -> bool:
        """Whether its pair asks for the permission"""
        return self.mark == permission

    @property
    def name(self) -> str:
        return f"{self.repo}#{self.number}"


@dataclass(frozen=True, slots=True)
class InstalledRepo:
    """A repo of the installation, as owner/name, and whether it is archived: read-only, so no
    gate of it can file the item (S-060-13)"""

    name: str
    archived: bool
