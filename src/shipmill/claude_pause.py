"""Spec 089: a credential's pause, shared by every gate on the host. A headless session that
ended on a usage limit (`limit`) or a refused credential (`auth`) writes a record for the
credential it ran with, `$XDG_STATE_HOME/shipmill/claude/<credential>.json`; every gate reads
the record for its own credential before it launches and, while it holds, starts no session.
`<credential>` names the credential without holding it: the first 16 hex digits of the SHA-256
of the token file's content (spec 035), or of the API key file's (spec 100, S-100-14), or
`login` for a gate with neither (D-100)"""

import datetime as dt
import hashlib
import json
import re
import subprocess
from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
from pathlib import Path

from shipmill.claude_auth import EnvAuthRunner, run_auth_in
from shipmill.claude_token import Kind, Token, session_env
from shipmill.domain.grammar import zoned as moment
from shipmill.errors import ReleaseError
from shipmill.walk import End, malformed, write

LOGIN = "login"  # the credential of a gate with no token file: the host's Claude Code login
CAUSES = (End.LIMIT, End.AUTH)
KEYS = frozenset({"cause", "session", "at", "resets_at", "notified", "lifted"})
NAMED = re.compile(r"login|[0-9a-f]{16}")  # what credential_id returns, and so a pause file's name


def credential_id(token: Token | None) -> str:
    """The credential a gate's sessions run with, as its pause is named: `login` without a
    token file, else the first 16 hex digits of the SHA-256 of the file's content, read again
    here, so replacing the file's content names another credential (S-089-5, S-089-9)"""
    if token is None:
        return LOGIN
    return hashlib.sha256(token.path.read_bytes()).hexdigest()[:16]


def pauses_dir(environ: Mapping[str, str], home: Path) -> Path:
    """`$XDG_STATE_HOME/shipmill/claude`, `~/.local/state` when XDG_STATE_HOME is unset or empty;
    a relative one is refused, as the XDG spec says"""
    base = environ.get("XDG_STATE_HOME", "")
    folder = Path(base) if base else home / ".local" / "state"
    if not folder.is_absolute():
        raise ReleaseError(
            f"XDG_STATE_HOME must be an absolute path, got {base!r}", "unset XDG_STATE_HOME, or make it absolute"
        )
    return folder / "shipmill" / "claude"


@dataclass(frozen=True, slots=True)
class Pause:
    """A credential's pause: why (limit or auth), the session whose end wrote it, when, for a
    limit the newest resetsAt its log carried (None when it carried none), when its one
    notification went out before D-161 removed the notifier (an auth pause's), None since, kept
    for the file's shape, and when it lifted, None
    while it holds. A lifted pause stays on disk, so the same session's end, which gate.json
    keeps naming until the next launch, never writes it again"""

    cause: End
    session: str
    at: dt.datetime
    resets_at: dt.datetime | None = None
    notified: dt.datetime | None = None
    lifted: dt.datetime | None = None

    @property
    def holds(self) -> bool:
        return self.lifted is None

    def __post_init__(self) -> None:
        if self.cause not in CAUSES:
            raise ValueError(f"a pause's cause is limit or auth, got {self.cause!r}")
        if self.resets_at is not None and self.cause is not End.LIMIT:
            raise ValueError("only a limit pause has resets_at")
        if not self.session:
            raise ValueError("a pause names the session whose end wrote it")

    def record(self) -> dict[str, object]:
        found: dict[str, object] = {"cause": self.cause.value, "session": self.session, "at": self.at.isoformat()}
        if self.resets_at is not None:
            found["resets_at"] = self.resets_at.isoformat()
        if self.notified is not None:
            found["notified"] = self.notified.isoformat()
        if self.lifted is not None:
            found["lifted"] = self.lifted.isoformat()
        return found

    def lifts_at(self, retry: dt.timedelta) -> dt.datetime | None:
        """When a limit pause lifts by the clock: its resetsAt, else retry_hours after it was
        written (S-089-8); an auth pause lifts on no clock (S-089-9)"""
        if self.cause is not End.LIMIT:
            return None
        return self.resets_at if self.resets_at is not None else self.at + retry

    def until(self, credential: str, retry: dt.timedelta, kind: Kind = Kind.TOKEN_FILE) -> str:
        """When it ends, as PAUSED and the watch name it; kind tells a token file's credential
        from an API key file's (spec 100), the login's being its name"""
        lifts = self.lifts_at(retry)
        if lifts is not None:
            return lifts.isoformat(timespec="minutes")
        if credential == LOGIN:
            return "claude auth status reports a login"
        return "the key changes" if kind is Kind.API_KEY else "the token changes"

    def lifting(self, at: dt.datetime) -> Pause:
        return replace(self, lifted=at)


def pause_path(folder: Path, credential: str) -> Path:
    if NAMED.fullmatch(credential) is None:
        raise ValueError(f"a credential is login or 16 hex digits, got {credential!r}")
    return folder / f"{credential}.json"


