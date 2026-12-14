"""#2021, D-125: the gate's tier 4 and 6 reads never build the goal report, and intake_state.py's
--stale-report reads the last good report, stale, when its gather fails. #2488, D-165: the sweep
builds no goal report either, so no gate read passes --stale-report"""

import argparse
import datetime as dt
import importlib.util
import json
import subprocess
import sys
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from shipmill.gate import StateRead, WatchState
from shipmill.state.watch import GateRead
from tests.test_intake_goal_report import gathered, goal_entry
from tests.test_intake_plans import BOT
from tests.test_intake_plans import SCRIPT as INTAKE_STATE

WATCH_STATE = Path(__file__).resolve().parents[1] / "skills" / "github-ship-watch" / "scripts" / "watch_state.py"
UTC = dt.timezone.utc  # noqa: UP017 (the scripts' spelling)
STALE = "goal report stale: retro.py gather --goals failed with exit 2 (error: gh: HTTP 502); read the report kept at x"


def load(path: Path, name: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module  # dataclasses look their module up by name
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def ist() -> ModuleType:
    return load(INTAKE_STATE, "intake_state_2021")


@pytest.fixture(scope="module")
def ws() -> ModuleType:
    return load(WATCH_STATE, "watch_state_2021")


def recorder(asked: list[list[str]], err: str = "") -> Any:
    def execute(cmd: list[str], cwd: Path | None, env: dict[str, str] | None) -> subprocess.CompletedProcess[str]:
        asked.append(cmd)
        return subprocess.CompletedProcess(cmd, 0, "", err)

    return execute


# -- tiers 4 and 6 read the plans without the goal triggers -------------------------------------


def test_2021_tier_4_and_6_plan_trust_reads_no_goal_report(ws: ModuleType, tmp_path: Path) -> None:
    """plan_trust, the only intake read tiers 4 and 6 make, runs intake_state.py with
    --no-goal-triggers, so retro.py gather --goals never runs in a tier's read"""
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "product.md").write_text("# Product\n", encoding="utf-8")
    args = argparse.Namespace(repo="o/r", trusted_only=True, tool="t", bot_login=BOT, role=[])
    asked: list[list[str]] = []
    assert ws.plan_trust(args, tmp_path, None, recorder(asked)) == frozenset()
    (cmd,) = asked
    assert "--no-goal-triggers" in cmd and "--goals" not in cmd and "--stale-report" not in cmd


def flags(ws: ModuleType, **kwargs: Any) -> list[str]:
    asked: list[list[str]] = []
    ws.intake_run("o/r", Path("."), True, None, BOT, None, recorder(asked), **kwargs)
    return asked[0]


def test_2488_a_sweep_reads_no_goal_trigger(ws: ModuleType) -> None:
    """D-165: a read without the host's rows (the sweep, tiers 5 and 7) runs intake_state.py
    with --no-goal-triggers and without --goals, so retro.py gather --goals never runs and its
    report.lock is never taken; only the full report reads the goals whole"""
    swept = flags(ws, goals=ws.report_goals(False))
    assert swept[swept.index("o/r") + 1 :][:3] == ["--plans", "--projects", "--no-goal-triggers"]
    assert "--goals" not in swept and "--stale-report" not in swept
    full = flags(ws, goals=ws.report_goals(True))  # shipmill status, goals report, the weekly retro
    assert "--goals" in full and "--no-goal-triggers" not in full and "--stale-report" not in full


def test_2488_no_watch_read_passes_stale_report(ws: ModuleType, capsys: pytest.CaptureFixture[str]) -> None:
    for goals in (ws.ALL_GOALS, ws.GOAL_PROPOSALS, ws.NO_GOALS):
        assert "--stale-report" not in flags(ws, goals=goals)
    assert not hasattr(ws, "GOAL_REPORT_KEPT")  # no sweep keeps a goal report (D-165)
    asked: list[list[str]] = []
    ws.intake_run("o/r", Path("."), True, None, BOT, None, recorder(asked, f"noise\n{STALE}\n"))
    assert capsys.readouterr().err == ""


# -- intake_state.py --stale-report keeps the last good report ----------------------------------


@pytest.fixture
def checkout(tmp_path: Path) -> Path:
    return tmp_path


def stub(path: Path, report: dict[str, Any] | None) -> Path:
    """A retro.py that prints the report, or fails as a GitHub 502 does with None"""
    body = (
        f"print({json.dumps(report)!r})\n"
        if report is not None
        else "import sys\nsys.stderr.write('error: metrics.py: gh: HTTP 502\\n')\nsys.exit(2)\n"
    )
    path.write_text(body, encoding="utf-8")
    return path


