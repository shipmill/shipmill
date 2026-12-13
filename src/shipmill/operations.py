"""Spec 143: what every domain operation shares, and nothing about any one family.

An operation is a function in its family's module that takes typed inputs and a hub, checks
every rule before any write, and returns a `Done`, or raises `Refused` carrying one `Refusal`
per rule that failed. Each refusal names its `Code`, a stable name with the source of its rule
(a criterion id or a decision), the command that clears it, and who takes the next step.
`as_json` renders either outcome as the one object an operation's `--json` prints."""

import json
from dataclasses import dataclass, field
from enum import StrEnum

from shipmill.errors import ReleaseError


class Next(StrEnum):
    """Who takes the next step after a refusal (#2622)"""

    YOU = "you"  # the caller runs the refusal's fix
    MAINTAINER = "maintainer"  # only the maintainer can clear it
    GATE = "gate"  # a gate session clears it


class Code(StrEnum):
    """Every refusal an operation raises. A code is never renamed, and a retired code is never
    reused: a session or the gate branches on it"""

    FAILED = "FAILED"  # no rule: a GitHub read or write that failed
    NOT_MAINTAINER = "NOT_MAINTAINER"
    NO_OPEN_QUESTION = "NO_OPEN_QUESTION"
    OPEN_QUESTION = "OPEN_QUESTION"
    QUESTION_WAITS = "QUESTION_WAITS"
    NO_DECIDED_COMMENT = "NO_DECIDED_COMMENT"
    OPTION_UNLISTED = "OPTION_UNLISTED"
    BAD_ANSWER = "BAD_ANSWER"
    MISSING_FLAG = "MISSING_FLAG"
    BAD_LINE = "BAD_LINE"
    WRONG_KIND = "WRONG_KIND"
    ITEM_CLOSED = "ITEM_CLOSED"
    PLAN_UNCLEAR = "PLAN_UNCLEAR"
    GOAL_NOT_OPEN = "GOAL_NOT_OPEN"
    NOT_A_HEAD = "NOT_A_HEAD"
    LABELLED_ALREADY = "LABELLED_ALREADY"
    UNREAD = "UNREAD"
    RELAY_BY_OPERATION = "RELAY_BY_OPERATION"

    @property
    def rule(self) -> str | None:
        """The source of the rule this code refuses by; None only for FAILED"""
        return RULES[self]


# S-143-1: each code's rule source; a code missing here fails its test
RULES: dict[Code, str | None] = {
    Code.FAILED: None,
    Code.NOT_MAINTAINER: "D-68",  # a relay or a note names the maintainer
    Code.NO_OPEN_QUESTION: "S-055-5",  # an answer counts only after its question
    Code.OPEN_QUESTION: "S-144-2",  # a question waits, so the choice answers it
    Code.QUESTION_WAITS: "S-108-3",  # a move on an item whose question waits would answer it
    Code.NO_DECIDED_COMMENT: "D-103",  # a veto answers a decided comment
    Code.OPTION_UNLISTED: "S-107-3",  # an option the question lists
    Code.BAD_ANSWER: "S-107-8",  # a verb the entity takes, flags that go with the answer
    Code.MISSING_FLAG: "S-107-5",  # the flag an answer needs
    Code.BAD_LINE: "S-107-3",  # a flag's text on one line, not empty
    Code.WRONG_KIND: "S-107-8",  # the item is the entity the command names
    Code.ITEM_CLOSED: "S-107-5",  # a closed item moves nothing
    Code.PLAN_UNCLEAR: "S-107-5",  # a plan answer its reader reads as meant
    Code.GOAL_NOT_OPEN: "D-173",  # an open goal or a standing measure
    Code.NOT_A_HEAD: "S-108-3",  # a project move on a head its reader reads
    Code.LABELLED_ALREADY: "S-108-4",  # a move whose label is already where it would put it
    Code.UNREAD: "S-107-2",  # the reader reads the comment back as composed
    Code.RELAY_BY_OPERATION: "S-143-8",  # a relay goes through its operation
}


@dataclass(frozen=True, slots=True)
class Refusal:
    """One rule that failed: message is the reason in prose, with at most a quoted excerpt of
    text read from GitHub; fix the command that clears it, built from shipmill's own templates,
    None when nothing the caller runs clears it"""

    code: Code
    message: str
    fix: str | None = None
    next: Next = Next.YOU

    @property
    def rule(self) -> str | None:
        return self.code.rule

    def line(self) -> str:
        """The refusal as its stderr line reads past `shipmill: `"""
        return f"{self.code}: {self.message}"

    def as_dict(self) -> dict[str, str | None]:
        return {"code": str(self.code), "rule": self.rule, "message": self.message, "fix": self.fix, "next": self.next}


class Refused(ReleaseError):
    """An operation's refusal: every independent rule that failed, in one raise. A ReleaseError,
    so the CLI exits 2 and the gate's tick record keeps the first refusal's fix (spec 048)"""

    def __init__(self, *refusals: Refusal) -> None:
        if not refusals:
            raise ValueError("Refused needs at least one refusal")
        # the messages alone, as a ReleaseError's; `lines` puts each one's code before it
        super().__init__("\n".join(refusal.message for refusal in refusals), refusals[0].fix)
        self.refusals = refusals

    @property
    def codes(self) -> list[Code]:
        return [refusal.code for refusal in self.refusals]

    def lines(self) -> list[str]:
        """S-143-3: what the CLI prints on stderr without --json, one line per refusal, each
        starting with its code: `shipmill: <CODE>: <message>`"""
        return [f"shipmill: {refusal.line()}" for refusal in self.refusals]


def refuse(code: Code, message: str, fix: str | None = None, next_step: Next = Next.YOU) -> Refused:
    """One refusal, raised as Refused"""
    return Refused(Refusal(code, message, fix, next_step))


def failed(exc: ReleaseError, message: str | None = None) -> Refused:
    """S-143-5: a failure that is no rule, such as a GitHub read that failed after the retry
    policy (D-174): FAILED, with no rule, no fix, and the caller next"""
    if isinstance(exc, Refused):
        return exc
    return Refused(Refusal(Code.FAILED, message or str(exc)))


def joined(*found: Refused | None) -> Refused | None:
    """The refusals of every Refused given, in order, as one; None when none is given"""
    refusals = [refusal for refused in found if refused is not None for refusal in refused.refusals]
    return Refused(*refusals) if refusals else None


@dataclass(frozen=True, slots=True)
class Done:
    """An operation's result: the comment's URL (None on a dry run), whether it was a dry run,
    whether needs-decision came off, the comment composed, and the lines the text form prints"""

    comment: str | None
    dry_run: bool
    label_removed: bool
    body: str
    text: tuple[str, ...] = field(default=())

    def result(self) -> dict[str, str | bool | None]:
        return {
            "comment": self.comment,
            "dry_run": self.dry_run,
            "label_removed": self.label_removed,
            "body": self.body,
        }


def as_json(operation: str, item: str, outcome: Done | Refused) -> str:
    """The one JSON object an operation's --json prints: ok with its result, or its refusals"""
    if isinstance(outcome, Done):
        found: dict[str, object] = {"ok": True, "operation": operation, "item": item, "result": outcome.result()}
    else:
        refusals = [refusal.as_dict() for refusal in outcome.refusals]
        found = {"ok": False, "operation": operation, "item": item, "refusals": refusals}
    return json.dumps(found)
