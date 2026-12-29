"""A checkout's files as `ops.line_edit` edits them (spec 024): their text, their atomic write, and
the ids their git history holds. And the trees `ops.ids` counts numbers in (spec 177)"""

import os
import posixpath
import stat
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.protected import REVIEW
from shipmill.domain.gate.reserved import DIRECTION as DIRECTION_IDS
from shipmill.domain.gate.reserved import ReservedId, Series
from shipmill.host.checkout import working_tree
from shipmill.host.git import Git
from shipmill.host.review_files import review_text
from shipmill.policy.direction import DIRECTION, Text


@dataclass(frozen=True, slots=True)
class LineFiles:
    """The files of the checkout whose top is root, read by the rule of the file edited"""

    root: Path
    read: Text

    def text(self, path: str) -> str | None:
        return self.read(path)

    def write(self, path: str, text: str) -> None:
        """Write atomically: a temporary file beside the target, renamed over it, so a reader
        never sees half a file. A symlink keeps pointing at the file it names, which gets the
        new text with its permissions kept"""
        target = (self.root / path).resolve()
        target.parent.mkdir(parents=True, exist_ok=True)
        temporary = target.with_name(f".{target.name}.shipmill-{os.getpid()}.tmp")
        try:
            temporary.write_bytes(text.encode("utf-8"))
            if target.exists():
                os.chmod(temporary, stat.S_IMODE(target.stat().st_mode))
            os.replace(temporary, target)
        finally:
            temporary.unlink(missing_ok=True)

    def numbers(self, paths: Sequence[PurePosixPath], prefix: str) -> frozenset[int]:
        """Every n of a `- <prefix>-n: ` line the paths ever held on the current branch: the lines
        each commit added, removed, or kept (`git log -p`); none before the first commit"""
        return _history(self.root, "HEAD", Series(prefix), [f":(literal){path}" for path in paths])


def _history(root: Path, rev: str, series: Series, pathspecs: Sequence[str]) -> frozenset[int]:
    """Every n of an item of the series that the files ever held at rev or before it"""
    git = Git(root)
    if git.run("rev-parse", "--is-shallow-repository").strip() == "true":
        raise ShipmillError(
            f"{root} is a shallow clone, so its history may lack a retired id",
            f"run `git -C {root} fetch --unshallow` first",
        )
    if not git.ok("rev-parse", "--verify", "-q", rev):
        return frozenset()
    asked = ("log", "-p", "--format=", "--no-color", "--no-ext-diff", "--no-renames", rev, "--")
    patch = git.run_bytes(*asked, *pathspecs).decode("utf-8", errors="replace")
    lines = (ReservedId.of_line(line[1:]) for line in patch.split("\n") if line[:1] in ("-", "+", " "))
    return frozenset(id.number for id in lines if id is not None and id.series is series)


def within(top: Path, path: Path) -> str:
    """The path from the checkout's top; refused for one outside it"""
    whole, root = path.resolve(), top.resolve()
    if not whole.is_relative_to(root):
        raise ShipmillError(f"{path} is outside the checkout {top}")
    return whole.relative_to(root).as_posix()


def retired(root: Path, series: Series, revs: Sequence[str], file: str = "") -> frozenset[int]:
    """Every number of the series the direction's files, or a REVIEW.md, ever held at the revs: the file named,
    or any. None for a decision or a spec, which is never taken out"""
    if series in DIRECTION_IDS:
        pathspecs = [f":(literal){DIRECTION}", f":(literal){DIRECTION.with_suffix('')}"]
    elif series is Series.RULE:
        pathspecs = [f":(literal){file}" if file else f":(glob)**/{REVIEW}"]
    else:
        return frozenset()
    return frozenset[int]().union(*(_history(root, rev, series, pathspecs) for rev in revs))


