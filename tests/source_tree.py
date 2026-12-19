"""One read and one parse of src/shipmill per test worker, shared by the whole-package scans (#3141)

A tree is shared between the tests that ask for it: a scan reads it and never changes a node.
"""

import ast
import functools
from pathlib import Path

SRC = Path(__file__).resolve().parents[1] / "src" / "shipmill"


@functools.cache
def files() -> tuple[Path, ...]:
    """Every module of the package, sorted"""
    return tuple(sorted(SRC.rglob("*.py")))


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
