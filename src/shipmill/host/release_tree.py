"""A checkout's release tags in version order, and the areas the diff of each touches (spec 083)"""

from shipmill.domain.release.area_record import areas_of
from shipmill.domain.release.version import Version
from shipmill.host.git import Git


class ReleaseTree:
    def __init__(self, git: Git) -> None:
        self._git = git
        self.tags = git.tags()

    def before(self, version: Version) -> Version | None:
        """The newest tag before version in version order, never by creation date"""
        return max((t.version for t in self.tags if t.version < version), default=None)

    def touched(self, since: Version | None, version: Version) -> frozenset[str]:
        """The areas of `git diff --name-only since version`; with no since, the first release's, of
        every file the tag holds"""
        if since is None:
            return areas_of(p for p in self._git.run("ls-tree", "-r", "--name-only", version.tag).splitlines() if p)
        return areas_of(self._git.changed_paths(since.tag, version.tag))
