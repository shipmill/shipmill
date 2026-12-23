"""Spec 148, slice 7 (S-148-9) for github-ship-watch's retro.py: its logic is the package's
shipmill.scripts.retro; the script holds the guard and the shim alone, and no package module loads
or runs it. metrics.py and trends.py run their moved commands (spec 169, slice 12)"""

import ast
import importlib
import importlib.util
import inspect
import subprocess
import sys
from pathlib import Path
from types import ModuleType

import pytest

from shipmill import script_commands

from . import source_tree

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "skills" / "github-ship-watch" / "scripts"
SRC = ROOT / "src" / "shipmill"
MOVED = ("retro",)
COMMANDS = ("metrics", "trends")  # moved to shipmill.commands: their scripts run the command


def package(stem: str) -> ModuleType:
    return importlib.import_module(f"shipmill.scripts.{stem}")


@pytest.mark.parametrize("stem", MOVED)
def test_s148_9_each_script_is_the_guard_and_the_shim_under_40_lines_on_python_3_10(stem: str) -> None:
    script = SCRIPTS / f"{stem}.py"
    text = script.read_text(encoding="utf-8")
    tree = ast.parse(text, filename=str(script), feature_version=(3, 10))
    assert len(text.splitlines()) < 40
    assert not [node for node in ast.walk(tree) if isinstance(node, ast.FunctionDef | ast.ClassDef | ast.Assign)]
    *_, check, shim = tree.body
    command = stem.replace("_", "-")
    assert f"_shipmill_guard.check(__file__, ('script', '{command}')" in ast.unparse(check)
    assert ast.unparse(shim) == f"_shipmill_guard.shim(globals(), 'shipmill.scripts.{stem}')"
    assert Path(inspect.getfile(package(stem).main)) == SRC / "scripts" / f"{stem}.py"


def named(node: ast.AST, names: set[str]) -> bool:
    return isinstance(node, ast.Constant) and node.value in names


def script_paths(source: str | ast.Module, names: set[str]) -> list[str]:
    """Each place a module builds the path of one of the named files: `<folder> / "retro.py"`,
    `.joinpath(..., "retro.py")`, a tuple of parts holding "scripts" and it, or a string ending
    `/retro.py`"""
    found: list[str] = []
    for node in ast.walk(ast.parse(source) if isinstance(source, str) else source):
        if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Div) and named(node.right, names):
            found.append(ast.unparse(node))
        elif isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "joinpath":
            found += [ast.unparse(node) for arg in node.args if named(arg, names)]
        elif isinstance(node, ast.Tuple | ast.List):
            values = {e.value for e in node.elts if isinstance(e, ast.Constant)}
            if "scripts" in values and values & names:
                found.append(ast.unparse(node))
        elif (
            isinstance(node, ast.Constant)
            and isinstance(node.value, str)
            and node.value.endswith(tuple(f"/{name}" for name in names))
        ):
            found.append(node.value)
    return found


def test_s148_9_no_package_module_loads_or_runs_the_moved_scripts() -> None:
    """No module under src/shipmill/ builds the path of one of the scripts' files, so none loads
    it by spec_from_file_location or runs it; the command table names each, and runs its module
    instead of the file"""
    names = {f"{stem}.py" for stem in (*MOVED, *COMMANDS)}
    found = {
        str(path.relative_to(ROOT)): hits
        for path in source_tree.files()
        if path.name != "script_commands.py" and (hits := script_paths(source_tree.tree(path), names))
    }
    assert found == {}
    # the scan finds each form a module could build the path in
    probe = (
        'A = S / "retro.py"\nB = d.joinpath("x", "metrics.py")\nC = ("w", "scripts", "trends.py")\nD = "a/retro.py"\n'
    )
    assert len(script_paths(probe, names)) == 4
    for stem in MOVED:
        assert script_commands.MOVED[script_commands.SCRIPT][stem] == f"shipmill.scripts.{stem}"


@pytest.mark.parametrize("stem", MOVED)
def test_s148_9_a_script_loaded_by_its_path_gets_the_package_modules_names(stem: str) -> None:
    name = f"shipmill_test_ship_watch_{stem}"
    spec = importlib.util.spec_from_file_location(name, SCRIPTS / f"{stem}.py")
    assert spec is not None and spec.loader is not None
    loaded = importlib.util.module_from_spec(spec)
    sys.modules[name] = loaded
    try:
        spec.loader.exec_module(loaded)
    finally:
        sys.modules.pop(name, None)
    target = package(stem)
    for own in [n for n in vars(target) if not (n.startswith("__") and n.endswith("__"))]:
        assert getattr(loaded, own) is getattr(target, own), own


@pytest.mark.parametrize("stem", MOVED)
def test_s148_9_the_command_and_the_script_print_the_scripts_usage(
    stem: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """`shipmill script <stem>` calls the module's main in process, reading no file of the skills
    folder (an empty one stands in), and the script run as a program calls it too: each prints
    the usage under the script's own name, as the script did"""
    assert script_commands.run(script_commands.SCRIPT, [stem, "--help"]) == 0
    assert capsys.readouterr().out.startswith(f"usage: {stem}.py ")
    ran = subprocess.run(
        [sys.executable, str(SCRIPTS / f"{stem}.py"), "--help"], capture_output=True, text=True, cwd=tmp_path
    )
    assert ran.returncode == 0, ran.stderr
    assert ran.stdout.startswith(f"usage: {stem}.py ")


@pytest.mark.parametrize("name", COMMANDS)
def test_s169_23_the_moved_scripts_hold_the_guard_and_the_command_alone(name: str, tmp_path: Path) -> None:
    """S-169-23: metrics.py and trends.py run `shipmill script <name>` with their arguments"""
    script = SCRIPTS / f"{name}.py"
    text = script.read_text(encoding="utf-8")
    *_, check, command = ast.parse(text, filename=str(script), feature_version=(3, 10)).body
    assert len(text.splitlines()) < 40
    assert f"_shipmill_guard.check(__file__, ('script', '{name}')" in ast.unparse(check)
    assert ast.unparse(command) == f"_shipmill_guard.command(globals(), ('script', '{name}'))"
    ran = subprocess.run([sys.executable, str(script), "--help"], capture_output=True, text=True, cwd=tmp_path)
    assert ran.returncode == 0, ran.stderr
    assert ran.stdout.startswith(f"usage: shipmill script {name} ")
