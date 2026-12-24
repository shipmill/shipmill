"""Spec 148, slice 4 (S-148-6): intake_state.py's logic is the package's shipmill.state.intake, and
plans.py runs `script plans` (spec 169); intake_state.py holds the guard and the shim alone, a script
that loads it by its path gets the package module's names as the same objects, and answer.py and cli.py
reach intake by importing the package and running it in process, with no load from a file and no
child process for it"""

import ast
import importlib.util
import inspect
import json
import os
import subprocess
import sys
from pathlib import Path
from types import ModuleType

import pytest

from shipmill import answer, cli, script_commands
from shipmill.domain.items import goal_plan
from shipmill.scripts import plans as plans_package
from shipmill.state import intake as intake_package

from .test_intake_plans import plan
from .test_intake_projects import head
from .test_intake_reads_parallel import BOT, FAKE_GH, FAKE_UVX, FLAGS, SERIAL_TEXT, direction
from .test_intake_state import issue, opportunity

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "skills" / "product-intake" / "scripts"
MOVES = [
    (SCRIPTS / "intake_state.py", intake_package, ("state", "intake"), "shipmill.state.intake"),
]
IDS = ["intake_state.py"]


def own_names(module: ModuleType) -> list[str]:
    return [name for name in vars(module) if not (name.startswith("__") and name.endswith("__"))]


def by_path(script: Path, name: str) -> ModuleType:
    """The script loaded from its path as a skill script or a test loads it"""
    spec = importlib.util.spec_from_file_location(name, script)
    assert spec is not None and spec.loader is not None
    loaded = importlib.util.module_from_spec(spec)
    sys.modules[name] = loaded
    try:
        spec.loader.exec_module(loaded)
    finally:
        sys.modules.pop(name, None)
    return loaded


@pytest.mark.parametrize(("script", "package", "command", "module"), MOVES, ids=IDS)
def test_s148_6_the_logic_is_in_the_package_and_the_script_is_the_guard_and_the_shim(
    script: Path, package: ModuleType, command: tuple[str, str], module: str
) -> None:
    assert Path(inspect.getfile(package.main)).is_relative_to(ROOT / "src" / "shipmill")
    assert package.__name__ == module
    text = script.read_text(encoding="utf-8")
    tree = ast.parse(text, feature_version=(3, 10))
    assert len(text.splitlines()) < 40
    assert not [node for node in ast.walk(tree) if isinstance(node, ast.FunctionDef | ast.ClassDef | ast.Assign)]
    *_, check, shim = tree.body
    assert f"_shipmill_guard.check(__file__, {command!r}" in ast.unparse(check)
    assert ast.unparse(shim) == f"_shipmill_guard.shim(globals(), {module!r})"


@pytest.mark.parametrize(("script", "package", "command", "module"), MOVES, ids=IDS)
def test_s148_6_a_script_loaded_by_its_path_gets_the_package_modules_names_as_the_same_objects(
    script: Path, package: ModuleType, command: tuple[str, str], module: str
) -> None:
    loaded = by_path(script, f"shipmill_test_{script.stem}_by_path")
    names = own_names(package)
    assert {"main", "fail"} <= set(names) and [name for name in names if name.startswith("_")]
    for name in names:
        assert getattr(loaded, name) is getattr(package, name), name
    assert own_names(loaded) == []
    assert loaded.__file__ == str(script)


def test_s148_6_intake_uses_the_package_plans_and_gh_call() -> None:
    assert intake_package.load_plans() is plans_package
    assert sys.modules["shipmill_plans"] is plans_package
    assert vars(intake_package)["PLANS"] is plans_package


def test_s148_6_answer_imports_the_package_module_and_loads_no_file() -> None:
    assert answer._intake() is intake_package
    source = Path(inspect.getfile(answer)).read_text(encoding="utf-8")
    assert "spec_from_file_location" not in source and 'intake_state.py")' not in source


