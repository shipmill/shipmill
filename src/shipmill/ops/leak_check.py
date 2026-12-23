"""What `leaks check` and `leaks push` answer (spec 081, spec 169 section 3): the findings that
refuse and the high-entropy strings that warn, each with no secret in it (S-081-14)"""

from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum
from typing import Self

from shipmill.domain.leaks import Destination, Detector, Finding, Visibility, refused_lines, warned_lines
from shipmill.ops.result import Result


class Outcome(StrEnum):
    """Whether a finding refuses the text. A check that couldn't run is a refusal, no outcome"""

    CLEAN = "clean"
    FOUND = "found"


@dataclass(frozen=True, slots=True)
class Found:
    """A finding as a command prints it: `said` is its line, which names a term, but a secret only
    by its variable and file or by its first 4 characters"""

    detector: Detector
    where: str
    line: int | None
    said: str

    @classmethod
    def of(cls, finding: Finding) -> Found:
        return cls(finding.detector, finding.where, finding.line, finding.said())


@dataclass(frozen=True, slots=True)
class Leaks(Result):
    """What a leak check found: the repo the text goes to with its visibility, None when it wasn't
    read or couldn't be, and `destination`, how the check took them; every finding and warning; what
    to do about the findings; and what gh said of a visibility it couldn't read"""

    outcome: Outcome
    repo: str | None
    visibility: Visibility | None
    destination: str
    findings: tuple[Found, ...]
    warnings: tuple[Found, ...]
    fix: str | None
    unread: tuple[str, ...]

    @classmethod
    def of(
        cls,
        command: str,
        destination: Destination,
        findings: Sequence[Finding],
        warnings: Sequence[Finding],
        fix: str,
        unread: Sequence[str] = (),
    ) -> Self:
        return cls(
            command=command,
            outcome=Outcome.FOUND if findings else Outcome.CLEAN,
            repo=destination.repo,
            visibility=destination.visibility,
            destination=destination.said(),
            findings=tuple(Found.of(finding) for finding in findings),
            warnings=tuple(Found.of(finding) for finding in warnings),
            fix=fix if findings else None,
            unread=tuple(unread),
        )

    def lines(self) -> list[str]:
        """The text a person reads: gh's error, then the refusal with its first findings and the
        fix, or the first warnings; nothing for a clean text with none"""
        if self.outcome is Outcome.FOUND:
            said = [found.said for found in self.findings]
            return [*self.unread, *refused_lines(f"shipmill {self.command}", self.destination, said, self.fix or "")]
        return [*self.unread, *warned_lines([found.said for found in self.warnings])]
