"""S-052-10: a gate tick on a config that sets a refused key runs as it would without the key,
its decision line ends with the refusal, and tick.json records it; the tick is never an ERROR
tick, and `shipmill status` and `shipmill factory` read its tick.json as they do any other.
The refusals come from the config the tick reads: a tick that reads no config (RUNNING, HELD)
names none and still reads none"""

import json
import subprocess
from pathlib import Path

import pytest

from shipmill.domain.gate.gate_records import InFlight, LastResult, TickRecord
from shipmill.domain.gate.gate_session import GateSession, ItemLine
from shipmill.errors import ReleaseError
from shipmill.host.git import Git
from shipmill.refused import PLUGIN_UPDATE
from shipmill.store.gate_records import TICK
from tests.test_gate_tick_report import AT, SINCE, gate_line, ticked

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
    (root / ".github" / "shipmill.toml").write_text(config, encoding="utf-8")
    return git


def test_s052_10_a_tick_json_refusal_must_be_well_formed(tmp_path: Path) -> None:
    path = tmp_path / TICK
    record = TickRecord(AT, "QUIET", "no change", None, None, refused=(PLUGIN_UPDATE,)).record()
    for bad in ({**RECORDED, "key": "plugin_update"}, {"key": "[agents] plugin_update"}, "plugin_update"):
        path.write_text(json.dumps({**record, "refused": [bad]}), encoding="utf-8")
        with pytest.raises(ReleaseError, match="malformed"):
            load_tick(path)


def test_s052_10_status_and_factory_read_a_refused_tick_as_its_decision() -> None:
    """The gate log's line ends with the suffix; the record is still the tick behind it"""
    flight = InFlight((771,), (), (), None, result=LastResult(GateSession("s5"), ItemLine("PRS_OPEN #770"), SINCE))
    reason = f"no change since 2026-10-07T09:00; {flight.line(AT)}"
    record = TickRecord(AT, "QUIET", reason, None, None, None, flight, (PLUGIN_UPDATE,))
    check = gate_line(ticked(record, f"QUIET: {reason}{SUFFIX}", exit_code="0"))
    assert check.value.startswith("quiet: in flight: 1 waits on CI (#771)")
    assert check.ok and check.fixes == ()
