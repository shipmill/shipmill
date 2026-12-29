"""What pauses a tick (spec 173, slice 16): the pauses the ended sessions write (specs 089, 095 and #2493), and the
one that holds this gate, read before a launch. A held pause starts nothing and stops nothing (S-116-14)"""

import datetime as dt
from collections.abc import Iterable, Sequence
from typing import Protocol

from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.credential_pause import CredentialPause
from shipmill.domain.gate.gate_records import End
from shipmill.domain.gate.host_pause import HOST_CAUSES, LIMIT_HELD, HostPause
from shipmill.domain.gate.launch import Launch
from shipmill.domain.gate.limit_refusal import limit_refusal
from shipmill.domain.gate.preflight_pause import LiveNoted, Preflight, PreflightPause
from shipmill.domain.gate.session_state import Dead

HOST_ENDS = frozenset({*HOST_CAUSES, End.NETWORK})


class CredentialPauses(Protocol):
    """The host's record of paused credentials (spec 089), read by each gate on it"""

    @property
    def credential(self) -> str:
        """The one this gate's sessions run with, as its pause names it, never the token"""
        ...

    def note(self, launch: Launch, end: End | None) -> CredentialPause | None:
        """The pause an end writes for the credential its session ran with, once per session"""
        ...

    def holds(self, noted: CredentialPause | None, retry: dt.timedelta) -> str | None:
        """Why this gate's credential starts nothing; noted: what this tick wrote, which a dry run didn't"""
        ...


class HostPauses(Protocol):
    """The host's own pauses: its disk and GitHub's budget (spec 095), the network and Claude's refusal of the
    account (#2493)"""

    def note(self, launch: Launch, end: End | None) -> HostPause | None: ...

    def holds(self, noted: HostPause | None) -> str | None: ...

    def note_end(self, launch: Launch, end: End) -> PreflightPause | None:
        """A network end's or Claude's API 403's; an ok end may lift the latter"""
        ...

    def bucket(self) -> str | None:
        """S-114-9: the gate's GitHub budget paused or at its reserve, or GitHub's outage on it, before any read"""
        ...

    def preflight(self) -> str | None:
        """#2492 (D-167): the host's failed hooks or Claude login, which a running session doesn't wait on"""
        ...

    def refused(self) -> str:
        """S-155-12: why the bucket starts nothing once GitHub's limit refused a call of this tick and named no
        reset: what the ledger knows of it, else the pause this writes"""
        ...

    def holds_end(self, written: Sequence[PreflightPause]) -> str | None: ...


class TickPauses(Protocol):
    """The pauses a gate keeps, each None where its host keeps none"""

    @property
    def credentials(self) -> CredentialPauses | None: ...

    @property
    def host(self) -> HostPauses | None: ...


def note_live(ended: Sequence[tuple[Launch, End]], pauses: TickPauses) -> LiveNoted:
    """S-116-13: each live launch's end written on the tick that records it, since the launch then leaves
    gate.json and no later tick reads that end"""
    credentials: list[tuple[str, CredentialPause]] = []
    host: HostPause | None = None
    ends: list[PreflightPause] = []
    for launch, end in ended:
        if pauses.credentials is not None and launch.credential is not None:
            pause = pauses.credentials.note(launch, end)
            if pause is not None:
                credentials.append((launch.credential, pause))
        if pauses.host is not None:
            wrote = pauses.host.note(launch, end)
            host = wrote if host is None else host
            by_end = pauses.host.note_end(launch, end)
            ends += [] if by_end is None else [by_end]
    return LiveNoted(tuple(credentials), host, tuple(ends))


def refused_by_limit(pauses: TickPauses, error: ShipmillError) -> str | None:
    """S-155-12: the PAUSED of a tick whose GitHub call the limit refused; None for any other failure"""
    found = limit_refusal(error)
    if found is None:
        return None
    if found.spent is not None:
        return found.spent.reason()
    if pauses.host is None:
        return f"{LIMIT_HELD}GitHub's rate limit refused a call of this tick; no session starts"
    return pauses.host.refused()


def host_waits(dead: Dead | None, live: LiveNoted, ends: Iterable[End] = ()) -> bool:
    """S-157-1: an end this tick records pauses the host, so no claim is released before the first tick that
    pause lets read GitHub. ends: how the live launches ended, whose pause another end may have written before"""
    newest = dead is not None and dead.end in HOST_ENDS
    return (
        newest
        or any(end in HOST_ENDS for end in ends)
        or live.host is not None
        or any(p.cause is Preflight.NETWORK for p in live.ended)
    )


def held_by(
    pauses: TickPauses, last: Launch | None, dead: Dead | None, live: LiveNoted, retry: dt.timedelta
) -> str | None:
    """The newest launch's end noted, then why this gate starts nothing: its credential's pause, the host's, then
    the network's or the account's. None when none holds"""
    end = None if dead is None else dead.end
    if pauses.credentials is not None:
        mine = pauses.credentials.credential
        wrote = None if last is None else pauses.credentials.note(last, end)
        noted = wrote if last is not None and last.credential == mine else None
        reason = pauses.credentials.holds(live.credential(mine) if noted is None else noted, retry)
        if reason is not None:
            return reason
    if pauses.host is None:
        return None
    host = None if last is None else pauses.host.note(last, end)
    reason = pauses.host.holds(host or live.host)
    if reason is not None:
        return reason
    by_end = None
    if last is not None and (dead is not None or last.process is not None):  # an ok end has no dead one
        ran = End.OK if dead is None else dead.end
        by_end = None if ran is None else pauses.host.note_end(last, ran)
    return pauses.host.holds_end(live.ended if by_end is None else (by_end, *live.ended))
