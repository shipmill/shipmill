"""Spec 148, S-148-9 for github-pr-triage's four scripts whose commands moved last (specs 174 and 175): no module
under src/shipmill/ loads or runs one, and a command run as a child runs the package's module"""

import ast
import subprocess
from pathlib import Path

from shipmill import script_commands

from . import source_tree

SRC = Path(__file__).resolve().parents[1] / "src" / "shipmill"
STEMS = ("changelog_guard", "failed_tests", "release_ready", "test_proof")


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
    """No module names a path to one of the files, so none loads or runs it; each
    script runs its command (specs 174 and 175)"""
    named = {
        str(path.relative_to(SRC)): found
        for path in source_tree.files()
        if (found := paths_named(strings(source_tree.tree(path))))
    }
    assert named == {}
    assert paths_named({"github-pr-triage", "scripts", "release_ready.py"}) == {"release_ready.py"}
    assert paths_named({"x/github-pr-triage/scripts/release_ready.py"}) == {
        "x/github-pr-triage/scripts/release_ready.py"
    }


def test_s148_9_a_child_of_the_package_runs_the_package_module(tmp_path: Path) -> None:
    """A command run as a child of this interpreter, as the gate still runs the state read, can't be shadowed by
    a folder named shipmill in the checkout it runs in"""
    cmd = script_commands.child(script_commands.SCRIPT, "pr-gate")
    (tmp_path / "shipmill").mkdir()
    (tmp_path / "shipmill" / "__init__.py").write_text("raise SystemExit('shadowed')\n", encoding="utf-8")
    ran = subprocess.run([*cmd, "--help"], capture_output=True, text=True, cwd=tmp_path)
    assert (ran.returncode, ran.stderr) == (0, "")
    assert ran.stdout.startswith("usage: shipmill script pr-gate ")
