"""Spec 048: a failing tick exits 2, and every real tick leaves its decision or its error, its
fix, and its run of failing ticks in tick.json before the prune (#816)"""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from shipmill.domain.gate.credential import CredentialKind as Kind
from shipmill.domain.gate.gate_records import ERROR, Action, Failing, TickRecord
from shipmill.forge.auth_preflight import GitHubAuth
from shipmill.host.git import Git, state_dir
from shipmill.reconcile.recording import DRY_RUN_FIX
from shipmill.store.gate_records import TICK, save_tick

from .gate_wiring import exit_of
from .test_gate import NOW, checkout
from .tick_parts import Decision, decision_fix, load_tick

__all__ = ["checkout"]  # the fixture, imported for the tests below


def written(git: Git) -> dict[str, object]:
    found = json.loads((state_dir(git) / TICK).read_text(encoding="utf-8"))
    assert isinstance(found, dict)
    return found


@pytest.mark.parametrize(
    ("decision", "code"),
    [
        (Decision(Action.CLAUDE_AUTH, "r", (), credential=Kind.LOGIN), 2),
        (Decision(Action.CLAUDE_AUTH, "r", (), credential=Kind.TOKEN_FILE), 2),
        (Decision(Action.GITHUB_AUTH, "r", ()), 2),
        (Decision(Action.PLUGIN_MISSING, "r", ()), 2),
        *[
            (Decision(action, "r", ()), 0)
            for action in Action
            if action not in (Action.CLAUDE_AUTH, Action.GITHUB_AUTH, Action.PLUGIN_MISSING)
        ],
    ],
    ids=lambda value: value.action.value + "-" + value.credential.value if isinstance(value, Decision) else str(value),
)
def test_s048_6_a_failing_decision_exits_2_and_every_other_one_0(decision: Decision, code: int) -> None:
    """PYPI_WAIT and STALLED among the 0s: the first clears itself, the gate cleared the second"""
    assert exit_of(decision) == code


def test_s048_6_a_tick_a_release_error_ends_exits_2(checkout: Git, tmp_path: Path) -> None:
    """The CLI end to end: the checkout's origin is another repo, so the tick ends on its error"""
    env = {**os.environ, "HOME": str(tmp_path / "home")}
    command = [sys.executable, "-c", "from shipmill.commands.entry import run; run()", "--repo", str(checkout.root)]
    done = subprocess.run([*command, "gate", "romamo/other"], capture_output=True, text=True, env=env)
    assert done.returncode == 2
    assert done.stderr.startswith(f"shipmill: {checkout.root}'s origin is https://github.com/romamo/demo.git")
    assert written(checkout)["fix"] == "run the gate in a checkout of romamo/other"


def test_s048_8_tick_json_round_trips() -> None:
    record = TickRecord(NOW, "GITHUB_AUTH", "r", "f", Failing(NOW, 3))
    with pytest.raises(ValueError, match="positive"):
        Failing(NOW, 0)
    with pytest.raises(ValueError, match="action"):
        TickRecord(NOW, "NOPE", "r", None, None)
    assert record.record()["failing"] == {"since": NOW.isoformat(), "count": 3}


def test_s048_8_load_tick_reads_what_save_tick_wrote(tmp_path: Path) -> None:
    path = tmp_path / TICK
    assert load_tick(path) is None
    record = TickRecord(NOW, ERROR, "boom", DRY_RUN_FIX, Failing(NOW, 2))
    save_tick(path, record)
    assert load_tick(path) == record


def test_s048_7_a_github_auth_decision_records_its_fix() -> None:
    """decision_fix reads the decision's own preflight"""
    failed = GitHubAuth("amy can't reach romamo/demo: HTTP 404", "gh auth login")
    assert decision_fix(Decision(Action.GITHUB_AUTH, failed.reason(), (), github=failed)) == "gh auth login"
    assert decision_fix(Decision(Action.QUIET, "nothing needs an agent", ())) is None
