"""#3415: an old reader that starts a command moved to `shipmill.commands` names the reason it
refused, which the command prints as JSON on stdout and not on stderr"""

import json
import subprocess
from collections.abc import Sequence
from pathlib import Path

import pytest

from shipmill.scripts import fleet
from shipmill.state import intake, triage, watch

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


def test_3415_intake_names_why_product_show_refused(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as stopped:
        intake.uvx_direction(None, refusing)()
    assert stopped.value.code == 2
    assert f"shipmill product show failed with exit 2: {MESSAGE}; {FIX}" in capsys.readouterr().err


def test_3415_the_fleets_queue_names_why_roles_refused(tmp_path: Path) -> None:
    def runner(cmd: Sequence[str], cwd: Path | None = None) -> subprocess.CompletedProcess[str]:
        return refusing(list(cmd))

    found = fleet.queue_clone(fleet.Entry("acme/api", None), runner, tmp_path, None, "amy")
    assert found == fleet.RepoError("acme/api", "shipmill roles --flags", f"{MESSAGE}; {FIX}")


def test_3415_the_watch_names_why_window_refused(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as stopped:
        watch.window_run(tmp_path, "main", None, lambda cmd: watch.pinned_run(cmd, refusing))
    assert stopped.value.code == 2
    assert f"window --json --ref origin/main: {MESSAGE}; {FIX}" in capsys.readouterr().err
