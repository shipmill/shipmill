"""Spec 169, slice 15 (S-169-26): intake_state.py runs `shipmill state intake`, whose module is
shipmill.commands.state_intake; answer.py and cli.py reach shipmill.state.intake, the names and the
JSON lines its old readers keep, by importing the package, with no load from a file and no child
process for it. plans.py runs `script plans` (S-169-27)"""

import ast
import importlib.util
import inspect
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from shipmill import answer, cli
from shipmill.domain.items import goal_plan, plan_rows
from shipmill.state import intake as intake_package

from .conftest import at_origin_head, inited_checkout
from .intake_out import intake_run
from .test_intake_plans import plan
from .test_intake_projects import head
from .test_intake_reads_parallel import BOT, FAKE_GH, FLAGS, SERIAL_JSON, direction
from .test_intake_state import issue, opportunity

pytestmark = pytest.mark.usefixtures("tmp_checkout")  # the command reads its checkout's settings (#3489)

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "skills" / "product-intake" / "scripts"
INTAKE_STATE = SCRIPTS / "intake_state.py"


def test_s169_26_intake_state_py_holds_the_guard_and_the_command_alone(tmp_path: Path) -> None:
    text = INTAKE_STATE.read_text(encoding="utf-8")
    *_, check, command = ast.parse(text, feature_version=(3, 10)).body
    assert len(text.splitlines()) < 40
    assert "_shipmill_guard.check(__file__, ('state', 'intake')" in ast.unparse(check)
    assert ast.unparse(command) == "_shipmill_guard.command(globals(), ('state', 'intake'))"
    ran = subprocess.run([sys.executable, str(INTAKE_STATE), "--help"], capture_output=True, text=True, cwd=tmp_path)
    assert ran.returncode == 0, ran.stderr
    assert ran.stdout.startswith("usage: shipmill state intake ")


def test_s169_26_a_script_loaded_by_its_path_holds_no_names() -> None:
    spec = importlib.util.spec_from_file_location("shipmill_test_intake_state_by_path", INTAKE_STATE)
    assert spec is not None and spec.loader is not None
    with pytest.raises(ImportError, match="only runs `shipmill state intake`: it holds no names"):
        spec.loader.exec_module(importlib.util.module_from_spec(spec))


def test_s169_26_the_module_the_old_readers_import_runs_no_command_of_its_own() -> None:
    assert not hasattr(intake_package, "main")


def test_s148_6_answer_imports_the_package_module_and_loads_no_file() -> None:
    assert answer._intake() is intake_package
    source = Path(inspect.getfile(answer)).read_text(encoding="utf-8")
    assert "spec_from_file_location" not in source and 'intake_state.py")' not in source


def fakes(tmp_path: Path) -> tuple[Path, Path, dict[str, str]]:
    """A checkout, and a gh that answers as test_intake_reads_parallel's does and records
    the folder and the parent process it ran in, found only on the environment's PATH"""
    checkout = tmp_path / "checkout"
    inited_checkout(checkout)
    (checkout / "docs").mkdir(parents=True)
    (checkout / "docs" / "product.md").write_text(direction("G-1"), encoding="utf-8")
    folder = tmp_path / "bin"
    folder.mkdir()
    data = {
        "opened": [issue(1), issue(2), issue(3)],
        "opportunities": [
            opportunity(10, "- #1"),
            opportunity(11, "- #2", labels=("planned",)),
            opportunity(12, "- #3", "Not now.", state="CLOSED", reason="NOT_PLANNED", closed_at="2026-11-20T10:00:00Z"),
        ],
        "accepted": [{"number": 11, "timelineItems": {"nodes": []}, "parent": None}],
        "plans": [plan(20, "G-1")],
        "heads": [head(7)],
        "fail": {},
        "delay": 0.0,
    }
    (folder / "gh.json").write_text(json.dumps(data), encoding="utf-8")
    record = (
        "import os, json\n"
        "from pathlib import Path as _Path\n"
        "with (_Path(__file__).parent / 'ran.log').open('a') as _log:\n"
        "    _log.write(json.dumps([os.getcwd(), os.getppid(), os.environ.get('READ_TOKEN')]) + '\\n')\n"
    )
    (folder / "gh").write_text(f"#!{sys.executable}\n{record}{FAKE_GH}", encoding="utf-8")
    (folder / "gh").chmod(0o755)
    # spec 155: the reads' gh calls record in the test's own host state
    env = {
        "PATH": f"{folder}:/usr/bin:/bin",
        "READ_TOKEN": "the tick's",
        "XDG_STATE_HOME": str(tmp_path / "host-state"),
    }
    return checkout, folder, env


