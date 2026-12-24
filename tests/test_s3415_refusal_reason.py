"""#3415: an old reader that starts a command moved to `shipmill.commands` names the reason it
refused, which the command prints as JSON on stdout and not on stderr"""

import json
import subprocess
from collections.abc import Sequence
from pathlib import Path

import pytest

from shipmill.state import triage

from . import fleet_out
from . import watch_out as watch

MESSAGE = ".github/shipmill.toml [agents]: unknown keys ['notify']"
FIX = "take notify out of .github/shipmill.toml [agents]"


def refusing(cmd: list[str]) -> subprocess.CompletedProcess[str]:
    """A moved command's run that refuses, as `commands.entry` prints it"""
    refusals = [{"code": "BAD_ARGUMENTS", "rule": None, "message": MESSAGE, "fix": FIX}]
    said = json.dumps({"ok": False, "command": "roles", "refusals": refusals})
    return subprocess.CompletedProcess(cmd, 2, said + "\n", "")


def test_3415_triage_names_why_product_show_refused(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as stopped:
        triage.product_show(refusing)()
    assert stopped.value.code == 2
    assert f"shipmill product show failed with exit 2: {MESSAGE}; {FIX}" in capsys.readouterr().err


def test_3415_the_fleets_queue_names_why_roles_refused(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    def runner(cmd: Sequence[str], cwd: Path | None = None) -> subprocess.CompletedProcess[str]:
        cloned = subprocess.CompletedProcess(list(cmd), 0, "", "")
        return cloned if cmd[0] == "gh" else refusing(list(cmd))

    path = tmp_path / "fleet.toml"
    path.write_text('[[repos]]\nrepo = "acme/api"\n', encoding="utf-8")
    assert fleet_out.main(["queue", "--fleet", str(path), "--login", "amy"], runner) == 2
    assert f"acme/api REPO_ERROR shipmill roles --flags: {MESSAGE}; {FIX}" in capsys.readouterr().out


def test_3415_the_watch_names_why_a_pinned_command_refused(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(watch.Refused) as stopped:
        watch.pinned_run(["uvx", "shipmill==1.2.3", "product", "check"], refusing)
    assert f"product check: {MESSAGE}; {FIX}" in str(stopped.value)
