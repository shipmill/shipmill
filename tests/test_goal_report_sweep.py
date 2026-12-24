"""#2021, D-125: the gate's tier 4 and 6 reads never build the goal report, and intake_state.py's
--stale-report reads the last good report, stale, when its gather fails. #2488, D-165: the sweep
builds no goal report either, so no gate read passes --stale-report"""

import datetime as dt
import importlib.util
import subprocess
import sys
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from shipmill.commands.state_intake import Asked
from shipmill.commands.state_watch import GateRead
from shipmill.gate import StateRead, WatchState
from shipmill.state import intake as intake_module
from tests.test_intake_plans import BOT

from . import watch_out

WATCH_STATE = Path(__file__).resolve().parents[1] / "skills" / "github-ship-watch" / "scripts" / "watch_state.py"
UTC = dt.timezone.utc  # noqa: UP017 (the scripts' spelling)
STALE = "goal report stale: retro gather --goals failed with exit 2 (error: gh: HTTP 502); read the report kept at x"


def load(path: Path, name: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module  # dataclasses look their module up by name
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def ist() -> ModuleType:
    return intake_module


@pytest.fixture(scope="module")
def ws() -> ModuleType:
    return watch_out


def recorder(asked: list[list[str]], err: str = "") -> Any:
    def execute(cmd: list[str], cwd: Path | None, env: dict[str, str] | None) -> subprocess.CompletedProcess[str]:
        asked.append(cmd)
        return subprocess.CompletedProcess(cmd, 0, "", err)

    return execute


# -- tiers 4 and 6 read the plans without the goal triggers -------------------------------------


def test_2021_tier_4_and_6_plan_trust_reads_no_goal_report(ws: ModuleType, tmp_path: Path) -> None:
    """plan_trust, the only intake read tiers 4 and 6 make, asks for no goal trigger and no goal, so
    `script retro gather --goals` never runs in a tier's read"""
    asked: list[Asked] = []

    def read(given: Asked, *_: object) -> Any:
        asked.append(given)
        return watch_out.intake_result("")

    assert ws.plan_trust(directed(ws, tmp_path, trusted_only=True, bot_login=BOT), read) == frozenset()
    (given,) = asked
    assert given.plans and not (given.triggers or given.goals)


def directed(ws: ModuleType, root: Path, **asked: Any) -> Any:
    """A run on a checkout with docs/product.md"""
    (root / "docs").mkdir()
    (root / "docs" / "product.md").write_text("# Product\n", encoding="utf-8")
    return ws.watch(root, **asked)


def test_2488_a_sweep_reads_no_goal_trigger(ws: ModuleType, tmp_path: Path) -> None:
    """D-165: a read without the host's rows (the sweep, tiers 5 and 7) reads the plans with no goal
    trigger and no goal, so `script retro gather --goals` never runs and its report.lock is never taken;
    only the full report reads the goals whole"""
    w = directed(ws, tmp_path, bot_login=BOT)
    swept = ws.intake_asked(w, False)
    assert (swept.plans, swept.projects, swept.goals, swept.triggers) == (True, True, False, False)
    full = ws.intake_asked(w, True)  # shipmill status, goals report, the weekly retro
    assert full.goals and full.triggers


# -- the gate says it in its log ----------------------------------------------------------------


def test_2488_the_gate_passes_on_no_stale_line(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """D-165: no sweep reads a kept goal report, so the gate's log carries no stale line"""

    def read(words: list[str], env: Any, known: Any) -> GateRead:
        assert "--sweep" in words
        return GateRead([], f"other\n{STALE}\n")

    now = dt.datetime(2026, 12, 2, tzinfo=UTC)
    source = WatchState("o/r", tmp_path, StateRead(), tmp_path / "state", now, reader=read)
    assert source.sweep(None) == []  # type: ignore[arg-type]  # the sweep reads no change
    assert capsys.readouterr().err == ""
