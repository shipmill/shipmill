"""The base result of `docs/v2-architecture.md` section 2's output rule (spec 166 section 5, O-1,
spec 169 section 2): every command's result has `ok`, true, and names its command. A refusal or an
unexpected failure is a type of its own, `Failure`, which prints as `{"ok": false, "command": ...,
"refusals": [{"code", "rule", "message", "fix", "next"}]}`. A refusal exits 2; an unexpected failure exits
1 with the one refusal `INTERNAL` (O-2). The old tree's operations keep `operations.as_json`'s
`operation` and `item` keys until each moves in 4.2"""

from dataclasses import dataclass, field
from typing import Literal

from shipmill.domain.errors import ShipmillError
from shipmill.ops.refusal import Code, Next, Refusal, Refused

REFUSED = 2
INTERNAL = 1


def _named(command: str) -> None:
    if not command or command != command.strip():
        raise ShipmillError(f"a result names its command, got {command!r}")


@dataclass(frozen=True, slots=True)
class Result:
    """A command's result: `ok`, always true, and its command as its words read (`items show`). A
    result type of a moved command derives from it and adds its own fields"""

    ok: Literal[True] = field(default=True, init=False)
    command: str

    def __post_init__(self) -> None:
        _named(self.command)


@dataclass(frozen=True, slots=True)
class Reported:
    """One refusal as a command prints it: its code, the rule's source, the reason, the command
    that clears it, and who takes that step"""

    code: Code
    rule: str | None
    message: str
    fix: str | None
    next: Next = Next.YOU

    @classmethod
    def of(cls, refusal: Refusal) -> Reported:
        return cls(refusal.code, refusal.source, refusal.message, refusal.fix, refusal.next)


@dataclass(frozen=True, slots=True)
class Failure:
    """A command that gave no result: `ok`, always false, its command, and what stopped it, each
    refusal or the one unexpected failure"""

    ok: Literal[False] = field(default=False, init=False)
    command: str
    refusals: tuple[Reported, ...]

    def __post_init__(self) -> None:
        _named(self.command)
        if not isinstance(self.refusals, tuple) or not all(isinstance(r, Reported) for r in self.refusals):
            raise ShipmillError(f"a failure's refusals are Reported alone, not {self.refusals!r}")
        if not self.refusals:
            raise ShipmillError(f"{self.command}'s failure names at least one refusal")
        if len(self.refusals) != 1 and any(r.code is Code.INTERNAL for r in self.refusals):
            raise ShipmillError(f"an unexpected failure is its result's one refusal, not {self.refusals!r}")

    @property
    def exit_code(self) -> int:
        """2 for a refusal, 1 for an unexpected failure"""
        return INTERNAL if self.refusals[0].code is Code.INTERNAL else REFUSED


@dataclass(frozen=True, slots=True)
class Unfinished(Failure):
    """A command that failed after a write: `written` holds the URLs of what it wrote, so a caller
    knows a retry finishes the rest"""

    written: tuple[str, ...]


def refused(command: str, error: Refused) -> Failure:
    """A `Refused` a command raised, as what it prints"""
    return Failure(command, tuple(Reported.of(r) for r in error.refusals))


def internal(command: str, error: BaseException) -> Failure:
    """An unexpected failure as what it prints: the one refusal `INTERNAL`, naming the exception"""
    return Failure(command, (Reported.of(Refusal(Code.INTERNAL, f"{type(error).__name__}: {error}")),))