@dataclass(frozen=True, slots=True)
class WorkTree:
    """The files of a checkout as they are now, one git ignores left out of `names`"""

    root: Path

    def names(self) -> tuple[str, ...]:
        listed = Git(self.root).run_bytes("ls-files", "-z", "--cached", "--others", "--exclude-standard")
        names = (os.fsdecode(name) for name in dict.fromkeys(listed.split(b"\0")) if name)
        return tuple(name for name in names if (self.root / name).is_file())

    def names_in(self, folder: str) -> tuple[str, ...]:
        path = self.root / folder
        return tuple(sorted(file.name for file in path.iterdir() if file.is_file())) if path.is_dir() else ()

    def text(self, path: str) -> str | None:
        """The file's text; None too for one a link leads out of the checkout to"""
        file = self.root / path
        if not file.is_file() or not file.resolve().is_relative_to(self.root.resolve()):
            return None
        return file.read_bytes().decode("utf-8", errors="replace")


_LINK = "120000"  # the git mode of a symbolic link, whose blob is the link's target
_MAX_LINKS = 40  # links followed for one path before it reads as missing, as the kernel's ELOOP


class CommitTree:
    """The files of a commit of the checkout, named by a ref; a link is followed inside the commit's tree"""

    def __init__(self, root: Path, rev: str) -> None:
        self._git = Git(root)
        listed = self._git.run_bytes("ls-tree", "-r", "-z", "--full-tree", self._git.sha(rev)).split(b"\0")
        self._blobs: dict[str, str] = {}
        self._links: dict[PurePosixPath, str] = {}
        for entry in filter(None, listed):
            meta, _, name = entry.partition(b"\t")
            mode, kind, blob = meta.decode().split(" ")
            if mode == _LINK:
                self._links[PurePosixPath(os.fsdecode(name))] = blob
            elif kind == "blob":
                self._blobs[os.fsdecode(name)] = blob

    def names(self) -> tuple[str, ...]:
        linked = (path.as_posix() for path in self._links if self._followed(path.as_posix()) in self._blobs)
        return (*self._blobs, *linked)

    def names_in(self, folder: str) -> tuple[str, ...]:
        real = self._followed(folder)
        files = map(PurePosixPath, () if real is None else self.names())
        return tuple(file.name for file in files if file.parent.as_posix() == real)

    def text(self, path: str) -> str | None:
        blob = self._blobs.get(self._followed(path) or "")
        return None if blob is None else self._read(blob).decode("utf-8", errors="replace")

    def _read(self, blob: str) -> bytes:
        return self._git.run_bytes("cat-file", "blob", blob)

    def _followed(self, path: str) -> str | None:
        """The path with every link on its way followed; None for one that leaves the tree or loops"""
        at = PurePosixPath(path)
        for _ in range(_MAX_LINKS):
            link = next((part for part in (*reversed(at.parents), at) if part in self._links), None)
            if link is None:
                return at.as_posix()
            target = posixpath.join(link.parent, os.fsdecode(self._read(self._links[link])), at.relative_to(link))
            at = PurePosixPath(posixpath.normpath(target))
            if at.is_absolute() or at.parts[:1] == ("..",):
                return None
        return None


class MergeBase:
    """The base of the change in the checkout at root: its merge-base with a ref, and the ref"""

    def __init__(self, root: Path, ref: str) -> None:
        git = Git(root)
        try:
            tip = git.sha(ref)
            merged = git.run("merge-base", tip, "HEAD").strip()
        except ShipmillError as error:
            raise ShipmillError(
                f"no merge-base with {ref}: {error}",
                "name the ref the change is made against with --base, such as origin/master, and fetch the whole "
                "history first (in actions/checkout, `fetch-depth: 0`)",
            ) from error
        self._root = root
        self._tip = tip
        self.merged = CommitTree(root, merged)
        self.tip = CommitTree(root, tip)

    def had(self, series: Series, file: str) -> frozenset[int]:
        return retired(self._root, series, (self._tip,), file)


def direction_files(root: Path) -> LineFiles:
    """The files of the direction, one that links out of its folder never read"""
    return LineFiles(root, working_tree(root))


def review_files(root: Path) -> LineFiles:
    """The REVIEW.md files, one that links out of the checkout never read or written through"""
    return LineFiles(root, review_text(root))
