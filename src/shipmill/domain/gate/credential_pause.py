"""Spec 089: a credential's pause, shared by every gate on the host. A headless session that ended on a
usage limit (`limit`) or a refused credential (`auth`) pauses the credential it ran with, and while the
pause holds no gate using that credential starts a session. These are its type and rules: when an end
writes one, when it lifts, and what a held tick says. `store.credential_pauses` keeps the records.

A credential is named without holding it: `login` for the host's Claude Code login, else the first 16 hex
digits of the SHA-256 of its file's content (S-089-5, S-100-14, D-100)"""

import datetime as dt
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace

from shipmill.domain.gate.credential import (
    AUTH_FIX,
    ApiKey,
    ClaudeAuth,
    CredentialKind,
    Token,
    key_rejected_fix,
    rejected_fix,
)
from shipmill.domain.gate.gate_records import End

LOGIN = "login"  # the credential of a gate with no token file: the host's Claude Code login
CAUSES = (End.LIMIT, End.AUTH)
type UsageProbe = Callable[[Token | None], bool | None]
"""Whether every usage window has room, asked with the sessions' credential; None: unread"""
type AuthProbe = Callable[[Token | None], ClaudeAuth]
"""Whether Claude Code can authenticate, asked with the credential, None for the login"""


@dataclass(frozen=True, slots=True)
class CredentialPause:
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

    def record(self) -> dict[str, str]:
        found = {"cause": self.cause.value, "session": self.session, "at": self.at.isoformat()}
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

    def until(self, credential: str, retry: dt.timedelta, kind: CredentialKind = CredentialKind.TOKEN_FILE) -> str:
        """When it ends, as PAUSED and the watch name it; kind tells a token file's credential
        from an API key file's (spec 100), the login's being its name"""
        lifts = self.lifts_at(retry)
        if lifts is not None:
            return lifts.isoformat(timespec="minutes")
        if credential == LOGIN:
            return "claude auth status reports a login"
        return "the key changes" if kind is CredentialKind.API_KEY else "the token changes"

    def lifting(self, at: dt.datetime) -> CredentialPause:
        return replace(self, lifted=at)


@dataclass(frozen=True, slots=True)
class LimitReset:
    """When a usage limit resets, as one `rate_limit_event` of a session says, and whether that limit
    refused the session"""

    at: dt.datetime
    rejected: bool


def limit_resets(events: Sequence[Mapping[str, object]]) -> tuple[LimitReset, ...]:
    """Each `resetsAt` the `rate_limit_event`s of a session's stream-json carry, epoch seconds in their
    rate_limit_info, as a time, in their order"""
    found: list[LimitReset] = []
    for event in events:
        info = event.get("rate_limit_info")
        if event.get("type") != "rate_limit_event" or not isinstance(info, dict) or "resetsAt" not in info:
            continue
        resets = info["resetsAt"]
        if isinstance(resets, bool) or not isinstance(resets, int | float):
            raise ValueError(f"a rate_limit_event's resetsAt must be a number, got {resets!r}")
        found.append(LimitReset(dt.datetime.fromtimestamp(resets, tz=dt.UTC), info.get("status") == "rejected"))
    return tuple(found)


def newest_reset(resets: Sequence[LimitReset]) -> dt.datetime | None:
    """The newest reset a session's events carry: of the rejected ones, the limit that stopped it, when
    it has any, so an allowed warning about a later window doesn't stretch the pause; else of every
    one. None when none carries one"""
    rejected = [reset.at for reset in resets if reset.rejected]
    return max(rejected or [reset.at for reset in resets], default=None)


def writes(found: CredentialPause | None, session: str, end: End) -> bool:
    """Whether a session's end writes its credential's pause, found being the one on record (S-089-5):
    never twice for one session, lifted or not, and never over a pause that holds, save that an auth end
    replaces a limit pause: two gates whose sessions on one credential both ended would otherwise
    replace each other's record on every tick"""
    if found is None:
        return True
    if found.session == session:
        return False
    return not (found.holds and (found.cause is End.AUTH or end is End.LIMIT))


def holding(
    found: CredentialPause,
    credential: str,
    token: Token | None,
    auth: AuthProbe | None,
    usage: UsageProbe | None,
    retry: dt.timedelta,
    now: dt.datetime,
) -> str | None:
    """Spec 089 (S-089-6 to S-089-9): why a pause on record still holds, naming the cause and when it
    ends; None once it lifts. While a limit pause holds, each tick probes `/usage`
    with the sessions' own credential (usage): the first that shows no window full lifts it
    (S-089-7); one that shows a window full holds it, whatever the clock says; one that can't
    be read, or fails, lifts it at its resetsAt, or retry_hours after it began without one
    (S-089-8), as does every tick with no probe given (usage None); an auth pause on a token file holds until the
    file's content changes, which names another credential with no pause, and on the login
    until `claude auth status` (auth) reports one. A key file's pause (spec 100) is a token
    file's, save that /usage names no plan window for a key, so no probe runs and a limit pause
    lifts by the clock alone, and its auth pause holds until the key changes (S-100-14)"""
    keyed = isinstance(token, ApiKey)
    probe = None if keyed else usage
    lifts = found.lifts_at(retry)
    room = None if found.cause is not End.LIMIT or probe is None else probe(token)
    if (
        room is True
        or (room is None and lifts is not None and now >= lifts)
        or (found.cause is End.AUTH and credential == LOGIN and auth is not None and auth(None).ok)
    ):
        return None
    fix = None
    if found.cause is End.AUTH:
        fix = AUTH_FIX if token is None else key_rejected_fix(token.path) if keyed else rejected_fix(token.path)
    # a full window holds whatever the clock says, so PAUSED names no time it lifts at (S-089-7)
    kind = CredentialKind.API_KEY if keyed else CredentialKind.TOKEN_FILE
    until = "/usage shows room" if room is False else found.until(credential, retry, kind)
    limit = "a usage limit or the API credit" if keyed else "a usage limit"
    cause = limit if found.cause is End.LIMIT else "a refused credential"
    reason = f"{found.cause.value}: {cause} stopped session {found.session}; no session starts until {until}"
    if found.cause is End.LIMIT and probe is not None:
        reason += "; /usage shows a window full" if room is False else "; /usage can't be read"
    return reason if fix is None else f"{reason}; fix: {fix}"
