"""An upgrade applied to a checkout, nothing committed (specs 014, 175): a config upgrade's edit with the
files it owns, or `workflows-major`'s edit of the workflow files"""

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from shipmill.domain.errors import ShipmillError
from shipmill.domain.release.land_job import LOCAL_LAND, calls_local_land
from shipmill.domain.release.workflow_pin import raised
from shipmill.policy import requires
from shipmill.policy.table import CONFIG_PATH
from shipmill.policy.upgrade import Upgrade
from shipmill.policy.upgrade_edit import Edited, edit
from shipmill.policy.workflows_major import WORKFLOWS_MAJOR, WorkflowsMajor


class Tree(Protocol):
    """The checkout's files an upgrade edits, each by its path from the top, in bytes: a config keeps its
    own line ends"""

    def read(self, path: Path) -> bytes | None: ...

    def write(self, path: Path, data: bytes) -> None: ...


@dataclass(frozen=True, slots=True)
class Applied:
    upgrade: Upgrade
    edited: Edited
    created: tuple[Path, ...]
    kept: tuple[Path, ...]  # owned files that already existed, left as they were


def apply(tree: Tree, upgrade: Upgrade, check: Callable[[str], object] = str) -> Applied:
    """The config edited and the files the upgrade owns created; one that is there already is kept.
    check is given the edited text before anything is written"""
    data = tree.read(CONFIG_PATH)
    if data is None:
        raise ShipmillError(f"no {CONFIG_PATH} in this checkout")
    edited = edit(data.decode("utf-8"), str(CONFIG_PATH), upgrade)
    check(edited.text)
    created: list[Path] = []
    kept: list[Path] = []
    for owned in upgrade.files:
        if tree.read(owned.path) is not None:
            kept.append(owned.path)
            continue
        tree.write(owned.path, owned.render(edited.before).encode("utf-8"))
        created.append(owned.path)
    tree.write(CONFIG_PATH, edited.text.encode("utf-8"))
    return Applied(upgrade, edited, tuple(created), tuple(kept))


def raise_workflows(
    tree: Tree, found: WorkflowsMajor | None, workflows: Mapping[str, str], local_land: Callable[[], str]
) -> tuple[Path, ...]:
    """The files `workflows-major` wrote: each workflow with a pin below the running major version, and
    the local copy of the land job where a workflow calls it, as local_land gives it, written from
    the running shipmill's own `land.yml` (spec 121). It leaves the config as it is"""
    if found is None or not found.pending:
        low = "" if found is None else f" below v{found.major}"
        raise ShipmillError(
            f"upgrade {WORKFLOWS_MAJOR} doesn't apply: no workflow pins a major version of shipmill's{low}"
            f" that shipmill {requires.running()} is above"
        )
    wrote = {Path(path): raised(workflows[path], found.major) for path in found.paths}
    if any(calls_local_land(text) for text in workflows.values()):
        wrote[LOCAL_LAND] = local_land()
    for path, text in wrote.items():
        tree.write(path, text.encode("utf-8"))
    return tuple(wrote)