def store(checkout: Path) -> Path:
    return checkout / ".git" / "shipmill" / "goal-report.json"


def test_2021_a_failed_gather_reads_the_kept_report_and_says_it_is_stale(
    ist: ModuleType, checkout: Path, tmp_path_factory: pytest.TempPathFactory, capsys: pytest.CaptureFixture[str]
) -> None:
    scripts = tmp_path_factory.mktemp("scripts")
    good = stub(scripts / "good.py", gathered(goal_entry("G-1", "met"), goal_entry("G-2", stalled=True)))
    found = ist.retro_report("o/r", BOT, checkout, good, stale=store(checkout))()
    kept = json.loads(store(checkout).read_text(encoding="utf-8"))
    assert set(kept) == {"repo", "at", "report"} and kept["repo"] == "o/r"

    failed = stub(scripts / "failed.py", None)
    assert ist.retro_report("o/r", BOT, checkout, failed, stale=store(checkout))() == found
    err = capsys.readouterr().err
    assert err.startswith(
        "goal report stale: retro.py gather --goals failed with exit 2 (error: metrics.py: gh: HTTP 502)"
    )
    assert "read the report kept at " in err


def test_2021_without_stale_report_a_failed_gather_still_exits_2_and_keeps_nothing(
    ist: ModuleType, checkout: Path, tmp_path_factory: pytest.TempPathFactory
) -> None:
    scripts = tmp_path_factory.mktemp("scripts")
    ist.retro_report("o/r", BOT, checkout, stub(scripts / "good.py", gathered(goal_entry("G-1"))))()
    assert not store(checkout).exists()
    ist.retro_report(
        "o/r", BOT, checkout, stub(scripts / "good.py", gathered(goal_entry("G-1"))), stale=store(checkout)
    )()
    with pytest.raises(SystemExit) as caught:  # S-028-19, S-110-2 hold outside the sweep
        ist.retro_report("o/r", BOT, checkout, stub(scripts / "failed.py", None))()
    assert caught.value.code == 2


@pytest.mark.parametrize(
    ("repo", "age"),
    [
        (None, None),  # nothing kept yet
        ("o/other", dt.timedelta(hours=1)),  # another repo's
        ("o/r", dt.timedelta(days=8)),  # older than a week
        ("o/r", -dt.timedelta(hours=2)),  # ahead of now
        ("o/r", None),  # a time that isn't one
    ],
)
def test_2021_a_kept_report_that_cant_serve_exits_2(
    ist: ModuleType, checkout: Path, tmp_path_factory: pytest.TempPathFactory, repo: str | None, age: Any
) -> None:
    if repo is not None:
        store(checkout).parent.mkdir(parents=True)
        at = "yesterday" if age is None else (dt.datetime.now(UTC) - age).isoformat()
        record = {"repo": repo, "at": at, "report": gathered(goal_entry("G-1"))}
        store(checkout).write_text(json.dumps(record), encoding="utf-8")
    failed = stub(tmp_path_factory.mktemp("scripts") / "failed.py", None)
    with pytest.raises(SystemExit) as caught:
        ist.retro_report("o/r", BOT, checkout, failed, stale=store(checkout))()
    assert caught.value.code == 2


@pytest.mark.parametrize("extra", [["--projects"], ["--plans", "--no-goal-triggers"]])
def test_2021_stale_report_goes_with_plans_and_the_goal_triggers(extra: list[str]) -> None:
    cmd = [sys.executable, str(INTAKE_STATE), "o/r", *extra, "--stale-report", "kept.json"]
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    assert proc.returncode == 2 and "--stale-report goes with --plans" in proc.stderr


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


def test_2021_a_report_that_cant_be_kept_exits_2(
    ist: ModuleType, tmp_path: Path, tmp_path_factory: pytest.TempPathFactory
) -> None:
    """Never a traceback's exit 1, which watch_state.py reads as "needs action" with no rows"""
    (tmp_path / "file").write_text("", encoding="utf-8")
    good = stub(tmp_path_factory.mktemp("scripts") / "good.py", gathered(goal_entry("G-1")))
    with pytest.raises(SystemExit) as caught:
        ist.retro_report("o/r", BOT, tmp_path, good, stale=tmp_path / "file" / "goal-report.json")()
    assert caught.value.code == 2
