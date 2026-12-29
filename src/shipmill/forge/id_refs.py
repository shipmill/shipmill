"""The refs that reserve numbers on GitHub, `refs/shipmill/ids/<prefix>-<n>` (spec 177): listed by git, which
needs no token beyond the checkout's, and created through the writer. GitHub creates a ref of one name once.
Nothing moves or deletes one"""

import json
from collections.abc import Iterable
from pathlib import Path

from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.reserved import ReservedId, Series
from shipmill.domain.items.hub import Unsettled
from shipmill.forge.writer import Writer
from shipmill.host import line_files
from shipmill.host.git import REMOTE, Git
from shipmill.host.line_files import CommitTree, WorkTree

EXISTS = "Reference already exists"
"""GitHub's words for the 422 of a ref that is there; it refuses other creates with a 422 too"""


def listed(git: Git, series: Iterable[Series]) -> frozenset[ReservedId]:
    """The numbers of the series that are reserved on origin"""
    lines = git.read("ls-remote", REMOTE, *(f"{one.refs}*" for one in series)).splitlines()
    found = (ReservedId.of_ref(line.partition("\t")[2].strip()) for line in lines)
    return frozenset(id for id in found if id is not None)


class IdRefs:
    """The refs of the writer's repo, whose checkout is at top. Its default branch is fetched, whose commit
    a new ref points at. With work, the working tree's ids and its branch's history count beside that branch's"""

    def __init__(self, top: Path, writer: Writer, *, work: bool) -> None:
        self._git = Git(top)
        self._writer = writer
        branch = self._git.default_branch()
        landed = f"refs/remotes/{REMOTE}/{branch}"
        self._git.read("fetch", "-q", REMOTE, f"+refs/heads/{branch}:{landed}")
        self._sha = self._git.sha(landed)
        self._revs = ("HEAD", landed) if work else (landed,)
        self.trees: tuple[WorkTree | CommitTree, ...] = (CommitTree(top, landed), *((WorkTree(top),) if work else ()))

    def retired(self, series: Series) -> frozenset[int]:
        return line_files.retired(self._git.root, series, self._revs)

    def listed(self, series: Iterable[Series]) -> frozenset[ReservedId]:
        return listed(self._git, series)

    def create(self, id: ReservedId) -> bool:
        """Reserve the number; False when its ref is there. Any other failure is raised and never read back:
        a ref that was created all the same is a gap (docs/retry-policy.md)"""
        route = f"repos/{self._writer.repo}/git/refs"
        fields = json.dumps({"ref": id.ref, "sha": self._sha})
        try:
            self._writer.write(None, ["api", "-X", "POST", route, "--input", "-"], fields)
        except Unsettled as error:
            raise ShipmillError(
                f"reserving {id} failed: {error}", "run it again, which takes the next number"
            ) from error
        except ShipmillError as error:
            if EXISTS in str(error):
                return False
            raise
        return True
