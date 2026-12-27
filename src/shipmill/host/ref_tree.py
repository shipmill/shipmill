"""The files of a commit of the checkout, as `product check --ref` reads the direction (spec 034): as
committed there, symlinks followed inside that commit's tree by the containment rules of the working
tree's (`host.checkout.working_tree`)"""

import posixpath
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath

from shipmill.domain.errors import ShipmillError
from shipmill.host.git import Git
from shipmill.policy.direction import OutsideRepo


@dataclass(frozen=True, slots=True)
class GitRef:
    """A git ref of the checkout, as given, and the commit it resolved to (spec 034)"""

    name: str
    commit: str

    @classmethod
    def resolve(cls, root: Path, name: str) -> GitRef:
        """The ref's commit; refused when git can't resolve it to one, which is never
        read as a direction absent at it"""
        if not name or name.startswith("-") or name != name.strip():
            raise ShipmillError(f"a git ref names a commit, such as origin/main; got {name!r}")
        git = Git(root)
        if not git.ok("rev-parse", "--verify", "-q", f"{name}^{{commit}}"):
            raise ShipmillError(
                f"git can't resolve {name} to a commit in {root}; fetch it, or name a branch, tag, or commit it holds"
            )
        return cls(name, git.sha(name))

    def __str__(self) -> str:
        return self.name


_SYMLINK = "120000"  # the git mode of a symbolic link, whose blob is the link's target
_MAX_LINKS = 40  # symlinks followed for one path before it reads as missing, as the kernel's ELOOP


@dataclass(frozen=True, slots=True)
class _Entry:
    mode: str
    kind: str  # blob, tree, or commit (a submodule)
    object: str


@dataclass(slots=True)
class RefTree:
    """The tree of the commit a ref names (spec 034): the files as committed there, symlinks
    followed inside that tree by the same containment rules as the working tree's"""

    git: Git
    ref: GitRef
    _entries: dict[PurePosixPath, _Entry | None] = field(default_factory=dict)

    def text(self, relative: str) -> str | None:
        """The file's text as `direction.Text` gives it; a link out of its folder is never read"""
        path = self._resolve(PurePosixPath(relative))
        if path is None:
            return None
        if not _outside(path):
            entry = self._entry(path)
            if entry is None or entry.kind != "blob":
                return None
            folder = self._resolve(PurePosixPath(relative).parent)
            if folder is not None and not _outside(folder) and path.is_relative_to(folder):
                try:
                    return self.git.run_bytes("cat-file", "blob", entry.object).decode("utf-8")
                except UnicodeDecodeError as exc:
                    raise ShipmillError(f"{self.ref}:{relative} is not UTF-8 text: {exc}") from None
        raise OutsideRepo(f"{self.ref}:{relative} is a link out of its folder")

    def _entry(self, path: PurePosixPath) -> _Entry | None:
        """The commit tree's entry at path, None when there is none; path holds no symlink"""
        if path not in self._entries:
            out = self.git.run_bytes("ls-tree", "-z", "--full-tree", self.ref.commit, "--", path.as_posix())
            found = None
            for record in out.decode("utf-8", errors="replace").split("\0"):
                meta, _, name = record.partition("\t")
                if name == path.as_posix():
                    mode, kind, obj = meta.split(" ")
                    found = _Entry(mode, kind, obj)
            self._entries[path] = found
        return self._entries[path]

    def _resolve(self, relative: PurePosixPath) -> PurePosixPath | None:
        """The path with each symlink in it followed within the commit's tree; None when a part
        is missing or the links loop. A link out of the repo gives a path outside it"""
        done = PurePosixPath()
        parts = list(relative.parts)
        links = 0
        while parts:
            current = done / parts.pop(0)
            entry = self._entry(current)
            if entry is None:
                return None
            if entry.mode != _SYMLINK:
                done = current
                continue
            links += 1
            if links > _MAX_LINKS:
                return None
            target = self.git.run_bytes("cat-file", "blob", entry.object).decode("utf-8", errors="replace")
            if target.startswith("/"):
                return PurePosixPath(target)
            joined = PurePosixPath(posixpath.normpath(posixpath.join(done.as_posix(), target)))
            if _outside(joined):
                return joined
            parts = [p for p in joined.parts if p != "."] + parts
            done = PurePosixPath()
        return done


def _outside(path: PurePosixPath) -> bool:
    """Whether a path resolved at a ref leaves the repo"""
    return path.is_absolute() or path.parts[:1] == ("..",)
