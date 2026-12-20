"""One read and one parse of src/shipmill per test worker, shared by the whole-package scans (#3141)

A tree is shared between the tests that ask for it: a scan reads it and never changes a node.
`python_files` lists another folder of the repo the same way (`skills/`, all of `src/`), and
`source`, `tree` and `nodes` read any file once.
"""

import ast
import functools
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src" / "shipmill"
SKILLS = ROOT / "skills"


@functools.cache
def python_files(folder: Path) -> tuple[Path, ...]:
    """Every Python file under folder, at any depth, sorted"""
    return tuple(sorted(folder.rglob("*.py")))


def files() -> tuple[Path, ...]:
    """Every module of the package, sorted"""
    return python_files(SRC)


@functools.cache
def source(path: Path) -> str:
    return path.read_text(encoding="utf-8")


@functools.cache
def tree(path: Path) -> ast.Module:
    return ast.parse(source(path))


@functools.cache
def nodes(path: Path) -> tuple[ast.AST, ...]:
    """ast.walk of the module's tree, walked once"""
    return tuple(ast.walk(tree(path)))