def fakes(tmp_path: Path) -> tuple[Path, Path, dict[str, str]]:
    """A checkout, and a gh and a uvx that answer as test_intake_reads_parallel's do and record
    the folder and the parent process each ran in, found only on the environment's PATH"""
    checkout = tmp_path / "checkout"
    checkout.mkdir()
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
    (folder / "direction.json").write_text(direction("G-1"), encoding="utf-8")
    record = (
        "import os, json\n"
        "from pathlib import Path as _Path\n"
        "with (_Path(__file__).parent / 'ran.log').open('a') as _log:\n"
        "    _log.write(json.dumps([os.getcwd(), os.getppid(), os.environ.get('READ_TOKEN')]) + '\\n')\n"
    )
    for name, body in (("gh", FAKE_GH), ("uvx", FAKE_UVX)):
        (folder / name).write_text(f"#!{sys.executable}\n{record}{body}", encoding="utf-8")
        (folder / name).chmod(0o755)
    # spec 155: the reads' gh calls record in the test's own host state
    env = {
        "PATH": f"{folder}:/usr/bin:/bin",
        "READ_TOKEN": "the tick's",
        "XDG_STATE_HOME": str(tmp_path / "host-state"),
    }
    return checkout, folder, env


def test_s148_6_cli_runs_intake_in_process_as_the_script_ran(tmp_path: Path) -> None:
    """`product plans`' read (cli._run_read, which _PersonReads runs with the read token's
    environment): the script's command runs in this process, its children in the checkout with
    that environment, and prints and exits as the script's own process did"""
    checkout, folder, env = fakes(tmp_path)
    args = ["o/r", "--bot-login", BOT, *FLAGS]
    script = [sys.executable, str(SCRIPTS / "intake_state.py"), *args]
    assert cli._runs_intake(script)
    alone = subprocess.run(script, cwd=checkout, env=env, capture_output=True, text=True, check=False)
    assert (alone.returncode, alone.stdout) == (1, SERIAL_TEXT), alone.stderr
    (folder / "ran.log").unlink()
    environ, argv, cwd = dict(os.environ), list(sys.argv), os.getcwd()
    proc = cli._run_read(script, checkout, env)
    assert (proc.returncode, proc.stdout, proc.stderr) == (alone.returncode, alone.stdout, alone.stderr)
    ran = [json.loads(line) for line in (folder / "ran.log").read_text(encoding="utf-8").splitlines()]
    assert ran and all(row == [str(checkout.resolve()), os.getpid(), "the tick's"] for row in ran), ran
    assert (dict(os.environ), sys.argv, os.getcwd()) == (environ, argv, cwd)
    assert intake_package.Place() == intake_package.PLACE  # no run's place outlives it


def test_s148_6_the_moves_projects_read_runs_intake_in_process_in_the_checkout(tmp_path: Path) -> None:
    """_MoveHub.projects' default runner: a config intake refuses is the checkout's, named by the
    path the in-process run read it at, and the current directory is left as it was"""
    (tmp_path / ".github").mkdir()
    (tmp_path / ".github" / "shipmill.toml").write_text('[autonomy]\nintake = "act"\n', encoding="utf-8")
    script = [sys.executable, str(SCRIPTS / "intake_state.py"), "o/r", "--projects", "--json"]
    cwd = os.getcwd()
    proc = cli._intake_runner(None)(script, tmp_path)
    assert proc.returncode == 2
    assert proc.stderr == (
        f"error: {tmp_path / '.github' / 'shipmill.toml'}: [autonomy] intake is observe or propose: "
        "only the maintainer accepts an opportunity\n"
    )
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
    """`domain.items.goal_plan` is the one reader of a goal's plan: what intake takes from
    `scripts/plans.py` until slice 15 is that reader and the trust read, imported back"""
    assert plans_package.parse is goal_plan.read
    source = Path(inspect.getfile(plans_package)).read_text(encoding="utf-8")
    assert not [n for n in ast.walk(ast.parse(source)) if isinstance(n, ast.FunctionDef | ast.ClassDef)]


def test_s148_6_the_command_calls_the_modules_main_loading_no_file(capsys: pytest.CaptureFixture[str]) -> None:
    """The command still runs, its usage the
    script's"""
    assert script_commands.run("state", ["intake", "--help"]) == 0
    assert capsys.readouterr().out.startswith("usage: intake_state.py ")
