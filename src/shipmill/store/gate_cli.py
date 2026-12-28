"""The version the gate last ran as, `cli.json` in its state folder, for `doctor` and `status` (S-031-17)"""

import json
from pathlib import Path

from shipmill.domain.errors import ShipmillError
from shipmill.domain.release.version import Version

CLI_RECORD = "cli.json"  # the gate's own CLI version, under its state directory, for doctor and status


def save_cli(path: Path, version: Version) -> None:
    """The gate's own CLI version, for doctor and status to compare with the latest release"""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"version": str(version)}) + "\n", encoding="utf-8")


def load_cli(path: Path) -> Version | None:
    """The version the gate last ran as; None before a gate wrote one. A malformed file fails"""
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ShipmillError(f"{path} is malformed: {exc}") from None
    if not isinstance(data, dict) or set(data) != {"version"} or not isinstance(data["version"], str):
        raise ShipmillError(f'{path} is malformed: expected {{"version": "X.Y.Z"}}')
    return Version.parse(data["version"])
