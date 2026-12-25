"""What `revert open` still takes from the old `spec open`: its session flag and its leak check's shape.
Both commands' code is `ops.spec_open` and `ops.pull_rules` (spec 171, slice 19); this file goes with
`revert.py`"""

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Protocol

from shipmill.domain.items.origin import (
    GATE_ENV,
    NO_SESSION,
    ORIGIN_KEY,
    SESSION_ENV,
    Origin,
    OriginLines,
    SessionId,
)
from shipmill.errors import ReleaseError

SESSION_FLAG = "--session"


class Leaks(Protocol):
    """The leak check (spec 081) on what the command sends; each raises before anything is sent"""

    def body(self, text: str) -> None:
        """The body's text, as the pull request's body sends it"""
        ...

    def push(self, refspec: str) -> None:
        """The commit a push of refspec to origin would send"""
        ...


@dataclass(frozen=True, slots=True)
class SessionFlag:
    """S-119-5: the `--session` of a command of shipmill's own that opens a pull request
    (`spec open`, `revert open`), and, in a session `shipmill gate` started (GATE_ENV is `1`),
    the session's id the gate put in SESSION_ENV; gate is None elsewhere. Read with `lines`
    before the command's first write"""

    given: str | None
    gate: SessionId | None

    @classmethod
    def of(cls, given: str | None, environ: Mapping[str, str]) -> SessionFlag:
        """The flag as given, with the gate's session read from environ; an id in SESSION_ENV
        that is no UUID exits 2 here, before any write, rather than in shipmill gh after the push"""
        return cls(given, SessionId.of_env(environ) if environ.get(GATE_ENV) == "1" else None)

    def lines(self, command: str) -> OriginLines:
        """The origin lines the command writes as its body's last paragraph: in a gate session the
        gate's id with gate, the lines shipmill gh would write (S-119-4), so the body holds them as
        the App or as the host; elsewhere a UUID with steered and `none` with hand. Exits 2 for
        a flag given in a gate session, none given outside one, and a value neither a UUID nor
        none"""
        if self.gate is not None:
            if self.given is not None:
                raise ReleaseError(
                    f"{command} {SESSION_FLAG} is refused in a session shipmill gate started ({GATE_ENV}=1): "
                    f"its origin is the gate's, read from {SESSION_ENV} (spec 119); drop {SESSION_FLAG}. "
                    "Nothing was written"
                )
            return OriginLines(self.gate, Origin.GATE)
        if self.given is None:
            raise ReleaseError(
                f"{command} needs {SESSION_FLAG} outside a session shipmill gate started, to write its pull "
                f"request's origin lines (spec 119): {SESSION_FLAG} <your Claude Code session's id> writes "
                f"`{ORIGIN_KEY}: steered`, {SESSION_FLAG} {NO_SESSION} writes `{ORIGIN_KEY}: hand` for a person "
                "with no session. Nothing was written"
            )
        if self.given == NO_SESSION:
            return OriginLines(SessionId(None), Origin.HAND)
        try:
            session = SessionId(self.given.lower())
        except ReleaseError:
            raise ReleaseError(
                f"{command} {SESSION_FLAG} {self.given!r} is no session id: a UUID (8-4-4-4-12 hex) or "
                f"{NO_SESSION} (spec 119). Nothing was written"
            ) from None
        return OriginLines(session, Origin.STEERED)
