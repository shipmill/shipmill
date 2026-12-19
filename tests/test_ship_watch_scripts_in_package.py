"""Spec 148, slice 7 (S-148-9) for github-ship-watch's retro.py, metrics.py and trends.py: each
one's logic is the package's shipmill.scripts.<stem>; the script holds the guard and the shim
alone, and no package module loads or runs it"""

import ast
import datetime as dt
import hashlib
import importlib
import importlib.util
import inspect
import subprocess
import sys
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from shipmill import script_commands
from shipmill.scripts import metrics as metrics_module
from shipmill.scripts import retro as retro_module

from . import source_tree

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "skills" / "github-ship-watch" / "scripts"
SRC = ROOT / "src" / "shipmill"
MOVED = ("retro", "metrics", "trends")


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
    names = {f"{stem}.py" for stem in MOVED}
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


def test_s148_9_retro_runs_metrics_as_the_package_module_and_its_key_hashes_that_file() -> None:
    """The metrics cache key (spec 112) hashes src/shipmill/scripts/metrics.py, so it changes when
    metrics' logic does, not the shim's few lines; the window runs that module"""
    source = Path(inspect.getfile(metrics_module))
    assert source == SRC / "scripts" / "metrics.py"
    assert source == retro_module.METRICS
    ran: list[list[str]] = []

    def run(cmd: list[str]) -> dict[str, Any]:
        ran.append(cmd)
        return {"start": "", "end": "", "measures": []}

    now = dt.datetime(2026, 12, 1, tzinfo=dt.UTC)
    reader = retro_module.MetricsReader("o/r", ("--bot=b",), None, now, run=run)
    window = retro_module.Window(now - dt.timedelta(days=7), now)
    assert reader.key(window)["metrics"] == hashlib.sha256(source.read_bytes()).hexdigest()
    assert reader.key(window)["metrics"] != hashlib.sha256((SCRIPTS / "metrics.py").read_bytes()).hexdigest()
    reader(window)
    assert ran[0][: len(retro_module.METRICS_COMMAND)] == list(retro_module.METRICS_COMMAND)
    assert ran[0][len(retro_module.METRICS_COMMAND) :] == [
        "o/r",
        "--since",
        "2026-11-24T00:00:00Z",
        "--until",
        "2026-12-01T00:00:00Z",
        "--json",
        "--bot=b",
    ]
    usage = subprocess.run([*retro_module.METRICS_COMMAND, "--help"], capture_output=True, text=True)
    assert usage.returncode == 0, usage.stderr
    assert usage.stdout.startswith("usage: metrics.py ")


def test_s148_9_retro_runs_metrics_where_shipmill_is_only_on_the_guards_path(tmp_path: Path) -> None:
    """Run through its skill script with shipmill not installed, retro imports the package only by
    the guard's sys.path entry, which its metrics child doesn't inherit: the child still imports
    the package the parent runs. The interpreter under the virtualenv, which has no shipmill,
    stands in for such a run"""
    base = str(Path(sys.base_prefix) / "bin" / f"python{sys.version_info.major}.{sys.version_info.minor}")
    bare = subprocess.run([base, "-P", "-c", "import shipmill"], capture_output=True, text=True, cwd=tmp_path)
    assert bare.returncode != 0 and "No module named 'shipmill'" in bare.stderr
    _, *rest = retro_module.METRICS_COMMAND
    usage = subprocess.run([base, *rest, "--help"], capture_output=True, text=True, cwd=tmp_path)
    assert usage.returncode == 0, usage.stderr
    assert usage.stdout.startswith("usage: metrics.py ")
