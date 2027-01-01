"""Spec 089: the credentials' pauses every gate on the host shares, a file per credential,
`$XDG_STATE_HOME/shipmill/claude/<credential>.json`. What a pause is and when it lifts is
`domain.gate.credential_pause`'s"""

import datetime as dt
import json
from collections.abc import Callable, Mapping
from pathlib import Path

from shipmill.domain.gate.credential import Token
from shipmill.domain.gate.credential_pause import CAUSES, AuthProbe, CredentialPause, UsageProbe, holding, writes
from shipmill.domain.gate.gate_records import End
from shipmill.domain.gate.launch import Launch
from shipmill.domain.grammar import CREDENTIAL_NAME
from shipmill.domain.grammar import zoned as moment
from shipmill.store.gate_records import malformed, write
from shipmill.store.host_lock import locked
from shipmill.store.host_pauses import host_folder
from shipmill.store.session_log import SessionLog, session_resets

KEYS = frozenset({"cause", "session", "at", "resets_at", "notified", "lifted"})
CREDENTIAL_LOCK = "credential.lock"  # the flock every write of a credential's pause takes (#3871)


def pauses_dir(environ: Mapping[str, str], home: Path) -> Path:
    """`$XDG_STATE_HOME/shipmill/claude`, beside the host's own pauses"""
    return host_folder(environ, home).parent / "claude"


def pause_path(folder: Path, credential: str) -> Path:
    if CREDENTIAL_NAME.fullmatch(credential) is None:
        raise ValueError(f"a credential is login or 16 hex digits, got {credential!r}")
    return folder / f"{credential}.json"


def load_pause(folder: Path, credential: str) -> CredentialPause | None:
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
        return CredentialPause(End(data["cause"]), data["session"], moment(data["at"], "at"), resets, notified, lifted)
    except ValueError as exc:
        raise malformed(path, exc) from None


def save_pause(folder: Path, credential: str, pause: CredentialPause) -> None:
    """The credential's pause written under the folder's flock, which every gate on the host takes"""
    with locked(folder, CREDENTIAL_LOCK):
        write(pause_path(folder, credential), pause.record())


def note_pause(
    folder: Path,
    credential: str,
    session: str,
    end: End,
    resets: Callable[[], dt.datetime | None],
    ended: Callable[[], dt.datetime],
    dry_run: bool,
) -> CredentialPause | None:
    """S-089-5: a session's limit or auth end written as its credential's pause, once per session: while
    gate.json keeps naming it, a later tick finds the record, lifted or not, and writes nothing. resets,
    the newest resetsAt its log carries, is read for a limit alone, and ended is when it ended. A dry run
    writes nothing and returns the pause it would write. None when nothing is written. The record is read again
    and written under the folder's flock, so a pause another gate wrote since the first read is never lost (#3871)"""
    if not writes(load_pause(folder, credential), session, end):
        return None
    pause = CredentialPause(end, session, resets_at=resets() if end is End.LIMIT else None, at=ended())
    if dry_run:
        return pause
    with locked(folder, CREDENTIAL_LOCK):
        if not writes(load_pause(folder, credential), session, end):  # another gate wrote one meanwhile
            return None
        write(pause_path(folder, credential), pause.record())
    return pause


def lift_pause(folder: Path, credential: str, pause: CredentialPause, now: dt.datetime) -> None:
    """The pause kept, marked lifted at now, under the folder's flock, unless another gate lifted or replaced it
    since it was read (#3871)"""
    with locked(folder, CREDENTIAL_LOCK):
        if load_pause(folder, credential) != pause:
            return
        write(pause_path(folder, credential), pause.lifting(now).record())


def held_pause(
    folder: Path,
    credential: str,
    noted: CredentialPause | None,
    token: Token | None,
    auth: AuthProbe | None,
    usage: UsageProbe | None,
    retry: dt.timedelta,
    now: dt.datetime,
    dry_run: bool,
) -> str | None:
    """S-089-6: why the credential's pause holds this tick, None when none does. noted is the pause this
    tick wrote for the credential, which a dry run didn't write. One that lifts is kept, marked lifted, so
    the same end never writes it again; a dry run marks nothing"""
    found = noted if noted is not None else load_pause(folder, credential)
    if found is None or not found.holds:
        return None
    reason = holding(found, credential, token, auth, usage, retry, now)
    if reason is None and not dry_run:
        lift_pause(folder, credential, found, now)
    return reason


def noted_end(
    folder: Path, state: Path, launch: Launch | None, end: End | None, dry_run: bool
) -> CredentialPause | None:
    """Spec 089 (S-089-5): a launch's limit or auth end pauses the credential gate.json recorded it ran with,
    once per session; the newest launch's end, or a live one's (S-116-13). A launch from before spec 089
    recorded no credential, so its end pauses none. #2493: an auth end that is Claude's API 403
    writes none, since no new token lifts it: it pauses the host (noted_by_end)"""
    if end not in CAUSES or launch is None or launch.credential is None:
        return None
    if end is End.AUTH and SessionLog.of(state, launch.session).account_refused():
        return None
    log = SessionLog.of(state, launch.session)
    return note_pause(
        folder,
        launch.credential,
        launch.session,
        end,
        lambda: session_resets(state, launch.session),
        lambda: log.written(launch.at),
        dry_run,
    )
