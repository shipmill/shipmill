"""The gate's snapshot.json as the patched triage read keeps it (spec 103, Part 3): read, and moved into
place, as the gate writes it.

Lifted from `state/triage.py` (spec 169, slice 8); what the file holds is `domain.items.triage_patch`'s"""

import json
from pathlib import Path
from typing import Any

from shipmill.domain.errors import ShipmillError
from shipmill.domain.items.triage_patch import Stored, stored_of
from shipmill.store.gate_records import put


def load(path: Path) -> tuple[dict[str, Any], Stored | None]:
    """snapshot.json as a JSON object (empty when it is missing or no object), and what it
    keeps of tier 6 when it keeps it all as the triage read writes it; else None, so the read
    is in full (S-103-20). Like the rest of the snapshot it is a cache: an unreadable one is
    read again, never an error"""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except OSError:  # a missing file too
        return {}, None
    except ValueError:  # UnicodeDecodeError and a JSON error are ValueErrors
        return {}, None
    if not isinstance(data, dict):
        return {}, None
    return data, stored_of(data)


def replace(path: Path, data: dict[str, Any]) -> None:
    """data written through the one state-file writer, a temporary file of its own beside path moved into place
    (D-259), so two reads writing it at once never move each other's away (#3871). One the disk refuses is a
    shipmill error naming path, which stays as it was"""
    try:
        put(path, (json.dumps(data, indent=2) + "\n").encode("utf-8"))
    except ShipmillError as exc:
        cause = exc.__cause__
        why = cause.strerror or cause if isinstance(cause, OSError) else exc
        raise ShipmillError(f"--patch can't write {path}: {why}", "make it a writable file or remove it") from None
