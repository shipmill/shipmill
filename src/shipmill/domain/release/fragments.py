"""Changelog fragments: one file per pull request under the policy's [changelog] fragments folder, each
holding what the pull request would have written under Unreleased (spec 013).

A stable release writes them into its CHANGELOG section and deletes them; until then every command that
reads what is pending reads Unreleased plus the fragments, in file-name order"""

from collections.abc import Iterable
from dataclasses import dataclass
from typing import Protocol

from shipmill.domain.errors import ShipmillError
from shipmill.domain.release.changelog import Entry, Style, fragment_entries

README = "README.md"
"""The file that keeps the folder in git; never a fragment"""

SUFFIX = ".md"


@dataclass(frozen=True, slots=True)
class Fragment:
    path: str  # relative to the repo root, as <folder>/<name>.md
    entries: tuple[Entry, ...]


class Source(Protocol):
    """Where the folder's files are read from: a revision, or the checkout"""

    def files(self, folder: str) -> list[str]:
        """Every file under folder, as paths relative to it; ShipmillError naming the folder
        when it doesn't exist"""
        ...

    def text(self, path: str) -> str: ...


def read(source: Source, folder: str, style: Style) -> list[Fragment]:
    """The folder's fragments in file-name order; ShipmillError naming the file on one that
    sits in a subfolder, isn't .md, or doesn't read as entries"""
    fragments = []
    for name in sorted(source.files(folder)):
        path = f"{folder}/{name}"
        if "/" in name:
            raise ShipmillError(f"{path}: a fragment sits right in {folder}, not in a subfolder")
        if name == README:
            continue
        if not name.endswith(SUFFIX) or name == SUFFIX:
            raise ShipmillError(f"{path}: not a fragment; a file in {folder} is a <name>{SUFFIX} or {README}")
        fragments.append(Fragment(path, tuple(fragment_entries(source.text(path), style, path))))
    return fragments


def entries(fragments: Iterable[Fragment]) -> list[Entry]:
    return [e for f in fragments for e in f.entries]


def where(folder: str | None) -> str:
    """Where pending entries come from, for a message: 'Unreleased', or 'Unreleased or in <folder>'"""
    return "Unreleased" if folder is None else f"Unreleased or in {folder}"
