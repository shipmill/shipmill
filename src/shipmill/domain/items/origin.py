"""Spec 119: who made a change, as two plain lines, `Shipmill-Session:` and `Shipmill-Origin:`. A pull
request's body carries them, and its merge commit's message carries them on as git trailers. They
stay lines, not a marker (spec 171, choice 6)"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum

from shipmill.domain.errors import ShipmillError
from shipmill.domain.grammar import SESSION_ID
from shipmill.domain.items.credit import Pull, with_trailers
from shipmill.domain.marks.agent_marker import BODY_LIMIT, carries, marked, stripped

SESSION_KEY = "Shipmill-Session"
ORIGIN_KEY = "Shipmill-Origin"
NO_SESSION = "none"
ORIGIN_METHODS = frozenset({"squash", "merge"})  # the methods whose merge gets a body (S-119-7)
GATE_ENV = "SHIPMILL_GATE"  # `1` in a session `shipmill gate` started, as the delivery hook reads it (D-82)
SESSION_ENV = "SHIPMILL_SESSION"  # the id `shipmill gate` started its headless session with


class Origin(StrEnum):
    """Who made a change (spec 119); UNKNOWN only for a merge whose pull request names none"""

    GATE = "gate"
    STEERED = "steered"
    HAND = "hand"
    UNKNOWN = "unknown"


# a body names these; unknown only a merge writes
_WRITTEN = frozenset({Origin.GATE, Origin.STEERED, Origin.HAND})


@dataclass(frozen=True, slots=True)
class SessionId:
    """The `Shipmill-Session` value: a session's id as a lowercase UUID, or none"""

    value: str | None

    def __post_init__(self) -> None:
        if self.value is not None and SESSION_ID.fullmatch(self.value) is None:
            raise ShipmillError(f"{self.value!r} is no session id: a lowercase UUID (8-4-4-4-12 hex) or {NO_SESSION}")

    @classmethod
    def of_env(cls, environ: Mapping[str, str]) -> SessionId:
        """The id the gate put in SESSION_ENV, none without one (a session of an older gate);
        a UUID in either case is the same id, written lowercase; anything else exits 2"""
        given = environ.get(SESSION_ENV)
        if given is None:
            return cls(None)
        if SESSION_ID.fullmatch(given.lower()) is None:
            raise ShipmillError(
                f"{SESSION_ENV} is {given!r}, no session id; shipmill gate sets it to its session's UUID (spec 119)"
            )
        return cls(given.lower())

    def __str__(self) -> str:
        return NO_SESSION if self.value is None else self.value


@dataclass(frozen=True, slots=True)
class OriginLines:
    """A change's origin and the session that made it"""

    session: SessionId
    origin: Origin

    @property
    def trailers(self) -> list[str]:
        return [f"{SESSION_KEY}: {self.session}", f"{ORIGIN_KEY}: {self.origin}"]

    @property
    def text(self) -> str:
        return "\n".join(self.trailers)

    @property
    def named(self) -> str:
        """The two lines as a refusal names them"""
        return " and ".join(f"`{line}`" for line in self.trailers)


def _origin_line(line: str) -> tuple[str, str] | None:
    """The key and the value of a line that is, stripped, one of the two, its key read without
    case; None for any other line"""
    name, colon, value = line.strip().partition(":")
    for key in (SESSION_KEY, ORIGIN_KEY) if colon else ():
        if name.lower() == key.lower():
            return key, value.strip()
    return None


def carries_origin(body: str) -> bool:
    """Whether any line of body is a `Shipmill-Session:` or `Shipmill-Origin:` line"""
    return any(_origin_line(line) for line in body.splitlines())


def read_origin(body: str) -> tuple[OriginLines | None, list[str]]:
    """S-119-1: the origin lines of body, each key on a line of its own once and well formed;
    else None and each problem, led by its key: a line missing or given more than once, an
    origin other than gate, steered, or hand, a session other than a lowercase UUID or none,
    steered with none, and hand with a UUID"""
    found: dict[str, list[str]] = {SESSION_KEY: [], ORIGIN_KEY: []}
    for key, value in filter(None, map(_origin_line, body.splitlines())):
        found[key].append(value)
    problems: list[str] = []
    for key in (SESSION_KEY, ORIGIN_KEY):
        if not found[key]:
            problems.append(f"{key}: missing")
        elif len(found[key]) > 1:
            problems.append(f"{key}: given {len(found[key])} times; write it once")
    session: SessionId | None = None
    origin: Origin | None = None
    if len(found[SESSION_KEY]) == 1:
        value = found[SESSION_KEY][0]
        if value == NO_SESSION or SESSION_ID.fullmatch(value) is not None:
            session = SessionId(None if value == NO_SESSION else value)
        else:
            problems.append(
                f"{SESSION_KEY}: {value!r} is out of form; write the session's id as a lowercase UUID, or none"
            )
    if len(found[ORIGIN_KEY]) == 1:
        value = found[ORIGIN_KEY][0]
        if value in _WRITTEN:
            origin = Origin(value)
        else:
            problems.append(f"{ORIGIN_KEY}: {value!r} is out of form; write gate, steered, or hand")
    if session is not None and origin is Origin.STEERED and session.value is None:
        problems.append(f"{SESSION_KEY}: none with {ORIGIN_KEY}: steered; a steered session writes its own id")
    if session is not None and origin is Origin.HAND and session.value is not None:
        problems.append(f"{SESSION_KEY}: a session's id with {ORIGIN_KEY}: hand; by hand, write none")
    if problems or session is None or origin is None:
        return None, problems
    return OriginLines(session, origin), []


