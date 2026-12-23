"""What `leaks check` and `leaks push` answer (spec 081, spec 169 section 3): the findings that
refuse and the high-entropy strings that warn, each with no secret in it (S-081-14)"""

from collections.abc import Sequence
from dataclasses import dataclass, replace
from enum import StrEnum

from shipmill.domain.errors import ShipmillError
from shipmill.domain.leaks import (
    Detector,
    Finding,
    Secret,
    blanked,
)
from shipmill.ops.refusal import Code, Refusal, Refused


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


def withheld(error: ShipmillError, known: Sequence[Secret] = ()) -> Refused:
    """The refusal of a check that couldn't run, its text with no secret in it (S-081-14): a ref, a
    path or an option it quotes may hold one"""
    given = error.refusals if isinstance(error, Refused) else (Refusal(Code.FAILED, str(error), error.fix),)
    return Refused(
        [
            replace(
                refusal,
                message=blanked(refusal.message, known),
                fix=None if refusal.fix is None else blanked(refusal.fix, known),
            )
            for refusal in given
        ]
    )
