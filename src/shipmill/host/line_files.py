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
from shipmill.domain.gate.spec_format import is_spec
from shipmill.host.checkout import working_tree
from shipmill.host.decision_file import blobs
from shipmill.host.git import REMOTE, Git
from shipmill.host.review_files import review_text
from shipmill.host.spec_folder import DEFAULT_DIR as SPECS
from shipmill.host.spec_folder import ready
from shipmill.policy.direction import DIRECTION, Text


@dataclass(frozen=True, slots=True)
class LineFiles:
    """The files of the checkout whose top is root, read by the rule of the file edited"""

    root: Path
    read: Text

    def text(self, path: str) -> str | None:
        return self.read(path)

    def ready(self, path: str) -> None:
        """Refuse a file `write` can't write, which needs its folder for the temporary one"""
        target = (self.root / path).resolve()
        ready(target, Path(path))
        ready(target.parent, Path(path).parent, folder=True)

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
        return _in_folder(self, folder)

    def real(self, path: str) -> str | None:
        top, whole = self.root.resolve(), (self.root / path).resolve()
        return whole.relative_to(top).as_posix() if whole.is_relative_to(top) else None

    def text(self, path: str) -> str | None:
        real = self.real(path)
        if real is None or not (file := self.root / real).is_file():
            return None
        return file.read_bytes().decode("utf-8", errors="replace")

    def texts(self, paths: Sequence[str]) -> tuple[str | None, ...]:
        return tuple(self.text(path) for path in paths)


def _in_folder(tree: WorkTree | CommitTree, folder: str) -> tuple[str, ...]:
    """The names of the tree's files right in the folder, a link to it followed"""
    real = tree.real(folder)
    files = map(PurePosixPath, () if real is None else tree.names())
    return tuple(file.name for file in files if file.parent.as_posix() == real)


_LINK = "120000"  # the git mode of a symbolic link, whose blob is the link's target
_MAX_LINKS = 40  # links followed for one path before it reads as missing, as the kernel's ELOOP


class CommitTree:
    """The files of a commit of the checkout, named by a ref; a link is followed inside the commit's tree"""

    def __init__(self, root: Path, rev: str) -> None:
        self._git = Git(root)
        listed = self._git.run_bytes("ls-tree", "-r", "-z", "--full-tree", self._git.sha(rev)).split(b"\0")
        self._blobs: dict[str, str] = {}
        self._links: dict[PurePosixPath, str] = {}
        self._targets: dict[PurePosixPath, str] = {}
        for entry in filter(None, listed):
            meta, _, name = entry.partition(b"\t")
            mode, kind, blob = meta.decode().split(" ")
            if mode == _LINK:
                self._links[PurePosixPath(os.fsdecode(name))] = blob
            elif kind == "blob":
                self._blobs[os.fsdecode(name)] = blob

    def names(self) -> tuple[str, ...]:
        """Every file, and every link, whatever it names: following each would read its blob"""
        return (*self._blobs, *(path.as_posix() for path in self._links))

    def names_in(self, folder: str) -> tuple[str, ...]:
        return _in_folder(self, folder)

    def text(self, path: str) -> str | None:
        blob = self._blobs.get(self.real(path) or "")
        return None if blob is None else self._read(blob).decode("utf-8", errors="replace")

    def texts(self, paths: Sequence[str]) -> tuple[str | None, ...]:
        """Each file's text, in one git call however many there are"""
        ids = [self._blobs.get(self.real(path) or "") for path in paths]
        read = iter(blobs(self._git.root, [blob for blob in ids if blob is not None]))
        found = [None if blob is None else next(read) for blob in ids]
        return tuple(None if text is None else text.decode("utf-8", errors="replace") for text in found)

    def _read(self, blob: str) -> bytes:
        return self._git.run_bytes("cat-file", "blob", blob)

    def real(self, path: str) -> str | None:
        """The path with every link on its way followed; None for one that leaves the tree or loops"""
        at = PurePosixPath(path)
        for _ in range(_MAX_LINKS):
            link = next((part for part in (*reversed(at.parents), at) if part in self._links), None)
            if link is None:
                return at.as_posix()
            if link not in self._targets:
                self._targets[link] = os.fsdecode(self._read(self._links[link]))
            target = posixpath.join(link.parent, self._targets[link], at.relative_to(link))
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
        self._git = git
        self._tip = tip
        self.merged = CommitTree(root, merged)
        self.tip = CommitTree(root, tip)

    def landed(self) -> CommitTree | None:
        ref = f"refs/remotes/{REMOTE}/{self._git.default_branch()}"
        if not self._git.ok("rev-parse", "--verify", "-q", ref) or self._git.sha(ref) == self._tip:
            return None
        return CommitTree(self._git.root, ref)

    def had(self, series: Series, file: str) -> frozenset[int]:
        if series is not Series.SPEC:
            return retired(self._git.root, series, (self._tip,), file)
        asked = ("log", "--format=", "--name-only", "--no-renames", "-z", self._tip, "--", f":(top,literal){SPECS}")
        names = {PurePosixPath(os.fsdecode(name)).name for name in self._git.run_bytes(*asked).split(b"\0")}
        return frozenset(int(name.partition("-")[0]) for name in names if is_spec(name))


def direction_files(root: Path) -> LineFiles:
    """The files of the direction, one that links out of its folder never read"""
    return LineFiles(root, working_tree(root))


def review_files(root: Path) -> LineFiles:
    """The REVIEW.md files, one that links out of the checkout never read or written through"""
    return LineFiles(root, review_text(root))
