"""`shipmill decide record` (spec 083): the production record of each area a failed release touched, by the
working tree's [operate] incident_label and [decisions] clean_releases. Nothing is printed until every
read is done, so a read that fails prints no area (S-083-6)"""

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path

from shipmill import ops
from shipmill.commands import arguments
from shipmill.domain.release.area_record import Area, AreaState
from shipmill.forge.record_gh import RecordGh
from shipmill.forge.repo_gh import RepoGh
from shipmill.host import checkout
from shipmill.host.git import Git
from shipmill.host.release_tree import ReleaseTree
from shipmill.ops import area_record
from shipmill.ops.area_record import RecordReads

NAME = "decide record"
HELP = "each area a failed release touched, raised or cleared, with the clean releases since (spec 083)"


@dataclass(frozen=True, slots=True)
class AreaRow:
    """An area, whether it is raised, and the incident, environment and tag that raised it, with the tags of
    the clean releases since"""

    area: str
    state: AreaState
    incident: int
    env: str
    tag: str
    clean: tuple[str, ...]

    @classmethod
    def of(cls, area: Area) -> AreaRow:
        clean = tuple(version.tag for version in area.clean)
        return cls(area.area, area.state, area.incident, area.env, area.tag.tag, clean)


@dataclass(frozen=True, slots=True)
class DecideRecord(ops.Result):
    """How many clean releases clear an area, and each area, the raised first"""

    clean_releases: int
    areas: tuple[AreaRow, ...]


def record_reads(root: Path) -> RecordReads:
    return RecordGh(RepoGh(root).read)


def read(root: Path, reads: RecordReads) -> DecideRecord:
    settings = checkout.required(root)
    tree, label = ReleaseTree(Git(root)), settings.operate.incident_label
    found = area_record.read(tree, reads, label, settings.decisions.clean_releases)
    return DecideRecord(NAME, found.clean_releases, tuple(AreaRow.of(area) for area in found.areas))


def run(argv: Sequence[str], reads: Callable[[Path], RecordReads] = record_reads) -> DecideRecord:
    root = checkout.top(arguments(NAME, f"Print {HELP}.").parse_args(argv).repo)
    return read(root, reads(root))
