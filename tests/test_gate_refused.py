"""A refused key in a tick's record, below the command: tick.json keeps it well formed, and `shipmill status` and
`shipmill factory` read that tick.json as they do any other. What `shipmill gate` does on such a config is in
test_s173_command.py: a malformed `[agents.sandbox]` key is dropped and named, and a removed one stops the tick
(S-052-10, S-175-27)"""

import json
import subprocess
from pathlib import Path

import pytest

from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.gate_records import InFlight, LastResult, TickRecord
from shipmill.domain.gate.gate_session import GateSession, ItemLine
from shipmill.host.git import Git
from shipmill.store.gate_records import TICK
from tests.test_gate_tick_report import AT, SINCE, gate_line, ticked

from .refused_keys import PLUGIN_UPDATE
from .settings_files import whole
from .tick_parts import load_tick

REPO = "romamo/demo"
SUFFIX = "; refused: [agents] plugin_update (spec 031)"
RECORDED = {
    "key": "[agents] plugin_update",
    "spec": "031",
    "off": "nothing: gate sessions load the installed plugin",
    "fix": "delete it",
}


def checkout(root: Path, config: str) -> Git:
    root.mkdir()
    subprocess.run(["git", "init", "-q", str(root)], check=True)
    git = Git(root)
    git.run("remote", "add", "origin", f"https://github.com/{REPO}.git")
    (root / ".github").mkdir()
    (root / ".github" / "shipmill.toml").write_text(whole(config), encoding="utf-8")
    return git


def test_s052_10_a_tick_json_refusal_must_be_well_formed(tmp_path: Path) -> None:
    path = tmp_path / TICK
    record = TickRecord(AT, "QUIET", "no change", None, None, refused=(PLUGIN_UPDATE,)).record()
    for bad in ({**RECORDED, "key": "plugin_update"}, {"key": "[agents] plugin_update"}, "plugin_update"):
        path.write_text(json.dumps({**record, "refused": [bad]}), encoding="utf-8")
        with pytest.raises(ShipmillError, match="malformed"):
            load_tick(path)


def test_s052_10_status_and_factory_read_a_refused_tick_as_its_decision() -> None:
    """The gate log's line ends with the suffix; the record is still the tick behind it"""
    flight = InFlight((771,), (), (), None, result=LastResult(GateSession("s5"), ItemLine("PRS_OPEN #770"), SINCE))
    reason = f"no change since 2026-10-07T09:00; {flight.line(AT)}"
    record = TickRecord(AT, "QUIET", reason, None, None, None, flight, (PLUGIN_UPDATE,))
    check = gate_line(ticked(record, f"QUIET: {reason}{SUFFIX}", exit_code="0"))
    assert check.value.startswith("quiet: in flight: 1 waits on CI (#771)")
    assert check.ok and check.fixes == ()
