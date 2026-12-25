"""What the base of a change holds (spec 030): the settings, every REVIEW.md's Protected areas, the
decisions log and the workflows, all read at the base and never from the change, so a pull request that
edits [decisions] is judged by the levels it would replace"""

import fnmatch
from collections.abc import Mapping
from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import PurePosixPath

from shipmill.domain.errors import ShipmillError
from shipmill.domain.release.area_record import Area
from shipmill.policy.decide import EARNED_KEY, Level, Part, Zone
from shipmill.policy.settings import Settings
from shipmill.review import REVIEW, Protected
from shipmill.workflows import WORKFLOWS_DIR


class PathSource(StrEnum):
    """Where a changed path's level in its zone comes from (spec 057)"""

    DEFAULT = "default"
    CONFIG = "config"
    PART = "part"


@dataclass(frozen=True, slots=True)
class PathLevel:
    """A changed path that put its zone in, at its level: the strictest part of the zone whose
    glob matches it, else the zone's level (spec 057)"""

    path: str
    level: Level
    source: PathSource
    part: Part | None = None

    def __post_init__(self) -> None:
        if (self.part is None) != (self.source is not PathSource.PART):
            raise ShipmillError("a path's level comes from a part exactly when its source is part")

    def note(self) -> str:
        """What a reason ends with when a part set the level; empty otherwise"""
        if self.part is None:
            return ""
        return f' ({self.level.value} by [decisions.paths.{self.part.zone.value}] "{self.part.glob}")'


@dataclass(frozen=True, slots=True)
class ChangeBase:
    """The base's settings, Protected areas by the REVIEW.md listing them, decisions log (None without
    one) and workflow texts by path (spec 063); and the areas the production record raises, by area
    (spec 083; none until the record is read)"""

    settings: Settings
    protected: Mapping[str, tuple[Protected, ...]]
    log: str | None
    workflows: Mapping[str, str] = field(default_factory=dict)
    raised: Mapping[str, Area] = field(default_factory=dict)

    def record_reason(self) -> str | None:
        """Why the production record is read (spec 083): the base sets area-record above act, or has
        [decisions.earned]; None when it sets neither, so a classification makes no new read"""
        decisions = self.settings.decisions
        level = decisions.level(Zone.AREA_RECORD)
        if level is not Level.ACT:
            return f"the base sets [decisions] {Zone.AREA_RECORD.value} = {level.value!r}"
        if decisions.earned is not None:
            return f"the base has [decisions.{EARNED_KEY}]"
        return None

    def level(self, zone: Zone) -> Level:
        return self.settings.decisions.level(zone)

    def environment_workflow(self, path: str) -> bool:
        """Whether an [environments.<name>] workflow names the path"""
        return any(f"{WORKFLOWS_DIR}/{env.workflow}" == path for env in self.settings.environments.values())

    def path_level(self, zone: Zone, path: str) -> PathLevel:
        """The path's level in the zone: the strictest of the zone's parts whose glob matches it,
        the first such part in the config's order on a tie; else the zone's level"""
        decisions = self.settings.decisions
        matching = [part for part in decisions.parts_of(zone) if matches(part.glob, path)]
        if matching:
            part = max(matching, key=lambda p: p.level.rank)
            return PathLevel(path, part.level, PathSource.PART, part)
        source = PathSource.CONFIG if decisions.is_configured(zone) else PathSource.DEFAULT
        return PathLevel(path, self.level(zone), source)

    def covering(self, path: str) -> list[Protected]:
        """The Protected areas of the root's REVIEW.md and its folders' on the way to path that
        cover it, as the merge gate reads them"""
        wanted = {(folder / REVIEW).as_posix() for folder in PurePosixPath(path).parents}
        return [
            area
            for name in sorted((n for n in self.protected if n in wanted), key=lambda n: (n.count("/"), n))
            for area in self.protected[name]
            if covers(area, path)
        ]


def matches(glob: str, path: str) -> bool:
    """The merge gate's rule: fnmatch, where `*` also matches `/`, or the path sits under the glob's
    directory"""
    stem = glob.rstrip("*").rstrip("/")
    return path == glob or fnmatch.fnmatchcase(path, glob) or (bool(stem) and path.startswith(stem + "/"))


def covers(area: Protected, path: str) -> bool:
    """The glob from the repo's root, or, in a subdirectory's REVIEW.md, from its folder too"""
    folder = area.file.parent.as_posix()
    inner = path[len(folder) + 1 :] if folder != "." and path.startswith(folder + "/") else None
    return matches(str(area.glob), path) or (inner is not None and matches(str(area.glob), inner))
