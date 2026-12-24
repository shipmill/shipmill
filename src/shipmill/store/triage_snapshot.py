"""The gate's snapshot.json as the patched triage read keeps it (spec 103, Part 3): read, and moved into
place, as the gate writes it.

Lifted from `state/triage.py` (spec 169, slice 8); what the file holds is `domain.items.triage_patch`'s"""

import json
import os
from pathlib import Path
from typing import Any

from shipmill.domain.errors import ShipmillError
from shipmill.domain.items.triage_patch import Stored, stored_of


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
    """data written to a temporary file beside path and moved into place"""
    temp = path.with_name(f".{path.name}.patch.tmp")
    try:
        temp.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
        os.replace(temp, path)
    except OSError as exc:
        raise ShipmillError(
            f"--patch can't write {path}: {exc.strerror or exc}", "make it a writable file or remove it"
        ) from None
