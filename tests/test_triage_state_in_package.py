"""Spec 148, slice 3 (S-148-5): triage_state.py's logic is the package's shipmill.state.triage; the
script holds the guard and the shim alone, `shipmill state triage` calls the module's main in
process, and the package's callers import the module, with no load from a file"""

import ast
import importlib.util
import inspect
import json
import re
import subprocess
import sys
from pathlib import Path
from types import ModuleType

import pytest

from shipmill import answer, asking, decision_label, pool, script_commands, triage_states, walk
from shipmill.domain import item_rules
from shipmill.state import triage as package

from . import source_tree

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "skills" / "github-issue-triage" / "scripts" / "triage_state.py"
SRC = ROOT / "src" / "shipmill" / "state" / "triage.py"
# link.py reads no triage since its --migrate went (#2960)
CALLERS = (walk, decision_label, answer, asking, pool, triage_states)


def own_names(module: ModuleType) -> list[str]:
    return [name for name in vars(module) if not (name.startswith("__") and name.endswith("__"))]


def by_path(name: str, register: bool) -> ModuleType:
    """triage_state.py loaded from its path as the skill scripts load it, registered before it
    runs, or as a loader that registers nothing"""
    spec = importlib.util.spec_from_file_location(name, SCRIPT)
    assert spec is not None and spec.loader is not None
    loaded = importlib.util.module_from_spec(spec)
    if register:
        sys.modules[name] = loaded
    try:
        spec.loader.exec_module(loaded)
    finally:
        sys.modules.pop(name, None)
    return loaded


def test_s148_5_the_logic_is_in_the_package_and_the_script_is_the_guard_and_the_shim() -> None:
    assert Path(inspect.getfile(package.main)) == SRC
    for name in ("main", "print_states", "fetch", "retro_module"):
        assert inspect.isfunction(getattr(package, name)) and getattr(package, name).__module__ == package.__name__
    for name in ("held_by", "question"):  # #3114: the rules, a model module the read imports
        assert inspect.isfunction(getattr(package, name)) and getattr(package, name).__module__ == item_rules.__name__
    text = SCRIPT.read_text(encoding="utf-8")
    tree = ast.parse(text, feature_version=(3, 10))
    assert len(text.splitlines()) < 40
    assert not [node for node in ast.walk(tree) if isinstance(node, ast.FunctionDef | ast.ClassDef | ast.Assign)]
    *_, check, shim = tree.body
    assert "_shipmill_guard.check(__file__, ('state', 'triage')" in ast.unparse(check)
    assert ast.unparse(shim) == "_shipmill_guard.shim(globals(), 'shipmill.state.triage')"


@pytest.mark.parametrize("register", [True, False], ids=["registered first", "never registered"])
def test_s148_5_a_script_loaded_by_its_path_gets_the_package_modules_names_as_the_same_objects(
    register: bool,
) -> None:
    loaded = by_path(f"shipmill_test_triage_state_{register}", register)
    names = own_names(package)
    assert {"STATES", "held_by", "classify_open", "Ahead", "gh_call", "re", "dt"} <= set(names)
    for name in names:
        assert getattr(loaded, name) is getattr(package, name), name
    assert own_names(loaded) == []  # the script's own names (sys, Path, the guard) went
    assert loaded.__file__ == str(SCRIPT)  # its own dunders stay its own
    assert loaded.__doc__ == package.__doc__  # which still defines every state, as the script's did


def test_s148_5_triage_states_script_is_gone_and_the_callers_import_the_module() -> None:
    """walk.py, decision_label.py, answer.py and the others hold the imported module itself; no
    module under src/shipmill loads triage_state.py from a file"""
    assert not hasattr(triage_states, "script")
    for module in CALLERS:
        assert module.triage is package, module.__name__
    assert decision_label._triage() is package
    # the name the skill scripts load it by: a script run in this process shares the package's
    assert sys.modules["shipmill_triage_state"].STATES is package.STATES
    # a loader of it names its file as the last part of a path: `... / "triage_state.py")` or
    # `_TRIAGE = (..., "scripts", "triage_state.py")`; fleet's step name in a REPO_ERROR is no path
    loaders = [
        p.relative_to(source_tree.SRC).as_posix()
        for p in source_tree.files()
        if re.search(r'(/ |"scripts", )"triage_state\.py"\)', source_tree.source(p))
    ]
    assert loaders == []


def test_s148_5_the_command_calls_the_modules_main_loading_no_file(capsys: pytest.CaptureFixture[str]) -> None:
    """`state triage --states` still runs: it reads none"""
    assert package.main(["--states", "--json"]) == 0
    want = capsys.readouterr()
    assert script_commands.run(script_commands.STATE, ["triage", "--states", "--json"]) == 0
    assert capsys.readouterr() == want
    assert [json.loads(line)["name"] for line in want.out.splitlines()] == [r.name for r in package.STATES]


def test_s148_5_a_bad_argument_names_the_script_as_before(capsys: pytest.CaptureFixture[str]) -> None:
    assert script_commands.run(script_commands.STATE, ["triage", "o/r", "--closed", "101"]) == 2
    assert capsys.readouterr().err.startswith("usage: triage_state.py ")


def test_s148_5_run_as_a_program_the_script_prints_what_the_module_prints() -> None:
    ran = subprocess.run([sys.executable, str(SCRIPT), "--states", "--json"], capture_output=True, text=True, cwd=ROOT)
    assert ran.returncode == 0, ran.stderr
    assert [json.loads(line)["name"] for line in ran.stdout.splitlines()] == [r.name for r in package.STATES]
