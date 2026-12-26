"""A checkout's files as `ops.line_edit` edits them (spec 024): their text, their atomic write, and
the ids their git history holds"""

import os
import stat
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

from shipmill.domain.errors import ShipmillError
from shipmill.host.checkout import working_tree
from shipmill.host.git import Git
from shipmill.host.review_files import review_text
from shipmill.policy.direction import Text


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
        git = Git(self.root)
        if git.run("rev-parse", "--is-shallow-repository").strip() == "true":
            raise ShipmillError(
                f"{self.root} is a shallow clone, so its history may lack a retired id",
                f"run `git -C {self.root} fetch --unshallow` first",
            )
        if not git.ok("rev-parse", "--verify", "-q", "HEAD"):
            return frozenset()
        asked = ("log", "-p", "--format=", "--no-color", "--no-ext-diff", "--no-renames", "--")
        patch = git.run_bytes(*asked, *(f":(literal){path}" for path in paths)).decode("utf-8", errors="replace")
        return frozenset(n for line in patch.split("\n") if (n := _number(line, prefix)) is not None)


def _number(line: str, prefix: str) -> int | None:
    """The n of a patch's line that holds the item `- <prefix>-n: `; None for any other line"""
    item, colon, _ = line[1:].partition(": ")
    start = f"- {prefix}-"
    number = item.removeprefix(start)
    listed = line[:1] in ("-", "+", " ") and colon and item.startswith(start)
    return int(number) if listed and number.isascii() and number.isdigit() and len(number) <= 18 else None


def direction_files(root: Path) -> LineFiles:
    """The files of the direction, one that links out of its folder never read"""
    return LineFiles(root, working_tree(root))


def review_files(root: Path) -> LineFiles:
    """The REVIEW.md files, one that links out of the checkout never read or written through"""
    return LineFiles(root, review_text(root))
