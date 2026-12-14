"""Spec 148, slice 7 (S-148-9), its part for github-issue-triage's chains.py, upstream_state.py and
suite_lock.py and shipmill-setup's setup_state.py: each one's logic is a package module, the script
holds the guard and the shim alone, a script or test that loads it by its path gets the package
module's names as the same objects, and no package module loads one by its path"""

import ast
import importlib
import importlib.util
import inspect
import sys
from pathlib import Path
from types import ModuleType

import pytest

from shipmill import link, script_commands
from shipmill.model import ItemRef

ROOT = Path(__file__).resolve().parents[1]
SKILLS = ROOT / "skills"
SRC = ROOT / "src" / "shipmill"

# each moved script: its path under skills/, its package module, and its command's words
MOVED = [
    ("github-issue-triage/scripts/chains.py", "shipmill.scripts.chains", ("script", "chains")),
    ("github-issue-triage/scripts/suite_lock.py", "shipmill.scripts.suite_lock", ("script", "suite-lock")),
    ("github-issue-triage/scripts/upstream_state.py", "shipmill.state.upstream", ("state", "upstream")),
    ("shipmill-setup/scripts/setup_state.py", "shipmill.state.setup", ("state", "setup")),
]
IDS = [Path(script).stem for script, _, _ in MOVED]


def own_names(module: ModuleType) -> list[str]:
    return [name for name in vars(module) if not (name.startswith("__") and name.endswith("__"))]


def by_path(name: str, script: Path) -> ModuleType:
    """The script loaded from its path as the tests and skill scripts load it, registered first"""
    spec = importlib.util.spec_from_file_location(name, script)
    assert spec is not None and spec.loader is not None
    loaded = importlib.util.module_from_spec(spec)
    sys.modules[name] = loaded
    try:
        spec.loader.exec_module(loaded)
    finally:
        sys.modules.pop(name, None)
    return loaded


@pytest.mark.parametrize(("script", "module", "words"), MOVED, ids=IDS)
def test_s148_9_each_moved_script_is_the_guard_and_the_shim(script: str, module: str, words: tuple[str, str]) -> None:
    path = SKILLS / script
    text = path.read_text(encoding="utf-8")
    assert len(text.splitlines()) < 40
    tree = ast.parse(text, feature_version=(3, 10))  # Python 3.10's grammar
    assert not [n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef | ast.ClassDef | ast.Assign | ast.Lambda)]
    *_, check, shim = tree.body
    assert f"_shipmill_guard.check(__file__, {words!r}, __name__ == '__main__')" == ast.unparse(check)
    assert ast.unparse(shim) == f"_shipmill_guard.shim(globals(), {module!r})"
    package = importlib.import_module(module)
    assert Path(inspect.getfile(package.main)).is_relative_to(SRC)
    assert script_commands.MOVED[words[0]][words[1]] == module


@pytest.mark.parametrize(("script", "module", "words"), MOVED, ids=IDS)
def test_s148_9_a_script_loaded_by_its_path_gets_the_package_modules_names(
    script: str, module: str, words: tuple[str, str]
) -> None:
    package = importlib.import_module(module)
    loaded = by_path(f"shipmill_test_moved_{Path(script).stem}", SKILLS / script)
    names = own_names(package)
    assert "main" in names
    for name in names:
        assert getattr(loaded, name) is getattr(package, name), name
    assert own_names(loaded) == []
    assert loaded.__doc__ == package.__doc__  # the usage a reader of the script finds
    assert loaded.__file__ == str(SKILLS / script)


def path_parts(tree: ast.Module) -> set[str]:
    """The strings a module builds a path from: an operand of `/` or an argument of joinpath"""
    found: list[ast.expr] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Div):
            found += [node.left, node.right]
        elif isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "joinpath":
            found += node.args
    return {n.value for n in found if isinstance(n, ast.Constant) and isinstance(n.value, str)}


def test_s148_9_no_package_module_loads_a_moved_script_by_its_path() -> None:
    """None builds the path of suite_lock.py or setup_state.py. chains.py's is built by link.py,
    whose run_chains calls the package module in process with the command as it was, and by
    item_links.py, whose walk still runs through status's read runner and its token until S-148-10
    moves status's reads in process. shipmill.state.watch (S-148-7) builds chains.py's and
    upstream_state.py's, which its tier 6 and report run as children, as the script did, until
    S-148-10 moves the watch's reads in process"""
    naming: dict[str, list[str]] = {}
    for path in sorted(SRC.rglob("*.py")):
        literals = path_parts(ast.parse(path.read_text(encoding="utf-8")))
        for script, _, _ in MOVED:
            if Path(script).name in literals:
                naming.setdefault(Path(script).name, []).append(path.relative_to(SRC).as_posix())
    assert naming == {
        "chains.py": ["item_links.py", "link.py", "state/watch.py"],
        "upstream_state.py": ["state/watch.py"],
    }


def test_s148_9_a_link_runs_chains_in_process() -> None:
    """The command names no interpreter or file that exists: run as a process it could not start"""
    request = link.LinkRequest(False, ItemRef("o/r", 5), ItemRef("o/r", 5), False)
    cmd = request.command("/nonexistent/python", Path("/nonexistent/chains.py"))
    proc = link.run_chains(cmd, ROOT)
    assert proc.args == cmd
    assert proc.returncode == 2
    assert proc.stdout == ""
    assert "o/r#5 can't be linked to itself" in proc.stderr


def test_s148_9_a_link_that_crashes_exits_1_with_its_traceback_as_the_process_did(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """No gh on PATH: the child chains.py died with a traceback on stderr and exit 1, which
    run_link passed on and run_json and the pool read as a failed link; in process it is the
    same CompletedProcess, never the OSError out of run_chains"""
    monkeypatch.setenv("PATH", str(tmp_path))
    request = link.LinkRequest(False, ItemRef("o/r", 5), ItemRef("o/r", 6), False)
    proc = link.run_chains(request.command(sys.executable, link.chains_script()), tmp_path)
    assert proc.returncode == 1
    assert "Traceback" in proc.stderr and "FileNotFoundError" in proc.stderr


@pytest.mark.parametrize(
    ("words", "usage"),
    [
        (["script", "suite-lock"], "usage: suite_lock.py"),
        (["script", "chains"], "usage: chains.py"),
        (["state", "upstream"], "usage: upstream_state.py"),
        (["state", "setup"], "usage: setup_state.py"),
    ],
)
def test_s148_9_a_command_calls_the_modules_main_loading_no_file(
    words: list[str], usage: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """With a skills folder holding no script, each command still runs its module's main, which
    refuses no arguments as the script did, its usage named after the script"""
    assert script_commands.run(words[0], [words[1]], tmp_path) == 2
    assert capsys.readouterr().err.startswith(usage)
