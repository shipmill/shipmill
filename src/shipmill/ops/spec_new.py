"""The next spec written from the template, `script specs new` (spec 013)"""

from collections.abc import Sequence
from pathlib import PurePath
from typing import Protocol

from shipmill.domain.gate import spec_format


class SpecFiles(Protocol):
    """The specs folder a spec is written in"""

    @property
    def directory(self) -> PurePath:
        """The folder, as it was given"""
        ...

    def names(self) -> Sequence[str]:
        """Its Markdown files"""
        ...

    def template(self) -> str:
        """The template's text"""
        ...

    def write(self, name: str, text: str) -> None:
        """Write a new file"""
        ...


def new(files: SpecFiles, slug: str, title: str | None) -> PurePath:
    """Write the next spec, its number and title filled in; its path"""
    number, name = spec_format.next_name(files.names(), slug, str(files.directory))
    heading = title or slug.replace("-", " ").capitalize()
    text = spec_format.filled(files.template(), number, heading, str(files.directory / "TEMPLATE.md"))
    files.write(name, text)
    return files.directory / name
