"""The production record of an area (spec 083): the failed release that raised it, and the clean
releases that touched it since. An area is the parent directory of a path, `.` for a file at the root"""

from collections.abc import Iterable
from dataclasses import dataclass
from enum import StrEnum
from pathlib import PurePosixPath

from shipmill.domain.release.version import Version


class AreaState(StrEnum):
    RAISED = "raised"  # fewer than clean_releases clean releases have touched it since
    CLEARED = "cleared"  # it reads like an area with no record


@dataclass(frozen=True, slots=True)
class Area:
    """An area's newest failed release and the clean releases that touched it since, the first
    `needed` ([decisions] clean_releases) of them"""

    area: str
    incident: int
    env: str
    tag: Version
    clean: tuple[Version, ...]
    needed: int

    @property
    def state(self) -> AreaState:
        return AreaState.RAISED if len(self.clean) < self.needed else AreaState.CLEARED


@dataclass(frozen=True, slots=True)
class Record:
    """Each area a failed release touched, the raised first, then by area"""

    clean_releases: int
    areas: tuple[Area, ...]

    def raised(self) -> tuple[Area, ...]:
        return tuple(a for a in self.areas if a.state is AreaState.RAISED)


def area_of(path: str) -> str:
    return str(PurePosixPath(path).parent)


def areas_of(paths: Iterable[str]) -> frozenset[str]:
    return frozenset(area_of(p) for p in paths)