def test_s169_26_the_old_readers_run_reads_as_the_scripts_process_did(tmp_path: Path) -> None:
    """state.intake.in_process: no child for the read, its gh a child of this process in the checkout,
    with the placed environment, and the answer the script's own process gave"""
    checkout, folder, env = fakes(tmp_path)
    args = ["o/r", "--bot-login", BOT, *FLAGS]
    script = [sys.executable, str(INTAKE_STATE), *args]
    alone = subprocess.run(script, cwd=checkout, env=env, capture_output=True, text=True, check=False)
    assert alone.returncode == 1, alone.stderr
    (folder / "ran.log").unlink()
    environ, argv, cwd = dict(os.environ), list(sys.argv), os.getcwd()
    proc = intake_run(checkout, env, *args)
    assert (proc.returncode, proc.stdout, proc.stderr) == (1, SERIAL_JSON, "")
    assert intake_package.answered(alone).stdout == SERIAL_JSON
    ran = [json.loads(line) for line in (folder / "ran.log").read_text(encoding="utf-8").splitlines()]
    assert ran and all(row[1:] == [os.getpid(), "the tick's"] for row in ran), ran
    assert (dict(os.environ), sys.argv, os.getcwd()) == (environ, argv, cwd)


def test_s148_6_the_moves_projects_read_runs_intake_in_process_in_the_checkout(tmp_path: Path) -> None:
    """_MoveHub.projects' default runner: a config intake refuses is the checkout's, and the current
    directory is left as it was"""
    (tmp_path / ".github").mkdir()
    config = 'name = "demo"\nmode = "off"\n[autonomy]\nintake = "act"\n'
    (tmp_path / ".github" / "shipmill.toml").write_text(config, encoding="utf-8")
    at_origin_head(tmp_path)
    cwd = os.getcwd()
    proc = cli._intake_runner(None)(["o/r", "--projects", "--json"], tmp_path)
    assert proc.returncode == 2 and proc.stdout == ""
    assert "only the maintainer accepts an opportunity" in proc.stderr
    assert os.getcwd() == cwd


def test_s169_27_plans_py_holds_the_guard_and_the_command_alone(tmp_path: Path) -> None:
    script = SCRIPTS / "plans.py"
    text = script.read_text(encoding="utf-8")
    *_, check, command = ast.parse(text, feature_version=(3, 10)).body
    assert len(text.splitlines()) < 40
    assert "_shipmill_guard.check(__file__, ('script', 'plans')" in ast.unparse(check)
    assert ast.unparse(command) == "_shipmill_guard.command(globals(), ('script', 'plans'))"
    ran = subprocess.run([sys.executable, str(script), "--help"], capture_output=True, text=True, cwd=tmp_path)
    assert ran.returncode == 0, ran.stderr
    assert ran.stdout.startswith("usage: shipmill script plans ")


def test_s169_27_the_old_module_holds_no_plan_reader_of_its_own() -> None:
    """`domain.items.goal_plan` is the one reader of a goal's plan: `scripts/plans.py`, which held it
    until intake's rules moved (slice 15), is gone, and intake's rules read plans through it"""
    assert importlib.util.find_spec("shipmill.scripts.plans") is None
    assert vars(plan_rows)["goal_plan"] is goal_plan and not hasattr(intake_package, "PLANS")
