"""Spec 148, slice 3 (S-148-5) and spec 169, slice 8 (S-169-19): triage_state.py runs `shipmill state
triage`, whose module is shipmill.commands.state_triage; the package's old callers import the
names shipmill.state.triage keeps, with no load from a file"""

import importlib.util
import inspect
import json
import re
import subprocess
import sys
from pathlib import Path
from types import ModuleType

import pytest

from shipmill import answer, asking, decision_label, pool, triage_states, walk
from shipmill.domain.items import item_rules
from shipmill.state import triage as package

from . import source_tree
from .moved_commands import ran
from .moved_commands import refusal as refused

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "skills" / "github-issue-triage" / "scripts" / "triage_state.py"
# link.py reads no triage since its --migrate went (#2960)
CALLERS = (walk, decision_label, answer, asking, pool, triage_states)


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


def test_s169_19_the_old_modules_functions_are_its_readers_own() -> None:
    """The module the old readers import: its functions are its own, the rules a domain module's"""
    for name in ("answered", "in_process", "fetch", "retro_module"):
        assert inspect.isfunction(getattr(package, name)) and getattr(package, name).__module__ == package.__name__
    for name in ("held_by", "question"):  # #3114: the rules, a model module the read imports
        assert inspect.isfunction(getattr(package, name)) and getattr(package, name).__module__ == item_rules.__name__
    assert not hasattr(package, "main")  # the command is shipmill.commands.state_triage


@pytest.mark.parametrize("register", [True, False], ids=["registered first", "never registered"])
def test_s169_19_a_script_loaded_by_its_path_holds_no_names(register: bool) -> None:
    with pytest.raises(ImportError, match="only runs `shipmill state triage`: it holds no names"):
        by_path(f"shipmill_test_triage_state_{register}", register)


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


def test_s169_19_the_script_prints_what_the_command_prints() -> None:
    done = ran("state", "triage", "--states")
    script = subprocess.run([sys.executable, str(SCRIPT), "--states"], capture_output=True, text=True, cwd=ROOT)
    assert (script.returncode, script.stdout, script.stderr) == (done.code, done.out, done.err) and done.code == 0
    assert [row["name"] for row in json.loads(done.out)["rows"]] == [r.name for r in package.STATES]


def test_s169_19_a_bad_argument_is_a_refusal_as_json() -> None:
    assert refused("state", "triage", "o/r", "--closed", "101").startswith("--closed must be 0..100")
