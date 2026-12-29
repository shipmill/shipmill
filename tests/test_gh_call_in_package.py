"""Spec 148, slice 2 (S-148-4): gh_call.py's logic is the package's shipmill.scripts.gh_call; the
script holds the guard and the shim alone, and a script that loads it by its path gets the package
module's names as the same objects, private ones included, and sees a rebinding of them"""

import ast
import importlib.util
import inspect
import json
import subprocess
import sys
from pathlib import Path
from types import ModuleType

import pytest

from shipmill import gh_call as bridge
from shipmill import script_commands
from shipmill.forge import gh_call
from shipmill.scripts import gh_call as package

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "skills" / "github-ship-watch" / "scripts" / "gh_call.py"
SRC = ROOT / "src" / "shipmill" / "forge" / "gh_call.py"  # shipmill.scripts.gh_call is it (spec 166, F-6)


def own_names(module: ModuleType) -> list[str]:
    return [name for name in vars(module) if not (name.startswith("__") and name.endswith("__"))]


def by_path(name: str, register: bool) -> ModuleType:
    """gh_call.py loaded from its path as the skill scripts load it, registered before it runs, or
    as a loader that registers nothing"""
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


def test_s148_4_the_logic_is_in_the_package_and_the_script_is_the_guard_and_the_shim() -> None:
    assert Path(inspect.getfile(gh_call.run)) == SRC
    for name in ("run", "spawn", "gh_read", "includes", "limit_wait", "transient", "split_response", "main"):
        assert inspect.isfunction(getattr(package, name)) and getattr(package, name).__module__ == package.__name__
    text = SCRIPT.read_text(encoding="utf-8")
    tree = ast.parse(text, feature_version=(3, 10))
    assert len(text.splitlines()) < 40
    assert not [node for node in ast.walk(tree) if isinstance(node, ast.FunctionDef | ast.ClassDef | ast.Assign)]
    *_, check, shim = tree.body
    assert "_shipmill_guard.check(__file__, ('script', 'gh-call')" in ast.unparse(check)
    assert ast.unparse(shim) == "_shipmill_guard.shim(globals(), 'shipmill.scripts.gh_call')"


@pytest.mark.parametrize("register", [True, False], ids=["registered first", "never registered"])
def test_s148_4_a_script_loaded_by_its_path_gets_the_package_modules_names_as_the_same_objects(
    register: bool,
) -> None:
    loaded = by_path(f"shipmill_test_gh_call_{register}", register)
    names = own_names(package)
    assert {"run", "GH_PAUSE", "GH_TRANSIENT", "Response", "Execute", "subprocess"} <= set(names)
    for name in names:
        assert getattr(loaded, name) is getattr(package, name), name
    assert own_names(loaded) == []  # the script's own names (sys, Path, the guard) went
    assert set(names) <= set(dir(loaded))
    assert loaded.__file__ == str(SCRIPT)  # its own dunders stay its own


def child(code: str) -> object:
    """What a fresh interpreter prints as JSON on running code"""
    ran = subprocess.run([sys.executable, "-c", code, str(SCRIPT)], capture_output=True, text=True, cwd=ROOT)
    assert ran.returncode == 0, ran.stderr
    return json.loads(ran.stdout)


LOAD = (
    "import importlib.util, json, sys\n"
    "spec = importlib.util.spec_from_file_location('shipmill_gh_call', sys.argv[1])\n"
    "loaded = importlib.util.module_from_spec(spec)\n"
    "sys.modules[spec.name] = loaded\n"
    "spec.loader.exec_module(loaded)\n"
    "from shipmill.scripts import gh_call as package\n"
)


def test_s148_4_a_private_name_and_a_rebinding_are_seen_through_both() -> None:
    """Loaded before the package was imported, as a skill script run on its own loads it"""
    code = LOAD + (
        "package._private = private = object()\n"
        "seen = [loaded._private is private]\n"
        "loaded.GH_PAUSE = 0.25\n"
        "paused = []\n"
        "def answer(cmd):\n"
        "    import subprocess\n"
        "    return subprocess.CompletedProcess(cmd, 1, '', 'gh: Server Error (HTTP 502)')\n"
        "loaded.run(['gh', 'pr', 'view', '4'], execute=answer, pause=paused.append)\n"
        "package.GH_LIMIT_WAIT = 7\n"
        "del loaded._private\n"
        "seen += [package.GH_PAUSE, paused, loaded.GH_LIMIT_WAIT, hasattr(package, '_private')]\n"
        "print(json.dumps(seen))\n"
    )
    assert child(code) == [True, 0.25, [0.25], 7, False]


def test_s148_4_the_package_and_every_script_in_one_process_share_the_package_module() -> None:
    assert bridge.module() is package and sys.modules["shipmill_gh_call"] is package
    assert bridge.pause_seconds() == gh_call.GH_PAUSE


def test_s148_4_run_as_a_program_the_script_calls_the_modules_main() -> None:
    code = (
        "import json, runpy, sys\n"
        "from shipmill.scripts import gh_call as package\n"
        "package.main = lambda argv: print(json.dumps(argv)) or 3\n"
        "sys.argv = [sys.argv[1], '--help', 'a b']\n"
        "try:\n    runpy.run_path(sys.argv[0], run_name='__main__')\n"
        "except SystemExit as exc:\n    print(json.dumps(exc.code))\n"
    )
    ran = subprocess.run([sys.executable, "-c", code, str(SCRIPT)], capture_output=True, text=True, cwd=ROOT)
    assert ran.returncode == 0, ran.stderr
    assert [json.loads(line) for line in ran.stdout.splitlines()] == [["--help", "a b"], 3]


def test_s148_4_the_command_calls_the_modules_main_loading_no_file(capsys: pytest.CaptureFixture[str]) -> None:
    """`script gh-call` still runs: it reads none"""
    assert script_commands.run(script_commands.SCRIPT, ["gh-call", "--help", "x"]) == 0
    assert capsys.readouterr() == ("", "")
    assert gh_call.main(["anything"]) == 0  # as the script: no command line, nothing printed
