"""Spec 148, slice 7 (S-148-9) for github-ship-watch's scripts: no package module loads or runs them.
metrics.py and trends.py run their moved commands (spec 169, slice 12), and retro.py the retro's
(slices 13 and 14)"""

import ast
import subprocess
import sys
from pathlib import Path

import pytest

from . import source_tree

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "skills" / "github-ship-watch" / "scripts"
SRC = ROOT / "src" / "shipmill"
COMMANDS = ("metrics", "trends", "retro")  # moved to shipmill.commands: their scripts run the command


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
    it by spec_from_file_location or runs it"""
    names = {f"{stem}.py" for stem in COMMANDS}
    found = {
        str(path.relative_to(ROOT)): hits
        for path in source_tree.files()
        if path.name != "script_commands.py" and (hits := script_paths(source_tree.tree(path), names))
    }
    # a DRIFT row's fix names it for a person to run
    assert found == {"src/shipmill/commands/state_watch.py": ["SKILLS / 'github-ship-watch' / 'scripts' / 'trends.py'"]}
    # the scan finds each form a module could build the path in
    probe = (
        'A = S / "retro.py"\nB = d.joinpath("x", "metrics.py")\nC = ("w", "scripts", "trends.py")\nD = "a/retro.py"\n'
    )
    assert len(script_paths(probe, names)) == 4


@pytest.mark.parametrize("name", COMMANDS)
def test_s169_23_the_moved_scripts_hold_the_guard_and_the_command_alone(name: str, tmp_path: Path) -> None:
    """S-169-23, S-169-25: metrics.py, trends.py and retro.py run `shipmill script <name>` with their
    arguments"""
    script = SCRIPTS / f"{name}.py"
    text = script.read_text(encoding="utf-8")
    *_, check, command = ast.parse(text, filename=str(script), feature_version=(3, 10)).body
    assert len(text.splitlines()) < 40
    assert f"_shipmill_guard.check(__file__, ('script', '{name}')" in ast.unparse(check)
    assert ast.unparse(command) == f"_shipmill_guard.command(globals(), ('script', '{name}'))"
    ran = subprocess.run([sys.executable, str(script), "--help"], capture_output=True, text=True, cwd=tmp_path)
    assert ran.returncode == 0, ran.stderr
    assert ran.stdout.startswith(f"usage: shipmill script {name} ")
