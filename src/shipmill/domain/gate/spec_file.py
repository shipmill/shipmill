"""A spec as the command that opens its pull request names it: its file, its branch, and the facts of its
first lines"""

from dataclasses import dataclass
from pathlib import PurePosixPath

from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.spec_text import SPEC_PATH


@dataclass(frozen=True, slots=True)
class SpecPath:
    """A spec's file, docs/specs/NNN-<slug>.md, relative to the repo's root"""

    number: str  # NNN, as the file name writes it
    slug: str

    @classmethod
    def parse(cls, text: str) -> SpecPath:
        if SPEC_PATH.fullmatch(text) is None:
            raise ShipmillError(
                "a spec's path is docs/specs/NNN-<slug>.md, relative to the repo's root, its slug lowercase words "
                f"joined by '-'; got {text!r}"
            )
        number, _, slug = PurePosixPath(text).stem.partition("-")
        return cls(number, slug)

    @property
    def path(self) -> PurePosixPath:
        return PurePosixPath(f"docs/specs/{self.number}-{self.slug}.md")

    @property
    def branch(self) -> str:
        return f"spec/{self.number}-{self.slug}"


@dataclass(frozen=True, slots=True)
class SpecHead:
    """A spec's title, its status, and the goal ids its `serves:` line names: none for `serves: quality
    bar` or without the line"""

    title: str
    status: str
    goals: tuple[str, ...] = ()
