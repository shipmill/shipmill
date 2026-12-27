"""`verify.json` in the gate's state folder: the last check of `[agents] verify` (spec 064)"""

import datetime as dt
import json
from pathlib import Path

from shipmill.domain.gate.verified import Result, Verified, VerifyEntry
from shipmill.store.gate_records import malformed, write

VERIFY = "verify.json"  # in the gate's state folder: the last check's fingerprint, time, and entries


def _entry(value: object) -> VerifyEntry:
    if not isinstance(value, dict) or set(value) != {"command", "result", "detail"}:
        raise ValueError("an entry must be exactly command, result, and detail")
    command, result, detail = value["command"], value["result"], value["detail"]
    if not isinstance(command, str) or not isinstance(result, str) or not isinstance(detail, str):
        raise ValueError("an entry's command, result, and detail must be strings")
    return VerifyEntry(command, Result(result), detail)


def save_verified(path: Path, found: Verified) -> None:
    entries = [{"command": e.command, "result": str(e.result), "detail": e.detail} for e in found.entries]
    write(
        path,
        {"fingerprint": found.fingerprint, "at": found.at.isoformat(), "entries": entries, "notified": found.notified},
    )


def load_verified(path: Path) -> Verified | None:
    """verify.json; None when there is none. Anything but exactly its record fails, naming
    the file and its fix, as the gate's other state files do"""
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict) or set(data) != {"fingerprint", "at", "entries", "notified"}:
            raise ValueError("expected exactly fingerprint, at, entries, and notified")
        fp, at, entries, notified = data["fingerprint"], data["at"], data["entries"], data["notified"]
        if not isinstance(fp, str) or not isinstance(at, str) or not isinstance(entries, list):
            raise ValueError("fingerprint and at must be strings, entries a list")
        if notified is not None and not isinstance(notified, str):
            raise ValueError("notified must be a fingerprint or null")
        moment = dt.datetime.fromisoformat(at)
        if moment.tzinfo is None:
            raise ValueError("at has no time zone")
        return Verified(fp, moment, tuple(_entry(e) for e in entries), notified)
    except ValueError as exc:  # json.JSONDecodeError is one
        raise malformed(path, exc) from None