def load_pause(folder: Path, credential: str) -> Pause | None:
    """The credential's pause record, lifted or not, None without one; a file shipmill doesn't
    write is refused"""
    path = pause_path(folder, credential)
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict) or not {"cause", "session", "at"} <= set(data) <= KEYS:
            raise ValueError("expected cause, session, at, and resets_at, notified, and lifted or not")
        if not isinstance(data["session"], str):
            raise ValueError("session must be a string")
        if data["cause"] not in {c.value for c in CAUSES}:
            raise ValueError(f"cause must be limit or auth, got {data['cause']!r}")
        resets = moment(data["resets_at"], "resets_at") if "resets_at" in data else None
        notified = moment(data["notified"], "notified") if "notified" in data else None
        lifted = moment(data["lifted"], "lifted") if "lifted" in data else None
        return Pause(End(data["cause"]), data["session"], moment(data["at"], "at"), resets, notified, lifted)
    except ValueError as exc:
        raise malformed(path, exc) from None


def save_pause(folder: Path, credential: str, pause: Pause) -> None:
    write(pause_path(folder, credential), pause.record())


def newest_reset(events: list[Mapping[str, object]]) -> dt.datetime | None:
    """The newest `resetsAt` a session's `rate_limit_event`s carry, epoch seconds in their
    rate_limit_info, as a time: of the rejected ones, the limit that stopped it, when it has
    any, so an allowed warning about a later window doesn't stretch the pause; else of every
    one. None when none carries one"""
    rejected: list[dt.datetime] = []
    every: list[dt.datetime] = []
    for event in events:
        info = event.get("rate_limit_info")
        if event.get("type") != "rate_limit_event" or not isinstance(info, dict) or "resetsAt" not in info:
            continue
        resets = info["resetsAt"]
        if isinstance(resets, bool) or not isinstance(resets, int | float):
            raise ValueError(f"a rate_limit_event's resetsAt must be a number, got {resets!r}")
        at = dt.datetime.fromtimestamp(resets, tz=dt.UTC)
        every.append(at)
        if info.get("status") == "rejected":
            rejected.append(at)
    return max(rejected or every, default=None)


# `claude -p "/usage"` prints one line per usage window, `Current session: 24% used · resets ...`;
# it calls no model (spec 089)
USAGE = ("-p", "/usage")
WINDOW = re.compile(r"^\s*Current ([^:\n]+): (\d+(?:\.\d+)?)% used\b", re.MULTILINE)
UsageProbe = Callable[[Token | None], bool | None]  # room in every window, or None: unread


@dataclass(frozen=True, slots=True)
class Window:
    """One usage window `/usage` names, such as `session` or `week (all models)`, and its
    percent used"""

    name: str
    used: int | float  # a whole percent as an int, as `/usage` prints it

    def record(self) -> dict[str, object]:
        return {"name": self.name, "used": self.used}


def usage_windows(text: str) -> tuple[Window, ...]:
    """Each window `/usage`'s output names, in its order; none when it names none, as with an
    API key or text it can't read"""
    found: list[Window] = []
    for name, used in WINDOW.findall(text):
        value = float(used)
        found.append(Window(name.strip(), int(value) if value.is_integer() else value))
    return tuple(found)


def usage_room(text: str) -> bool | None:
    """Whether `/usage`'s output shows no window full: True when every window it names is
    under 100% used, False when one is at 100% or past it, None when it names none, so its
    output can't be read (S-089-7, S-089-8)"""
    windows = usage_windows(text)
    if not windows:
        return None
    return all(w.used < 100 for w in windows)


def usage_text(
    environ: Mapping[str, str], program: str, token: Token | None, run: EnvAuthRunner = run_auth_in
) -> str | None:
    """`claude -p "/usage"`'s output in the env a session gets; None when claude is gone by the
    time it runs, doesn't answer in 60 s, or exits non-zero"""
    try:
        proc = run([program, *USAGE], session_env(environ, token))
    except FileNotFoundError, subprocess.TimeoutExpired:
        return None
    return proc.stdout if proc.returncode == 0 else None


def usage_probe(environ: Mapping[str, str], program: str | None, run: EnvAuthRunner = run_auth_in) -> UsageProbe:
    """Spec 089 (S-089-7): `claude -p "/usage"` in the env a session gets, so with a token file
    its token as CLAUDE_CODE_OAUTH_TOKEN and never the host login; program is claude's path on
    the PATH a session gets. None, the probe failed or its output can't be read, when claude
    is missing, doesn't answer in 60 s, or exits non-zero (S-089-8). Its output is never shown"""

    def probe(token: Token | None) -> bool | None:
        if program is None:
            return None
        text = usage_text(environ, program, token, run)
        return None if text is None else usage_room(text)

    return probe


@dataclass(frozen=True, slots=True)
class Fanout:
    """Spec 157: whether a session may dispatch several agents at once, from the windows
    `/usage` named and `[agents] fanout_usage`. No threshold (the key unset), or no window
    read, is a fan-out (S-157-8, S-157-9)"""

    windows: tuple[Window, ...]
    threshold: int | None

    @property
    def fanout(self) -> bool:
        if self.threshold is None:
            return True
        return all(w.used < self.threshold for w in self.windows)

    def record(self) -> dict[str, object]:
        return {"windows": [w.record() for w in self.windows], "threshold": self.threshold, "fanout": self.fanout}

    def lines(self) -> list[str]:
        said = "yes" if self.fanout else "no"
        if not self.windows:
            return [f"fanout: {said} (no window read)"]
        return [*(f"{w.name}: {w.used}% used" for w in self.windows), f"fanout: {said}"]
