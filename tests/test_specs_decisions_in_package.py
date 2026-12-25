"""Spec 148, slice 6 (S-148-8): specs.py's and decisions.py's logic is the package's
shipmill.scripts.specs and shipmill.scripts.decisions; each script holds the guard and the shim
alone, a script that loads one by its path gets the package module's names as the same objects, and
decide.py and store/spec_tree.py reach them by importing the package"""

import ast
import importlib.util
import inspect
import os
import subprocess
import sys
from pathlib import Path, PurePosixPath
from types import ModuleType

import pytest

from shipmill import script_commands
from shipmill.domain.gate import decision_log
from shipmill.domain.gate.same_spec import TEMPLATE
from shipmill.policy import decide
from shipmill.policy.decide import ZONES, Level, Part, Zone
from shipmill.scripts import decisions as decisions_module
from shipmill.scripts import specs as specs_module
from shipmill.store import spec_tree

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "skills" / "github-issue-triage" / "scripts"
MOVED = {"specs": specs_module, "decisions": decisions_module}


def own_names(module: ModuleType) -> list[str]:
    return [name for name in vars(module) if not (name.startswith("__") and name.endswith("__"))]


def by_path(name: str, script: Path, register: bool) -> ModuleType:
    """The script loaded from its path as the skill scripts and tests load it, registered before it
    runs, or as a loader that registers nothing"""
    spec = importlib.util.spec_from_file_location(name, script)
    assert spec is not None and spec.loader is not None
    loaded = importlib.util.module_from_spec(spec)
    if register:
        sys.modules[name] = loaded
    try:
        spec.loader.exec_module(loaded)
    finally:
        sys.modules.pop(name, None)
    return loaded


@pytest.mark.parametrize("stem", MOVED)
def test_s148_8_the_logic_is_in_the_package_and_the_script_is_the_guard_and_the_shim(stem: str) -> None:
    package = MOVED[stem]
    assert Path(inspect.getfile(package.main)) == ROOT / "src" / "shipmill" / "scripts" / f"{stem}.py"
    for name in ("main", "check") if stem == "decisions" else ("main", "parse", "load"):
        assert inspect.isfunction(getattr(package, name)) and getattr(package, name).__module__ == package.__name__
    text = (SCRIPTS / f"{stem}.py").read_text(encoding="utf-8")
    tree = ast.parse(text, feature_version=(3, 10))
    assert len(text.splitlines()) < 40
    assert not [node for node in ast.walk(tree) if isinstance(node, ast.FunctionDef | ast.ClassDef | ast.Assign)]
    *_, check, shim = tree.body
    assert f"_shipmill_guard.check(__file__, ('script', '{stem}')" in ast.unparse(check)
    assert ast.unparse(shim) == f"_shipmill_guard.shim(globals(), 'shipmill.scripts.{stem}')"


@pytest.mark.parametrize("register", [True, False], ids=["registered first", "never registered"])
@pytest.mark.parametrize("stem", MOVED)
def test_s148_8_a_script_loaded_by_its_path_gets_the_package_modules_names_as_the_same_objects(
    stem: str, register: bool
) -> None:
    package = MOVED[stem]
    loaded = by_path(f"shipmill_test_{stem}_{register}", SCRIPTS / f"{stem}.py", register)
    names = own_names(package)
    assert {"main", "Path"} <= set(names)
    for name in names:
        assert getattr(loaded, name) is getattr(package, name), name
    assert own_names(loaded) == []
    assert loaded.__file__ == str(SCRIPTS / f"{stem}.py")


def test_s148_8_specs_reads_the_decisions_log_through_the_package_module() -> None:
    assert vars(specs_module)["parse_log"] is decision_log.parse
    assert vars(specs_module)["DECISION_LOGS"] is decisions_module.CANDIDATES


def test_s148_8_decide_and_spec_tree_import_the_package_loading_no_script() -> None:
    assert vars(spec_tree)["_specs"] is specs_module
    assert spec_tree.specs_command("check") == [sys.executable, "-P", "-m", "shipmill.scripts.specs", "check"]
    for module in (decide, spec_tree):
        source = inspect.getsource(module)
        assert "spec_from_file_location" not in source and "skills_dir" not in source, module.__name__


def test_s148_8_spec_tree_reads_a_spec_through_the_package(tmp_path: Path) -> None:
    spec = tmp_path / "docs" / "specs" / "007-a-thing.md"
    spec.parent.mkdir(parents=True)
    spec.write_text(TEMPLATE.replace("S-NNN", "S-007").replace("<title>", "A thing"), encoding="utf-8")
    found = spec_tree.SpecTree(tmp_path).head(PurePosixPath("docs/specs/007-a-thing.md"))
    assert (found.title, found.status) == ("A thing", "draft")


