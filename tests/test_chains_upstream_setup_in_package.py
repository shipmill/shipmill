"""Spec 148, slice 7 (S-148-9), its part for github-issue-triage's chains.py and suite_lock.py and
shipmill-setup's setup_state.py: each holds the guard and the command alone, since its command moved (specs 171
and 175), and no package module loads one by its path"""

import ast
from pathlib import Path

import pytest

from . import source_tree

ROOT = Path(__file__).resolve().parents[1]
SKILLS = ROOT / "skills"
SRC = ROOT / "src" / "shipmill"

# each script: its path under skills/ and its command's words
COMMANDED = [
    ("github-issue-triage/scripts/chains.py", ("script", "chains")),
    ("github-issue-triage/scripts/suite_lock.py", ("script", "suite-lock")),
    ("shipmill-setup/scripts/setup_state.py", ("state", "setup")),
]

# The one path of a script the package builds without loading it: a row's fix names it for a person to run
SAID = {"commands/state_watch.py": {"chains.py"}}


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
    """None but SAID builds the path of one of the scripts: a read of `script chains`, `state setup` or
    `script suite-lock` runs the package's modules in process (#2879, #3048)"""
    names = {Path(script).name for script, _ in COMMANDED}
    naming = {
        path.relative_to(SRC).as_posix(): found
        for path in source_tree.files()
        if (found := path_parts(source_tree.tree(path)) & names)
    }
    assert naming == SAID


@pytest.mark.parametrize(("script", "words"), COMMANDED)
def test_s171_21_a_moved_commands_script_holds_the_guard_and_the_command_alone(
    script: str, words: tuple[str, str]
) -> None:
    """S-171-21 for chains.py, S-175-6 for suite_lock.py, S-175-7 for setup_state.py"""
    tree = ast.parse((SKILLS / script).read_text(encoding="utf-8"), feature_version=(3, 10))
    *_, check, runs = tree.body
    assert f"_shipmill_guard.check(__file__, {words!r}, __name__ == '__main__')" == ast.unparse(check)
    assert ast.unparse(runs) == f"_shipmill_guard.command(globals(), {words!r})"
