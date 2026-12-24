"""Spec 148, slice 5 (S-148-7): watch_state.py's logic is the package's
shipmill.commands.state_watch and precheck.py's is shipmill.scripts.precheck; the script holds the guard
and the shim alone, the
watch starts no triage_state.py process, and doctor.py, gate.py and the moved modules import the
package rather than loading either file"""

import ast
import importlib.util
import inspect
import json
import re
import subprocess
import sys
import threading
from pathlib import Path
from types import ModuleType

import pytest

from shipmill import doctor, gate, script_commands, thread_output
from shipmill.commands import state_triage
from shipmill.domain import ShipmillError
from shipmill.scripts import chains, precheck
from shipmill.state import setup, triage
from shipmill.state import watch as watch_names

from . import watch_out as watch

ROOT = Path(__file__).resolve().parents[1]
SKILLS = ROOT / "skills" / "github-ship-watch" / "scripts"
SRC = ROOT / "src" / "shipmill"
MOVED = [(SKILLS / "precheck.py", precheck, ("script", "precheck"))]
IDS = ["precheck"]
NOWHERE = "/nonexistent/triage_state.py"  # a program and file that can't start: a child would fail


def own_names(module: ModuleType) -> list[str]:
    return [name for name in vars(module) if not (name.startswith("__") and name.endswith("__"))]


def by_path(name: str, script: Path) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, script)
    assert spec is not None and spec.loader is not None
    loaded = importlib.util.module_from_spec(spec)
    sys.modules[name] = loaded
    try:
        spec.loader.exec_module(loaded)
    finally:
        sys.modules.pop(name, None)
    return loaded


@pytest.mark.parametrize(("script", "package", "words"), MOVED, ids=IDS)
def test_s148_7_the_logic_is_in_the_package_and_the_script_is_the_guard_and_the_shim(
    script: Path, package: ModuleType, words: tuple[str, str]
) -> None:
    assert Path(inspect.getfile(package.main)).is_relative_to(SRC)
    text = script.read_text(encoding="utf-8")
    tree = ast.parse(text, feature_version=(3, 10))  # Python 3.10's grammar
    assert len(text.splitlines()) < 40
    assert not [n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef | ast.ClassDef | ast.Assign | ast.Lambda)]
    *_, check, shim = tree.body
    assert f"_shipmill_guard.check(__file__, {words!r}" in ast.unparse(check)
    assert ast.unparse(shim) == f"_shipmill_guard.shim(globals(), {package.__name__!r})"
    assert script_commands.MOVED[words[0]][words[1]] == package.__name__


@pytest.mark.parametrize(("script", "package", "words"), MOVED, ids=IDS)
def test_s148_7_a_script_loaded_by_its_path_gets_the_package_modules_names_as_the_same_objects(
    script: Path, package: ModuleType, words: tuple[str, str]
) -> None:
    loaded = by_path(f"shipmill_test_moved_{script.stem}", script)
    names = own_names(package)
    assert "main" in names and own_names(loaded) == []
    for name in names:
        assert getattr(loaded, name) is getattr(package, name), name
    assert loaded.__doc__ == package.__doc__


def test_s148_7_the_watch_reads_triage_in_process_starting_no_child(tmp_path: Path) -> None:
    """The read is the command's own function, given the checkout and what the watch asks"""
    seen: list[tuple[object, Path]] = []

    def read(asked: object, root: Path, now: object) -> state_triage.Triage:
        seen.append((asked, root))
        return watch.answered("")

    w = watch.watch(tmp_path)
    assert watch.triage_read(w, watch.triage_asked(w), read).rows == ()
    assert seen == [(watch.triage_asked(w), tmp_path)]
    assert inspect.signature(watch.triage_read).parameters["read"].default is state_triage.read


def test_s148_7_a_refused_triage_read_stops_the_watch() -> None:
    def refusing(*_: object) -> state_triage.Triage:
        raise ShipmillError("HTTP 502: bad gateway", "try again")

    w = watch.watch()
    with pytest.raises(watch.Refused, match="^state triage: HTTP 502: bad gateway"):
        watch.triage_read(w, watch.triage_asked(w), refusing)


