"""The REVIEW.md files of a checkout (spec 024): which there are, which apply to a change, and their
text, never one from outside the checkout"""

from collections.abc import Sequence
from pathlib import Path, PurePosixPath

from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.protected import REVIEW, names_over
from shipmill.host.git import Git
from shipmill.policy.direction import Text


def review_text(root: Path) -> Text:
    """A REVIEW.md's text, None when there is no such file. One that a symlink, its own or a
    folder's, leads outside the checkout is refused, one that dangles too, so a change can't feed a
    file from elsewhere on the machine to the reviewer and an edit never writes one"""

    def text(file: str) -> str | None:
        path = root / file
        target = path.resolve()
        if not target.is_relative_to(root.resolve()):
            raise ShipmillError(f"{file} resolves to {target}, outside the repository {root}; it is never read")
        if not path.exists():
            return None
        try:
            return path.read_bytes().decode("utf-8")
        except UnicodeDecodeError as exc:
            raise ShipmillError(f"{path} is not UTF-8 text: {exc}") from None

    return text


def review_names(root: Path) -> list[str]:
    """Every REVIEW.md in the checkout, tracked or new and not ignored, the root's first"""
    listed = Git(root).run("ls-files", "-z", "--cached", "--others", "--exclude-standard")
    found = {name for name in listed.split("\0") if PurePosixPath(name).name == REVIEW and (root / name).is_file()}
    return sorted(found, key=lambda name: (name.count("/"), PurePosixPath(name).parts))


def applying(root: Path, paths: Sequence[str]) -> list[str]:
    """The REVIEW.md files for changes to paths: the root's, then those of every directory from the
    root to each file, the ones `review check` reads, so `review show` never refuses what it passed"""
    return names_over(review_names(root), [_changed(root, path) for path in paths])


def _changed(root: Path, path: str) -> str:
    """A changed file as a path relative to the checkout's top; it need not exist (a deletion)"""
    given = Path(path)
    if given.is_absolute():
        given = given.parent.resolve() / given.name
        if not given.is_relative_to(root.resolve()):
            raise ShipmillError(f"--path {path} is outside the repository {root}")
        given = given.relative_to(root.resolve())
    relative = PurePosixPath(given.as_posix())
    if ".." in relative.parts or not relative.parts:
        raise ShipmillError(f"--path is a file in the repository, relative to its root; got {path!r}")
    return relative.as_posix()


def review_in(root: Path, folder: str | None) -> str:
    """The REVIEW.md an edit changes: the root's, or that of --dir, an existing directory in
    the repository given relative to its root"""
    if folder is None:
        return REVIEW
    relative = PurePosixPath(Path(folder).as_posix())
    if relative.is_absolute() or ".." in relative.parts:
        raise ShipmillError(f"--dir is a directory in the repository, relative to its root; got {folder!r}")
    target = root / relative
    if not target.is_dir():
        raise ShipmillError(f"--dir {folder}: no such directory in {root}")
    if not target.resolve().is_relative_to(root.resolve()):
        raise ShipmillError(f"--dir {folder} resolves to {target.resolve()}, outside the repository {root}")
    return (relative / REVIEW).as_posix()
