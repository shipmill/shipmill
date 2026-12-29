"""The next spec written from the template, `script specs new` (spec 013)"""

from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import PurePath
from typing import Protocol

from shipmill.domain.gate import spec_format
from shipmill.domain.gate.reserved import Series
from shipmill.ops.ids import Numbers


class SpecFiles(Protocol):
    """The specs folder a spec is written in"""

    @property
    def directory(self) -> PurePath:
        """The folder, as it was given"""
        ...

    def ready(self) -> None:
        """Refuse a folder that can't be written in"""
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


@dataclass(frozen=True, slots=True)
class NewSpec:
    """The spec written, and whether its number is reserved on GitHub"""

    path: PurePath
    reserved: bool


def new(files: SpecFiles, slug: str, title: str | None, numbers: Numbers) -> NewSpec:
    """Write the next spec, its number and title filled in, the number taken once nothing else can refuse it"""
    files.ready()
    held = spec_format.numbers_beside(files.names(), slug, str(files.directory))
    heading = title or slug.replace("-", " ").capitalize()
    template, where = files.template(), str(files.directory / "TEMPLATE.md")
    spec_format.filled(template, 1, heading, where)  # refused here, before a number is used up
    taken = numbers.take(Series.SPEC, held)
    name = spec_format.file_name(taken.id.number, slug)
    files.write(name, spec_format.filled(template, taken.id.number, heading, where))
    return NewSpec(files.directory / name, taken.reserved)
