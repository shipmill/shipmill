"""Spec 115 (S-115-9): the host's pause journal, `pauses.jsonl`, and the folder that holds it"""

import fcntl
from collections.abc import Mapping
from pathlib import Path

from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.bucket import Bucket
from shipmill.domain.gate.host_pauses import PauseLine
from shipmill.store.gate_records import append, journal_moment, lines_of, malformed_line, prune_journal

PAUSES = "pauses.jsonl"  # the host's pauses, a start and a lift line each (S-115-9)
PAUSES_LOCK = "pauses.lock"  # the flock every write of the pause journal takes (S-115-9)
PAUSE_KEYS = ("at", "event", "cause", "bucket", "reason")


def host_folder(environ: Mapping[str, str], home: Path) -> Path:
    """The host's state folder, `$XDG_STATE_HOME/shipmill/host`, `~/.local/state` when the variable is
    unset or empty; a relative one is refused, as the XDG spec says."""
    base = environ.get("XDG_STATE_HOME", "")
    folder = Path(base) if base else home / ".local" / "state"
    if not folder.is_absolute():
        raise ShipmillError(
            f"XDG_STATE_HOME must be an absolute path, got {base!r}", "unset XDG_STATE_HOME, or make it absolute"
        )
    return folder / "shipmill" / "host"


def load_pauses(path: Path) -> list[PauseLine]:
    """pauses.jsonl, in the order it was written; a line of another shape fails, naming it"""
    found = []
    for number, data in lines_of(path):
        try:
            if set(data) != set(PAUSE_KEYS):
                raise ValueError(f"expected exactly {', '.join(PAUSE_KEYS)}")
            event, cause, bucket, reason = data["event"], data["cause"], data["bucket"], data["reason"]
            if not isinstance(event, str) or not isinstance(cause, str) or not isinstance(reason, str):
                raise ValueError("event, cause, and reason must be strings")
            if bucket is not None and not isinstance(bucket, str):
                raise ValueError("bucket must be a string or null")
            try:
                named = None if bucket is None else Bucket(bucket)
            except ShipmillError as exc:
                raise ValueError(str(exc)) from None
            line = PauseLine(journal_moment(data["at"], "at"), event, cause, named, reason)
        except ValueError as exc:
            raise malformed_line(path, number, str(exc)) from None
        found.append(line)
    return found


def journal_line(folder: Path, line: PauseLine) -> None:
    """S-115-9: one line appended to `host/pauses.jsonl`, then the lines older than RETENTION
    dropped, both under an exclusive flock on `host/pauses.lock`, so the gates of one host never
    lose a line to another's prune. It keeps the cause, the bucket's name, and the reason, never a
    token"""
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / PAUSES
    with (folder / PAUSES_LOCK).open("a", encoding="utf-8") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        append(path, line.record())
        prune_journal(path, "at", line.at)
