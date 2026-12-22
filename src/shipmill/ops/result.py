"""The base result of `docs/v2-architecture.md` section 2's output rule (spec 166 section 5, O-1):
every command's result names its command, and a refusal or an unexpected failure is a result
too, `{"ok": false, "command": ..., "refusals": [{"code", "rule", "message", "fix"}]}`. A refusal
exits 2; an unexpected failure exits 1 with the one refusal `INTERNAL` (O-2). The old tree's
operations keep `operations.as_json`'s `operation` and `item` keys until each moves in 4.2"""

from dataclasses import dataclass, field

from shipmill.domain.errors import ShipmillError
from shipmill.ops.refusal import Code, Refusal, Refused

OK = 0
REFUSED = 2
INTERNAL = 1


@dataclass(frozen=True, slots=True)
class Result:
    """A command's result: its command, as its words read (`items show`), and the refusals that
    stopped it, none for a result. A result type of a moved command derives from it and adds its
    own fields"""

    command: str
    refusals: tuple[Refusal, ...] = field(default=(), kw_only=True)

    def __post_init__(self) -> None:
        if not self.command or self.command != self.command.strip():
            raise ShipmillError(f"a result names its command, got {self.command!r}")
        if not isinstance(self.refusals, tuple) or not all(isinstance(r, Refusal) for r in self.refusals):
            raise ShipmillError(f"a result's refusals are Refusals alone, not {self.refusals!r}")
        internal = [r for r in self.refusals if r.code is Code.INTERNAL]
        if internal and len(self.refusals) != 1:
            raise ShipmillError(f"an unexpected failure is the result's one refusal, not {self.refusals!r}")

    @property
    def ok(self) -> bool:
        return not self.refusals

    @property
    def exit_code(self) -> int:
        """0 for a result, 2 for a refusal, 1 for an unexpected failure"""
        if self.ok:
            return OK
        return INTERNAL if self.refusals[0].code is Code.INTERNAL else REFUSED

    def refusal(self) -> dict[str, object]:
        """The refusal object a failed result prints; a ShipmillError on a result that is ok"""
        if self.ok:
            raise ShipmillError(f"{self.command} returned a result, not a refusal")
        return {
            "ok": False,
            "command": self.command,
            "refusals": [
                {"code": r.code.value, "rule": r.source, "message": r.message, "fix": r.fix} for r in self.refusals
            ],
        }


def refused(command: str, error: Refused) -> Result:
    """A `Refused` a command raised, as its result"""
    return Result(command, refusals=error.refusals)


def internal(command: str, error: BaseException) -> Result:
    """An unexpected failure as its result: the one refusal `INTERNAL`, naming the exception"""
    return Result(command, refusals=(Refusal(Code.INTERNAL, f"{type(error).__name__}: {error}"),))
