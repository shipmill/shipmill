"""Line edits of the structured Markdown files agents change through commands (spec 024):
docs/product.md and REVIEW.md. An edit inserts, rewrites, or removes whole lines and leaves
every other line byte for byte as it was, line endings included. The ids an edit hands out
come from the file's git history, so a retired id is never handed out again.

It writes in the working tree alone, never a commit and nothing on GitHub, so an edit gives its
result and no `Done`"""

from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum
from pathlib import PurePosixPath
from typing import Protocol, Self

from shipmill.domain.errors import ShipmillError
from shipmill.ops.result import Result


class Files(Protocol):
    """The checkout's files as an edit takes them, each named relative to its top"""

    def text(self, path: str, /) -> str | None:
        """The file's text, its line endings kept; None when there is no such file"""

    def ready(self, path: str, /) -> None:
        """Refuse a file that can't be written"""

    def write(self, path: str, text: str, /) -> None:
        """The file with this text, all of it or nothing"""

    def numbers(self, paths: Sequence[PurePosixPath], prefix: str, /) -> frozenset[int]:
        """Every n of a `- <prefix>-n: ` line the paths ever held on the current branch"""


class Act(StrEnum):
    """What an edit did"""

    WRITTEN = "written"
    REMOVED = "removed"
    NOTHING = "nothing"


@dataclass(frozen=True, slots=True)
class LineEdited(Result):
    """The line an edit wrote or removed, the file it is in and its number there. With nothing to
    remove, `text` says so, and the file and the number are null"""

    act: Act
    file: str | None
    line: int | None
    text: str


@dataclass(frozen=True, slots=True)
class LineAdded(LineEdited):
    """The line of a new item, and whether its number is reserved on GitHub (spec 177)"""

    reserved: bool

    @classmethod
    def of(cls, edited: LineEdited, reserved: bool) -> Self:
        return cls(edited.command, edited.act, edited.file, edited.line, edited.text, reserved)


@dataclass(frozen=True, slots=True)
class LineText:
    """The text an edit writes into one line: not empty, one line, no surrounding whitespace"""

    value: str

    def __post_init__(self) -> None:
        if not self.value or self.value != self.value.strip() or len(self.value.splitlines()) != 1:
            raise ShipmillError(f"the text is one line, not empty, without surrounding whitespace; got {self.value!r}")

    def __str__(self) -> str:
        return self.value


class Document:
    """A file's lines, each with its own line ending; only the lines an edit touches change"""

    def __init__(self, text: str) -> None:
        self.lines = text.splitlines(keepends=True)
        self.eol = next((_ending(line) for line in self.lines if _ending(line)), "\n")  # the file's own

    def text(self) -> str:
        return "".join(self.lines)

    def content(self, index: int) -> str:
        """Line `index` (from 0) without its line ending"""
        line = self.lines[index]
        return line[: len(line) - len(_ending(line))]

    def blank(self, index: int) -> bool:
        return not self.content(index).strip()

    def insert(self, index: int, lines: Sequence[str], pad: bool = False) -> int:
        """Insert lines before line `index` (from 0; len(lines) appends); pad puts a blank line
        between them and a non-blank neighbour. Returns the index of the first given line. At
        the end of a file without a final line ending, the old last line gains one and the new
        last line goes without, so the file still ends as it did"""
        block = list(lines)
        prepended = pad and index > 0 and not self.blank(index - 1)
        if prepended:
            block.insert(0, "")
        if pad and index < len(self.lines) and not self.blank(index):
            block.append("")
        unterminated = index == len(self.lines) and self.lines and not _ending(self.lines[-1])
        if unterminated:
            self.lines[-1] += self.eol
        written = [line + self.eol for line in block]
        if unterminated:
            written[-1] = block[-1]
        self.lines[index:index] = written
        return index + 1 if prepended else index

    def replace(self, index: int, line: str) -> None:
        self.lines[index] = line + _ending(self.lines[index])

    def delete(self, index: int) -> None:
        """Remove line `index`; removing a last line without a line ending takes the new last
        line's ending too, so the file still ends as it did"""
        if index == len(self.lines) - 1 and index > 0 and not _ending(self.lines[index]):
            self.lines[index - 1] = self.content(index - 1)
        del self.lines[index]

    def section_start(self, heading: int) -> int:
        """Where a line goes at the top of the section whose heading is line `heading` (from 0):
        after the blank line under the heading when there is one, else right under it"""
        under = heading + 1
        return under + 1 if under < len(self.lines) and self.blank(under) else under


def _ending(line: str) -> str:
    return next((eol for eol in ("\r\n", "\n", "\r") if line.endswith(eol)), "")
