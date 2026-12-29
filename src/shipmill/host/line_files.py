"""A checkout's files as `ops.line_edit` edits them (spec 024): their text, their atomic write, and
the ids their git history holds. And the trees `ops.ids` counts numbers in (spec 177)"""

import os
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
from shipmill.host.ref_tree import GitRef, RefTree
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


def retired(root: Path, series: Series, revs: Sequence[str]) -> frozenset[int]:
    """Every number of the series the direction's files, or any REVIEW.md, ever held at the revs; none for a
    decision or a spec, which is never taken out"""
    if series in DIRECTION_IDS:
        pathspecs = [f":(literal){DIRECTION}", f":(literal){DIRECTION.with_suffix('')}"]
    elif series is Series.RULE:
        pathspecs = [f":(glob)**/{REVIEW}"]
    else:
        return frozenset()
    return frozenset[int]().union(*(_history(root, rev, series, pathspecs) for rev in revs))


@dataclass(frozen=True, slots=True)
class WorkTree:
    """The files of a checkout as they are now, one git ignores left out"""

    root: Path

    def names(self) -> tuple[str, ...]:
        listed = Git(self.root).run("ls-files", "-z", "--cached", "--others", "--exclude-standard").split("\0")
        files = ((name, self.root / name) for name in dict.fromkeys(listed) if name)
        return tuple(name for name, path in files if path.is_file() and not path.is_symlink())

    def text(self, path: str) -> str | None:
        return working_tree(self.root)(path)


class CommitTree:
    """The files of a commit of the checkout, named by a ref"""

    def __init__(self, root: Path, rev: str) -> None:
        self._git = Git(root)
        self._tree = RefTree(self._git, GitRef.resolve(root, rev))

    def names(self) -> tuple[str, ...]:
        listed = self._git.run("ls-tree", "-r", "-z", self._tree.ref.commit).split("\0")
        entries = (entry.partition("\t") for entry in listed if entry)
        return tuple(name for mode, _, name in entries if mode.startswith("100"))  # a file, no symlink or submodule

    def text(self, path: str) -> str | None:
        return self._tree.text(path)


def direction_files(root: Path) -> LineFiles:
    """The files of the direction, one that links out of its folder never read"""
    return LineFiles(root, working_tree(root))


def review_files(root: Path) -> LineFiles:
    """The REVIEW.md files, one that links out of the checkout never read or written through"""
    return LineFiles(root, review_text(root))
