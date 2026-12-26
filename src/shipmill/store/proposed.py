"""proposed.json in the gate's state folder: what its last upgrade proposal and permission notice ran at"""

import json
from pathlib import Path

from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.proposed import WriteRun, WriteRuns
from shipmill.store.gate_records import write

PROPOSED = "proposed.json"  # #2503


def load(path: Path) -> WriteRuns:
    """A missing file, or one this release can't read (written by another, or damaged),
    reads as neither ran, so the next tick runs both and writes it again: a proposal is
    never lost to the file, and running one twice writes nothing new (S-047-6)"""
    if not path.is_file():
        return WriteRuns()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict) or set(data) != {"upgrades", "permissions"}:
            raise ValueError("expected exactly upgrades and permissions")
        ups, perms = data["upgrades"], data["permissions"]
        return WriteRuns(None if ups is None else WriteRun.of(ups), None if perms is None else WriteRun.of(perms))
    except ShipmillError, ValueError:  # json.JSONDecodeError is a ValueError
        return WriteRuns()


def save(path: Path, ran: WriteRuns) -> None:
    ups = None if ran.upgrades is None else ran.upgrades.record()
    perms = None if ran.permissions is None else ran.permissions.record()
    write(path, {"upgrades": ups, "permissions": perms})
