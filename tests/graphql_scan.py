"""The scan of src/shipmill that finds every place a GraphQL query is written or sent (issue 4014),
so the schema test knows a new one the moment it lands.

A place is a scope: a module-level name (`shipmill.forge.budget:RATE_QUERY`) or a function or
method by its qualified name (`shipmill.forge.change_check:change_query`). The scan reads the
source with `ast`, never imports it, and counts a scope in one of two ways:

- it writes a query: a string literal, or the literal text of an f-string, that opens a GraphQL
  operation at its very start: its keyword, a name if any, then `{` or `(` and its first
  variable (`query($owner`, `query {`, `mutation Name($id`, `query({declared}`), or a gh field
  `query=` whose literal value is a document (`query={viewer{login}}`). Only the start of a
  literal counts, and docstrings are skipped, so prose that mentions a query (`the query (#754)
  reads`, `query (spec 094)`) isn't one
- it sends one: an argv (a list, a tuple, or a call's arguments) holding the literal word
  `graphql` right after `api` (`gh api graphql`), or holding `graphql` and a `query=` field (an
  argv `gh api` is prefixed to later), or a call with arguments of a function or method named
  `graphql` or `start_graphql`

A selection alone (`{ nodes { number } }`) opens no operation and is a part of some query the
scope that opens it assembles, so it isn't a place of its own"""

import ast
import re
from collections.abc import Iterator
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

SRC = Path(__file__).resolve().parent.parent / "src"
PACKAGE = SRC / "shipmill"
HOLE = "\x00"  # an f-string's replacement field, in the literal text the scan reads
# an operation's keyword, its name if any, then its selection or its variables ($, or a HOLE that writes them)
OPENER = re.compile(r"\s*(?:query|mutation|subscription)(?:\s+[A-Za-z_]\w*)?\s*(?:\{|\(\s*[$" + HOLE + "])")
FIELD = re.compile(r"query=\s*(?:\{|(?:query|mutation|subscription)\b)")
SENDERS = frozenset({"graphql", "start_graphql"})
WORDS = ("query", "mutation", "subscription", "graphql")  # an opener's or a send's word, one of which a place holds


class Way(StrEnum):
    WRITES = "writes"
    SENDS = "sends"


@dataclass(frozen=True)
class Place:
    key: str  # module:scope
    way: Way
    line: int


def literal(node: ast.expr) -> str | None:
    """A string literal's text, or an f-string's with each replacement field a HOLE"""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.JoinedStr):
        parts = (v.value if isinstance(v, ast.Constant) else HOLE for v in node.values)
        return "".join(str(p) for p in parts)
    return None


def opens(text: str) -> bool:
    """Whether a literal's start opens a GraphQL operation, or a gh query field holding one"""
    return OPENER.match(text) is not None or FIELD.match(text) is not None


def docstrings(tree: ast.Module) -> set[int]:
    """The ids of every docstring node in a module"""
    found: set[int] = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)) and node.body:
            first = node.body[0]
            if isinstance(first, ast.Expr) and literal(first.value) is not None:
                found.add(id(first.value))
    return found


def sends(node: ast.AST) -> bool:
    """Whether a node sends GraphQL: an argv `... "api", "graphql" ...` or a `graphql(...)` call"""
    if isinstance(node, ast.Call) and _named(node) in SENDERS and (node.args or node.keywords):
        return True
    if not isinstance(node, (ast.List, ast.Tuple, ast.Call)):
        return False
    texts = [literal(w) for w in (node.args if isinstance(node, ast.Call) else node.elts)]
    if any(a == "api" and b == "graphql" for a, b in zip(texts, texts[1:], strict=False)):
        return True
    return "graphql" in texts and any(t is not None and t.startswith("query=") for t in texts)


def _named(call: ast.Call) -> str | None:
    if isinstance(call.func, ast.Name):
        return call.func.id
    if isinstance(call.func, ast.Attribute):
        return call.func.attr
    return None


def module_name(path: Path, src: Path = SRC) -> str:
    return ".".join(path.relative_to(src).with_suffix("").parts).removesuffix(".__init__")


class _Walk(ast.NodeVisitor):
    def __init__(self, module: str, skipped: set[int]) -> None:
        self.module, self.skipped = module, skipped
        self.scope: list[str] = []
        self.found: list[Place] = []

    def _key(self) -> str:
        return f"{self.module}:{'.'.join(self.scope) or '<module>'}"

    def _enter(self, name: str, node: ast.AST) -> None:
        self.scope.append(name)
        self.generic_visit(node)
        self.scope.pop()

    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
        self._enter(node.name, node)

    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> None:
        self._enter(node.name, node)

    def visit_ClassDef(self, node: ast.ClassDef) -> None:
        self._enter(node.name, node)

    def visit_Assign(self, node: ast.Assign) -> None:
        names = [t.id for t in node.targets if isinstance(t, ast.Name)]
        if not self.scope and names:
            self._enter(names[0], node)
        else:
            self.generic_visit(node)

    def visit_AnnAssign(self, node: ast.AnnAssign) -> None:
        if not self.scope and isinstance(node.target, ast.Name):
            self._enter(node.target.id, node)
        else:
            self.generic_visit(node)

    def generic_visit(self, node: ast.AST) -> None:
        if isinstance(node, ast.expr) and id(node) not in self.skipped:
            text = literal(node)
            if text is not None and opens(text):
                self.found.append(Place(self._key(), Way.WRITES, node.lineno))
            elif sends(node):
                self.found.append(Place(self._key(), Way.SENDS, node.lineno))
        if isinstance(node, ast.JoinedStr):
            return  # its parts are read as one literal above
        super().generic_visit(node)


def scan_module(path: Path, src: Path = SRC) -> list[Place]:
    """A module's places; one whose text holds none of the words a place needs isn't parsed"""
    text = path.read_text(encoding="utf-8")
    if not any(word in text for word in WORDS):
        return []
    tree = ast.parse(text, str(path))
    walk = _Walk(module_name(path, src), docstrings(tree))
    walk.visit(tree)
    return walk.found


def scan(package: Path = PACKAGE, src: Path = SRC) -> Iterator[Place]:
    """Every place under the package that writes or sends GraphQL, in path order"""
    for path in sorted(package.rglob("*.py")):
        yield from scan_module(path, src)


def places(package: Path = PACKAGE, src: Path = SRC) -> dict[str, frozenset[Way]]:
    """Each scope that writes or sends GraphQL, and how"""
    found: dict[str, set[Way]] = {}
    for place in scan(package, src):
        found.setdefault(place.key, set()).add(place.way)
    return {key: frozenset(ways) for key, ways in found.items()}
