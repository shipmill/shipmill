"""A row of `doctor`: how the part of the setup it names stands, and why"""

from dataclasses import dataclass
from enum import StrEnum


class Status(StrEnum):
    """FAIL makes `doctor` exit 1; a WARN and a PASS don't"""

    PASS = "PASS"
    WARN = "WARN"
    FAIL = "FAIL"


@dataclass(frozen=True, slots=True)
class Row:
    status: Status
    name: str
    detail: str


def judged(ok: bool, name: str, detail: str, warn: bool = False) -> Row:
    """A PASS when ok, else a FAIL, or a WARN with warn"""
    return Row(Status.PASS if ok else Status.WARN if warn else Status.FAIL, name, detail)
