"""What every command that opens a pull request asks of its text: who makes the change, no line that
shipmill writes itself, GitHub's size, and no leak. `command` is the one a refusal names"""

from collections.abc import Mapping, Sequence

from shipmill import cli_command
from shipmill.domain.errors import ShipmillError
from shipmill.domain.grammar import SESSION_ID
from shipmill.domain.items.origin import (
    GATE_ENV,
    NO_SESSION,
    ORIGIN_KEY,
    SESSION_ENV,
    Origin,
    OriginLines,
    SessionId,
    carries_origin,
)
from shipmill.domain.marks.agent_marker import BODY_LIMIT, marked
from shipmill.domain.marks.codec import marker_like
from shipmill.ops.refusal import Code, Refusal


def refused(command: str, code: Code, why: str, fix: str | None = None, rule: str | None = None) -> Refusal:
    return Refusal(code, f"shipmill {command} is refused: {why}", fix, rule=rule)


def origin_lines(command: str, given: str | None, environ: Mapping[str, str]) -> OriginLines | Refusal:
    """Who makes the change (S-119-4, S-119-5): the gate's session where the gate started this one, and
    elsewhere what --session names"""
    if environ.get(GATE_ENV) == "1":
        if given is not None:
            return refused(
                command,
                Code.ORIGIN_SESSION,
                f"--session is given in a session shipmill gate started ({GATE_ENV}=1), whose origin is the "
                f"gate's, read from {SESSION_ENV} (spec 119); drop --session",
            )
        try:
            return OriginLines(SessionId.of_env(environ), Origin.GATE)
        except ShipmillError as error:
            return refused(command, Code.ORIGIN_SESSION, str(error))
    if given is None:
        return refused(
            command,
            Code.ORIGIN_SESSION,
            "it needs --session outside a session shipmill gate started, to write the pull request's origin lines "
            f"(spec 119): --session <your Claude Code session's id> writes `{ORIGIN_KEY}: steered`, --session "
            f"{NO_SESSION} writes `{ORIGIN_KEY}: hand` for a person with no session",
        )
    if given == NO_SESSION:
        return OriginLines(SessionId(None), Origin.HAND)
    if SESSION_ID.fullmatch(given.lower()) is None:
        said = f"--session {given!r} is no session id: a UUID (8-4-4-4-12 hex) or {NO_SESSION} (spec 119)"
        return refused(command, Code.ORIGIN_SESSION, said)
    return OriginLines(SessionId(given.lower()), Origin.STEERED)


def typed_marker(command: str, body: str) -> Refusal | None:
    marker = next((line.strip()[:60] for line in body.splitlines() if marker_like(line)), None)
    if marker is None:
        return None
    said = f"a line of the body file is a shipmill marker ({marker!r}), which shipmill writes itself (S-150-11)"
    return refused(command, Code.RECORD_MARKER, f"{said}; take it out")


def typed_origin(command: str, body: str) -> Refusal | None:
    if not carries_origin(body):
        return None
    said = (
        "the body file carries a `Shipmill-Session:` or `Shipmill-Origin:` line, which the operation writes "
        "itself (spec 119); take it out, and name the session with --session outside a gate session"
    )
    return refused(command, Code.RECORD_MARKER, said)


def too_long(command: str, body: str) -> Refusal | None:
    size = len(marked(body))
    if size <= BODY_LIMIT:
        return None
    said = f"the body it would write is {size:,} characters with its marker, over GitHub's {BODY_LIMIT:,} (S-050-5)"
    return refused(command, Code.TOO_LONG, f"{said}; shorten the body file")


def leaked(command: str, leaks: Sequence[tuple[str, str]], fix: str | None = None) -> Refusal | None:
    """leaks are each a field and the kind found in it, never the text"""
    if not leaks:
        return None
    named = "; ".join(f"{kind} in {where}" for where, kind in leaks)
    said = f"the leak check found {named} (D-94); nothing was written. Run `{cli_command()} leaks check` on the text"
    return refused(command, Code.LEAK, f"{said} to see where", fix)
