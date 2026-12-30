"""The numbers of decisions, specs, the direction's items and the review rules, each reserved on GitHub as a
ref only one caller can create (spec 177, section 1)"""

from dataclasses import dataclass
from enum import StrEnum
from typing import Self

from shipmill.domain.errors import ShipmillError
from shipmill.domain.grammar import LARGEST

REFS = "refs/shipmill/ids/"
_DIGITS = len(str(LARGEST))


class Series(StrEnum):
    """The numbers that run on together, by the prefix of their ids; the review rules of every `REVIEW.md`
    of a repo are one series"""

    DECISION = "D"
    SPEC = "S"
    GOAL = "G"
    NON_GOAL = "N"
    USER = "U"
    QUALITY = "Q"
    RULE = "I"

    @property
    def refs(self) -> str:
        """What the name of each of its refs starts with"""
        return f"{REFS}{self.value}-"


DIRECTION = frozenset({Series.GOAL, Series.NON_GOAL, Series.USER, Series.QUALITY})


@dataclass(frozen=True, slots=True, order=True)
class ReservedId:
    """One number of a series, such as D-250. A spec's is written here as its ref has it, S-7 and not S-007"""

    series: Series
    number: int

    def __post_init__(self) -> None:
        if not 1 <= self.number <= LARGEST:
            raise ShipmillError(f"an id's number runs from 1 to {LARGEST}, got {self.series.value}-{self.number}")

    @classmethod
    def parse(cls, text: str) -> Self:
        """The id a person gives, a spec's with or without its leading zeros"""
        found = cls._read(text, zeros=True)
        if found is None:
            named = ", ".join(series.value for series in Series)
            raise ShipmillError(f"{text!r} is no id: one is <prefix>-<n>, such as D-250, its prefix one of {named}")
        return found

    @classmethod
    def of_ref(cls, ref: str) -> Self | None:
        """The id a ref reserves; None for a ref of any other name"""
        return cls._read(ref.removeprefix(REFS), zeros=False) if ref.startswith(REFS) else None

    @classmethod
    def of_line(cls, line: str) -> Self | None:
        """The id of a list's item, `- G-3: <text>`; None for any other line"""
        item, colon, _ = line.partition(": ")
        return cls._read(item.removeprefix("- "), zeros=False) if colon and item.startswith("- ") else None

    @classmethod
    def _read(cls, text: str, *, zeros: bool) -> Self | None:
        prefix, dash, digits = text.partition("-")
        if not dash or prefix not in Series or not (digits.isascii() and digits.isdecimal()):
            return None
        if zeros and prefix == Series.SPEC:
            digits = digits.lstrip("0")
        if not digits or digits[0] == "0" or len(digits) > _DIGITS:
            return None
        return cls(Series(prefix), int(digits))

    @property
    def ref(self) -> str:
        return f"{self.series.refs}{self.number}"

    def __str__(self) -> str:
        return f"{self.series.value}-{self.number}"