def test_s148_8_spec_tree_runs_specs_check_as_the_package_module(tmp_path: Path) -> None:
    """The module run with -m in a folder with no specs, as `specs.py check` ran there"""
    done = subprocess.run(spec_tree.specs_command("check"), cwd=tmp_path, capture_output=True, text=True)
    assert (done.returncode, done.stdout, done.stderr) == (0, "no specs\n", "")
    assert spec_tree.SpecTree(tmp_path).problems() is None


def test_s148_8_a_repos_own_module_shadows_nothing_spec_tree_runs(tmp_path: Path) -> None:
    """The repo's root is the child's current directory, never on its sys.path, as the script's
    folder, not the repo's root, was when specs.py ran by its path"""
    (tmp_path / "argparse.py").write_text("raise SystemExit('the repo shadowed argparse')\n", encoding="utf-8")
    assert spec_tree.SpecTree(tmp_path).problems() is None


@pytest.mark.parametrize(
    ("words", "first"),
    [
        (["specs", "criteria", "--dir", str(ROOT / "docs" / "specs"), "148"], "S-148-1: "),
        (["decisions", "find", "--file", str(ROOT / "docs" / "decisions.md"), "docs/decisions.md"], "D-"),
    ],
)
def test_s148_8_the_commands_call_the_modules_main_loading_no_file(
    capsys: pytest.CaptureFixture[str], words: list[str], first: str
) -> None:
    """With a skills folder holding no script at all the commands still run, and they leave
    sys.argv, the current directory and the environment as they were"""
    argv, cwd, environ = list(sys.argv), os.getcwd(), dict(os.environ)
    code = script_commands.run(script_commands.SCRIPT, words)
    out, err = capsys.readouterr()
    assert (code, err) == (0, ""), err
    assert out.startswith(first), out[:200]
    assert (sys.argv, os.getcwd(), dict(os.environ)) == (argv, cwd, environ)


@pytest.mark.parametrize("stem", MOVED)
def test_s148_8_the_usage_names_the_script_as_it_did(stem: str, capsys: pytest.CaptureFixture[str]) -> None:
    """argparse names the program after sys.argv[0]; called in process, main names the script"""
    assert script_commands.run(script_commands.SCRIPT, [stem, "--help"]) == 0
    assert capsys.readouterr().out.startswith(f"usage: {stem}.py ")
    assert script_commands.run(script_commands.SCRIPT, [stem]) == 2
    assert capsys.readouterr().err.startswith(f"usage: {stem}.py ")


@pytest.mark.parametrize("stem", MOVED)
def test_s148_8_no_python_310_branch_went_with_the_move(stem: str) -> None:
    source = inspect.getsource(MOVED[stem])
    assert "tomllib = None" not in source and "_310(" not in source and "__future__" not in source


@pytest.mark.parametrize(
    ("name", "criterion"), [("057-decision-level-by-path", "S-057-10"), ("083-earned-landing-level", "S-083-2")]
)
def test_s148_8_each_310_clause_is_marked_replaced(name: str, criterion: str) -> None:
    """S-057-10's and S-083-2's Python 3.10 clauses went with the 3.10 reader; each spec says so"""
    text = (ROOT / "docs" / "specs" / f"{name}.md").read_text(encoding="utf-8")
    line = next(line for line in text.splitlines() if line.startswith(f"- {criterion}: "))
    assert "Its Python 3.10 part is replaced by S-148-8" in line


def test_s148_8_the_311_half_of_s057_10_holds(tmp_path: Path) -> None:
    """policy() reads valid [decisions.paths] parts with every zone's level unchanged and refuses a
    malformed one, as S-057-10's 3.11+ half says"""
    path = tmp_path / "shipmill.toml"
    path.write_text('[decisions.paths.security]\n".github/workflows/**" = "notify"\n', encoding="utf-8")
    found = decisions_module.policy(path)
    assert {zone: found.level(zone) for zone in Zone} == {zone: rule.default for zone, rule in ZONES.items()}
    assert found.parts_of(Zone.SECURITY) == (Part(Zone.SECURITY, ".github/workflows/**", Level.NOTIFY),)
    path.write_text('[decisions.paths.security]\n"src/**" = "notify"\n', encoding="utf-8")
    with pytest.raises(decisions_module.LogError, match="a security glob starts .github/"):
        decisions_module.policy(path)
