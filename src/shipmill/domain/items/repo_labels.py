"""A repository's labels and the open items that carry them, as `doctor` reads them (specs 126 and 128)"""

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class RepoLabel:
    """A label as the repository holds it: its name and its description, '' for none"""

    name: str
    description: str


@dataclass(frozen=True, slots=True)
class LabelledItems:
    """The open issues and pull requests carrying a label: the numbers of the first few read,
    and how many there are in all"""

    numbers: tuple[int, ...]
    total: int