def test_s148_7_a_triage_read_that_crashes_stops_the_watch() -> None:
    """An unexpected failure is INTERNAL with exit 1 (spec 169), which is no read with an action:
    its old readers get exit 2, its rows none"""
    internal = {"code": "INTERNAL", "rule": None, "message": "KeyError: 'labels'", "fix": None}
    answer = json.dumps({"ok": False, "command": "state triage", "refusals": [internal]})
    ran = triage.answered(subprocess.CompletedProcess(["shipmill"], 1, answer, "Traceback ..."))
    assert (ran.returncode, ran.stdout) == (2, "") and "KeyError: 'labels'" in ran.stderr


def test_s148_7_capture_takes_only_the_calling_threads_output(capsys: pytest.CaptureFixture[str]) -> None:
    """A read on another thread writes to the process's streams while one thread captures, as
    the watch's report runs triage beside its other reads"""
    inside, outside = threading.Event(), threading.Event()

    def beside() -> None:
        inside.wait()
        print("other thread out")
        print("other thread err", file=sys.stderr)
        outside.set()

    other = threading.Thread(target=beside)
    other.start()
    with thread_output.captured() as (out, err):
        print("mine out")
        print("mine err", file=sys.stderr)
        inside.set()
        assert outside.wait(10)
    other.join()
    assert (out.getvalue(), err.getvalue()) == ("mine out\n", "mine err\n")
    said = capsys.readouterr()
    assert (said.out, said.err) == ("other thread out\n", "other thread err\n")


def test_s148_7_capture_puts_the_streams_back_and_nests_as_a_child_pipe() -> None:
    before = (sys.stdout, sys.stderr)
    with thread_output.captured() as (out, err):
        print("outer before")
        with thread_output.captured() as (inner_out, inner_err):
            print("inner")
            print("inner err", file=sys.stderr)
        print("outer after")
    assert (inner_out.getvalue(), inner_err.getvalue()) == ("inner\n", "inner err\n")
    assert (out.getvalue(), err.getvalue()) == ("outer before\nouter after\n", "")
    assert (sys.stdout, sys.stderr) == before


def test_s148_7_doctor_gate_and_the_moved_modules_import_the_package() -> None:
    assert "state_watch" in doctor.read_plugin_rows.__code__.co_names  # imported where it reads, not at start-up
    assert "spec_from_file_location" not in inspect.getsource(doctor.read_plugin_rows)
    assert vars(gate)["precheck"] is precheck and gate.precheck_script() is precheck
    for loader in (setup.watch_module, triage.watch_module, chains.watch_module):
        assert loader() is watch_names, loader.__module__


def test_s148_7_no_package_module_loads_either_script_from_a_file() -> None:
    """precheck.py's path is built by no module but the command table; watch_state.py's only by the
    gate and factory, whose reads still run it as a process until S-148-10"""
    naming: dict[str, list[str]] = {}
    for path in sorted(SRC.rglob("*.py")):
        if path.name == "script_commands.py":
            continue
        text = path.read_text(encoding="utf-8")
        for name in ("watch_state.py", "precheck.py"):
            if re.search(rf'"{re.escape(name)}"\)?$', text, re.MULTILINE) or f'"scripts", "{name}"' in text:
                naming.setdefault(name, []).append(path.relative_to(SRC).as_posix())
    # the fleet's steps name one in a REPO_ERROR, which is no path
    assert naming == {"watch_state.py": ["commands/_script_fleet/steps.py", "factory.py", "gate.py"]}
    assert not [p for p in SRC.rglob("*.py") if 'spec_from_file_location("shipmill_watch_state"' in p.read_text()]


def test_s148_7_run_as_a_program_the_script_runs_the_modules_main() -> None:
    ran = subprocess.run(
        [sys.executable, str(SKILLS / "watch_state.py"), "o/r", "--host-wide"], capture_output=True, text=True
    )
    assert ran.returncode == 2
    assert "--host-wide goes with --host shipmill" in ran.stdout + ran.stderr
    usage = subprocess.run([sys.executable, str(SKILLS / "precheck.py")], capture_output=True, text=True)
    assert usage.returncode == 2 and usage.stderr.startswith("usage: precheck.py ")


def test_s148_7_the_command_calls_the_modules_main(capsys: pytest.CaptureFixture[str]) -> None:
    """The commands still run: they read none"""
    assert script_commands.run(script_commands.STATE, ["setup"]) == 2
    assert capsys.readouterr().err.startswith("usage: setup_state.py ")
    assert script_commands.run(script_commands.SCRIPT, ["precheck"]) == 2
    assert capsys.readouterr().err.startswith("usage: precheck.py ")