def with_origin(body: str, lines: OriginLines) -> str:
    """body with lines as its text's last paragraph, above the agent marker when body carries
    it, which then ends the body as `marked` writes it"""
    text = stripped(body).rstrip()
    out = f"{text}\n\n{lines.text}" if text else lines.text
    return marked(out) if carries(body) else out


def _refused_origin(what: str, problems: Sequence[str]) -> ShipmillError:
    listed = "\n".join(f"  {problem}" for problem in problems)
    return ShipmillError(
        f"{what} is refused: the body's origin lines don't hold (spec 119); a person's session writes "
        f"`{SESSION_KEY}: <its session id>` and `{ORIGIN_KEY}: steered`, a person with no session "
        f"`{SESSION_KEY}: none` and `{ORIGIN_KEY}: hand`, each on a line of its own:\n{listed}"
    )


def sent_origin(what: str, body: str, environ: Mapping[str, str]) -> str | None:
    """S-119-1, S-119-2, S-119-4: the body a pull request opens with in body's place, None to send
    it as given. In a gate session (GATE_ENV is `1`) a body with neither line gets both above the
    agent marker, the session from SESSION_ENV with origin gate, and one whose lines name another
    session or origin is refused. Elsewhere the body must carry both lines well formed, and origin
    gate is refused. what names the call a refusal is of"""
    in_gate = environ.get(GATE_ENV) == "1"
    gate = OriginLines(SessionId.of_env(environ), Origin.GATE) if in_gate else None
    if gate is not None and not carries_origin(body):
        text = with_origin(body, gate)
        if len(text) > BODY_LIMIT:
            raise ShipmillError(
                f"{what}'s body, with its origin lines (spec 119), is {len(text):,} characters, over GitHub's limit "
                f"of {BODY_LIMIT:,}; shorten it"
            )
        return text
    found, problems = read_origin(body)
    if found is None:
        raise _refused_origin(what, problems)
    if gate is None and found.origin is Origin.GATE:
        raise ShipmillError(
            f"{what} is refused: `{ORIGIN_KEY}: gate` is written only by a session shipmill gate started "
            f"({GATE_ENV}=1), and this one isn't (spec 119); write steered with your session's id, or hand "
            "with none"
        )
    if gate is not None and found != gate:
        raise ShipmillError(
            f"{what} is refused: the body names {found.named}, but this session shipmill gate started is "
            f"{gate.named} (spec 119); drop the two lines and shipmill gh writes them"
        )
    return None


def edited_origin(what: str, was: str, now: str) -> OriginLines | None:
    """S-119-6: the origin lines an edit of a pull request's body from was to now adds back: was's,
    when it carries a well-formed pair and now names neither key; None when there is nothing to
    add, as for a pull request opened before spec 119. A now whose lines aren't was's pair is
    refused"""
    kept, _ = read_origin(was)
    if kept is None or not carries_origin(now):
        return kept
    found, problems = read_origin(now)
    if found is None:
        raise _refused_origin(what, problems)
    if found != kept:
        raise ShipmillError(
            f"{what} is refused: the new body names {found.named}, but the pull request's current body names "
            f"{kept.named}, and an edit keeps its origin (spec 119); drop the two lines and shipmill gh keeps them"
        )
    return None


def merge_origin(pull: Pull) -> tuple[OriginLines, str | None]:
    """S-119-8: the origin a merge of pull writes, and the stderr line saying it reads as
    unknown (None otherwise): the pair its body carries; with none, `hand` for a GitHub User
    whose login doesn't end in [bot] and whose body has no agent marker as a line of its own,
    else `unknown`. Never a refusal"""
    found, _ = read_origin(pull.body)
    if found is not None:
        return found, None
    if pull.author_type == "User" and not pull.author.login.endswith("[bot]") and not carries(pull.body):
        return OriginLines(SessionId(None), Origin.HAND), None
    return OriginLines(SessionId(None), Origin.UNKNOWN), f"origin: #{pull.number} names none; written as unknown"


def without_origin(text: str) -> str:
    """text with every Shipmill-Session and Shipmill-Origin line removed from its last
    paragraph, the one git reads trailers from; the paragraphs above it are kept as they are. A
    last paragraph of origin lines only goes whole, and the one above it, last now, is read the
    same way, so no origin line is left where the trailers will be written"""
    text = text.rstrip()
    head, gap, last = text.rpartition("\n\n")
    kept = [line for line in last.splitlines() if _origin_line(line) is None]
    if kept:
        return head + gap + "\n".join(kept)
    return without_origin(head) if head.strip() else ""


def with_origin_trailers(text: str, lines: OriginLines) -> str:
    """S-119-7: text with its last paragraph's origin lines removed and lines' two
    added to its trailer block, after any trailer there (a credit's Co-authored-by)"""
    return with_trailers(without_origin(text), lines.trailers)
