"""Spec 148, S-148-9 for github-pr-triage's eight scripts: each one's logic is the package's
shipmill.scripts.<stem>; the file at its path holds the guard and the shim alone, and no module under
src/shipmill/ loads or runs it. The whole-tree check waits until every skill's slice has landed"""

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
from shipmill.merge_gate import gate_command
from shipmill.pr_plan import _gate
from shipmill.revert import _base_red

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "skills" / "github-pr-triage" / "scripts"
SRC = ROOT / "src" / "shipmill"
STEMS = ("pr_gate", "base_red", "changelog_guard", "test_proof", "landed", "failed_tests", "release_ready", "shipped")


def command(stem: str) -> str:
    return stem.replace("_", "-")


def package(stem: str) -> ModuleType:
    return importlib.import_module(f"shipmill.scripts.{stem}")


@pytest.mark.parametrize("stem", STEMS)
def test_s148_9_each_pr_triage_script_is_the_guard_and_the_shim(stem: str) -> None:
    text = (SCRIPTS / f"{stem}.py").read_text(encoding="utf-8")
    assert len(text.splitlines()) < 40
    tree = ast.parse(text, feature_version=(3, 10))
    assert not [node for node in ast.walk(tree) if isinstance(node, ast.FunctionDef | ast.ClassDef | ast.Assign)]
    *_, check, shim = tree.body
    assert f"_shipmill_guard.check(__file__, ('script', '{command(stem)}')" in ast.unparse(check)
    assert ast.unparse(shim) == f"_shipmill_guard.shim(globals(), 'shipmill.scripts.{stem}')"
    module = package(stem)
    assert Path(inspect.getfile(module)) == SRC / "scripts" / f"{stem}.py"
    assert inspect.isfunction(module.main) and module.main.__module__ == module.__name__


def strings(tree: ast.AST) -> set[str]:
    """Every string constant of a module's code, its docstrings left out"""
    docs = {
        id(node.value)
        for node in ast.walk(tree)
        if isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant) and isinstance(node.value.value, str)
    }
    return {
        node.value
        for node in ast.walk(tree)
        if isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in docs
    }


def paths_named(texts: set[str]) -> set[str]:
    """The scripts a module's strings name a path to: `.../scripts/<file>`, or the skill's folder
    beside a file's name, as skills_dir() / "github-pr-triage" / "scripts" / "<file>" builds it"""
    files = {f"{stem}.py" for stem in STEMS}
    found = {text for text in texts if any(text.endswith(f"scripts/{name}") for name in files)}
    return found | (texts & files if {"github-pr-triage", "scripts"} <= texts else set())


def test_s148_9_no_src_module_loads_or_runs_a_pr_triage_script() -> None:
    """No module names a path to one of the files, so none loads or runs it; the command table
    names each, and each command calls its module's main instead"""
    named = {
        str(path.relative_to(SRC)): found
        for path in sorted(SRC.rglob("*.py"))
        if path.name != "script_commands.py"
        and (found := paths_named(strings(ast.parse(path.read_text(encoding="utf-8")))))
    }
    assert named == {}
    assert paths_named({"github-pr-triage", "scripts", "pr_gate.py"}) == {"pr_gate.py"}  # merge_gate's, before
    assert paths_named({"x/github-pr-triage/scripts/base_red.py"}) == {"x/github-pr-triage/scripts/base_red.py"}
    for stem in STEMS:
        assert script_commands.MOVED[script_commands.SCRIPT][command(stem)] == f"shipmill.scripts.{stem}"
    assert _gate() is package("pr_gate")
    assert _base_red() is package("base_red") and _base_red().gate is package("pr_gate")


@pytest.mark.parametrize("stem", STEMS)
def test_s148_9_a_script_loaded_by_its_path_gets_the_package_modules_names(stem: str) -> None:
    name = f"shipmill_test_by_path_{stem}"
    spec = importlib.util.spec_from_file_location(name, SCRIPTS / f"{stem}.py")
    assert spec is not None and spec.loader is not None
    loaded = importlib.util.module_from_spec(spec)
    sys.modules[name] = loaded
    try:
        spec.loader.exec_module(loaded)
    finally:
        sys.modules.pop(name, None)
    module = package(stem)
    names = [n for n in vars(module) if not (n.startswith("__") and n.endswith("__"))]
    assert "main" in names
    for each in names:
        assert getattr(loaded, each) is getattr(module, each), each


@pytest.mark.parametrize("stem", STEMS)
def test_s148_9_the_command_calls_the_modules_main_loading_no_file(
    stem: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """With a skills folder holding no script, `shipmill script <name> --help` prints the script's
    own usage, its prog the file's name as when the file ran"""
    assert script_commands.run(script_commands.SCRIPT, [command(stem), "--help"], tmp_path) == 0
    assert capsys.readouterr().out.startswith(f"usage: {stem}.py ")


@pytest.mark.parametrize("stem", STEMS)
def test_s148_9_the_script_run_as_a_program_calls_the_modules_main(stem: str) -> None:
    ran = subprocess.run(
        [sys.executable, str(SCRIPTS / f"{stem}.py"), "--help"], capture_output=True, text=True, cwd=ROOT
    )
    assert (ran.returncode, ran.stderr) == (0, "")
    assert ran.stdout.startswith(f"usage: {stem}.py ")


def test_s148_9_the_merge_gates_process_runs_the_package_module(tmp_path: Path) -> None:
    """`shipmill gh pr merge` still runs the gate as its own process, with the App's env: the
    package module, which a folder named shipmill in the checkout it runs in can't shadow"""
    cmd = gate_command(7, "o/r", tmp_path, "app[bot]")
    (tmp_path / "shipmill").mkdir()
    (tmp_path / "shipmill" / "__init__.py").write_text("raise SystemExit('shadowed')\n", encoding="utf-8")
    ran = subprocess.run([*cmd[:4], "--help"], capture_output=True, text=True, cwd=tmp_path)
    assert (ran.returncode, ran.stderr) == (0, "")
    assert ran.stdout.startswith("usage: pr_gate.py ")
