"""#1975: `status --summary` and `queue` read watch_state.py --open-items, whose intake read
(intake_state.py, the longest of its sections) waited for the repo view and the landing branch's
fetch. Without the goal triggers (#1866) intake_state.py fetches nothing, so it starts
beside them; only a goal id's --item read, whose goals' report runs retro.py against
origin/HEAD, still waits for the fetch. The rows are the same: the command is unchanged"""

import importlib.util
import sys
from pathlib import Path
from types import ModuleType

import pytest

ROOT = Path(__file__).resolve().parents[1]
WATCH_STATE = ROOT / "skills" / "github-ship-watch" / "scripts" / "watch_state.py"
INTAKE_STATE = ROOT / "src" / "shipmill" / "state" / "intake.py"  # intake_state.py's logic (S-148-6)


@pytest.fixture(scope="module")
def ws() -> ModuleType:
    spec = importlib.util.spec_from_file_location("watch_state_1975", WATCH_STATE)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module  # dataclasses look their module up by name
    spec.loader.exec_module(module)
    return module


def test_1975_open_items_and_a_number_start_the_intake_read_before_the_fetch(ws: ModuleType) -> None:
    assert ws.intake_after_fetch(None) is False  # --open-items: status --summary and queue
    assert ws.intake_after_fetch(12) is False  # an issue or pull request number
    assert ws.intake_after_fetch("G-3") is True  # a goal id reads the goals' report, at origin/HEAD


def test_1975_intake_state_reads_git_only_through_the_goals_report() -> None:
    """The early start holds while intake_state.py itself fetches nothing: its own git reads are
    direction_at_origin's (#2270), of origin/HEAD as the checkout's last fetch left it, through
    run_git alone; retro.py's goals' report, behind the goal triggers, reads it after the fetch"""
    text = INTAKE_STATE.read_text(encoding="utf-8")
    assert text.count('"git"') == 1 and "'git'" not in text and '"fetch"' not in text
