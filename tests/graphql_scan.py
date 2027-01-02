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
- it writes a query in the shorthand form, with no keyword: a whole literal that is one (`{
  viewer { login } }`, its braces balanced), or the start of one handed to a sender, the first
  argument of a call SENDERS names holding a literal, an f-string, a `+` of pieces, or a name the
  module binds to one of those, whose leftmost text opens a query: `{` and its first field with
  that field's arguments or selection (`{ viewer {`, `{ repository(`), or `{` and a replacement
  field (`f"{{ {fields} }}"`), or an operation's keyword (`"query " + selection`). A format
  string (`{owner}/{repo}`) or JSON (`{"query": ...}`) opens no field with its selection
- it sends one: an argv (a list, a tuple, or a call's arguments) holding the literal word
  `graphql` right after `api` (`gh api graphql`), or holding `graphql` and a `query=` field (an
  argv `gh api` is prefixed to later), or a call with arguments of a function or method named
  `graphql` or `start_graphql`

SENDERS is every function or method in src that sends the query it is handed, by name; `senders`
finds them in src (a def with a `query` parameter that passes it to a call, or that sends), and the
test fails on a sender the list lacks or a name no def in src has any more.

A selection alone (`{ nodes { number } }`) opens no operation and is a part of some query the
scope that opens it assembles, so it isn't a place of its own"""

import ast
import builtins
import functools
import re
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

SRC = Path(__file__).resolve().parent.parent / "src"
PACKAGE = SRC / "shipmill"
HOLE = "\x00"  # an f-string's replacement field, in the literal text the scan reads
# an operation's keyword, its name if any, then its selection or its variables ($, or a HOLE that writes them)
OPENER = re.compile(r"\s*(?:query|mutation|subscription)(?:\s+[A-Za-z_]\w*)?\s*(?:\{|\(\s*[$" + HOLE + "])")
FIELD = re.compile(r"query=\s*(?:\{|(?:query|mutation|subscription)\b)")
# a shorthand query's start: its brace, then its first field (an alias allowed) and that field's
# arguments or selection, or a replacement field that writes them
BARE = re.compile(r"\s*\{\s*(?:" + HOLE + r"|(?:[A-Za-z_]\w*\s*:\s*)?[A-Za-z_]\w*\s*[({])")
# an operation's keyword, a piece of one to follow (a gh field's `query=` is not one)
KEYWORD = re.compile(r"\s*(?:query|mutation|subscription)(?=[\s{(]|$)")
# a module's raw text that may hold a shorthand query: a string literal, not an f-string, opening
# with a brace and a field with its arguments or selection, or any literal opening with a doubled brace
BRACED = re.compile(r"(?<![fF])[\"']\s*\{\s*(?:[A-Za-z_]\w*\s*:\s*)?[A-Za-z_]\w*\s*[({]|[\"']\s*\{\s*\{")
BUILTINS = frozenset(dir(builtins))
SEND_CALLS = frozenset({"graphql", "start_graphql"})  # a call by one of these names, with arguments, sends
# every function or method in src that sends the query it is handed (its `query` parameter)
SENDERS = frozenset(
    {
        "__call__",
        "_answer",
        "_graphql",
        "_native",
        "_node",
        "_paged_on",
        "_pull_page",
        "_query",
        "_repository",
        "ahead",
        "ask",
        "asked",
        "back",
        "comments",
        "complete_refs",
        "data_of",
        "extend",
        "gh_graphql",
        "graphql",
        "graphql_cmd",
        "graphql_command",
        "graphql_or_unreadable",
        "head_page",
        "host_graphql",
        "issue_page",
        "next_page",
        "numbered_repository",
        "numbers",
        "page",
        "paged",
        "pages",
        "read",
        "repository",
        "run",
        "run_graphql",
        "sized",
        "start_graphql",
        "whole",
    }
)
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


def whole(text: str) -> bool:
    """Whether a literal is a whole shorthand query: it opens one with its first field, not a
    replacement field (`f"{{{name}}}"` is a placeholder), and its braces close at its end"""
    start = BARE.match(text)
    if start is None or HOLE in start.group() or not text.rstrip().endswith("}"):
        return False
    depth = 0
    for char in text:
        depth += {"{": 1, "}": -1}.get(char, 0)
        if depth < 0:
            return False
    return depth == 0


def leftmost(node: ast.expr) -> ast.expr:
    """The first piece of a `+` of pieces"""
    while isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        node = node.left
    return node


def handed(node: ast.expr, bound: dict[str, list[ast.expr]]) -> bool:
    """Whether an argument handed to a sender starts a query: its leftmost piece, or a value its
    scope binds that name to, is a literal opening one, shorthand or with its keyword. A bound value
    that is a place of its own (`OPEN_ISSUES = "query(..."`) is found where it is written"""
    first = leftmost(node)
    values = [v for v in bound.get(first.id, []) if not _written(v)] if isinstance(first, ast.Name) else [first]
    for value in values:
        text = literal(leftmost(value))
        if text is not None and (BARE.match(text) is not None or KEYWORD.match(text) is not None):
            return True
    return False


def _written(node: ast.expr) -> bool:
    """Whether a value's leftmost piece is a literal the scan finds as a place of its own"""
    text = literal(leftmost(node))
    return text is not None and (opens(text) or whole(text))


def hands_query(node: ast.AST, seen: Callable[[], dict[str, list[ast.expr]]]) -> bool:
    """Whether a node is a call of a sender handed a query it starts, the names its scope binds
    read from `seen` only then"""
    if not isinstance(node, ast.Call) or _named(node) not in SENDERS:
        return False
    return any(handed(arg, seen()) for arg in [*node.args, *(k.value for k in node.keywords)])


def bindings(scope: ast.Module | ast.FunctionDef | ast.AsyncFunctionDef) -> dict[str, list[ast.expr]]:
    """Each name a module or a function binds by a plain assignment in its own body (a nested def's
    or class's left out), with the values it is given"""
    found: dict[str, list[ast.expr]] = {}
    nodes: list[ast.AST] = list(scope.body)
    while nodes:
        node = nodes.pop()
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Lambda)):
            continue
        nodes.extend(ast.iter_child_nodes(node))
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name):
                    found.setdefault(target.id, []).append(node.value)
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name) and node.value is not None:
            found.setdefault(node.target.id, []).append(node.value)
    return found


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
    if isinstance(node, ast.Call) and _named(node) in SEND_CALLS and (node.args or node.keywords):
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
    def __init__(self, module: str, skipped: set[int], tree: ast.Module) -> None:
        self.module, self.skipped = module, skipped
        self.functions: list[ast.Module | ast.FunctionDef | ast.AsyncFunctionDef] = [tree]  # the innermost last
        self.bound: dict[int, dict[str, list[ast.expr]]] = {}  # by function, the names its code sees bound
        self.scope: list[str] = []
        self.found: list[Place] = []

    def _key(self) -> str:
        return f"{self.module}:{'.'.join(self.scope) or '<module>'}"

    def _enter(self, name: str, node: ast.AST) -> None:
        self.scope.append(name)
        self.generic_visit(node)
        self.scope.pop()

    def _function(self, node: ast.FunctionDef | ast.AsyncFunctionDef) -> None:
        self.functions.append(node)
        self._enter(node.name, node)
        self.functions.pop()

    def _seen(self, depth: int = -1) -> dict[str, list[ast.expr]]:
        """The names the innermost function's code (or the module's) sees bound, read when a sender
        is called: its own, and its enclosing scopes' less its parameters"""
        function = self.functions[depth]
        if id(function) not in self.bound:
            if isinstance(function, ast.Module):
                self.bound[id(function)] = bindings(function)
            else:
                args = function.args
                every = (*args.posonlyargs, *args.args, *args.kwonlyargs, args.vararg, args.kwarg)
                params = {a.arg for a in every if a}
                outer = {n: v for n, v in self._seen(depth - 1).items() if n not in params}
                self.bound[id(function)] = outer | bindings(function)
        return self.bound[id(function)]

    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
        self._function(node)

    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> None:
        self._function(node)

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
            if (text is not None and (opens(text) or whole(text))) or hands_query(node, self._seen):
                self.found.append(Place(self._key(), Way.WRITES, node.lineno))
            if text is None and sends(node):
                self.found.append(Place(self._key(), Way.SENDS, node.lineno))
        if isinstance(node, ast.JoinedStr):
            return  # its parts are read as one literal above
        super().generic_visit(node)


def scan_module(path: Path, src: Path = SRC) -> list[Place]:
    """A module's places; one whose text holds none of the words a place needs, nor a brace that may
    open a shorthand query, isn't parsed"""
    text, tree = _parsed(path)
    if tree is None or (not any(word in text for word in WORDS) and BRACED.search(text) is None):
        return []
    walk = _Walk(module_name(path, src), docstrings(tree), tree)
    walk.visit(tree)
    return walk.found


@functools.cache
def _parsed(path: Path) -> tuple[str, ast.Module | None]:
    """A module's text, and its tree when it may hold a place or a sender, read once per process"""
    text = path.read_text(encoding="utf-8")
    may = any(word in text for word in WORDS) or BRACED.search(text) is not None
    return text, ast.parse(text, str(path)) if may else None


def senders(
    package: Path = PACKAGE, src: Path = SRC, found_places: dict[str, frozenset[Way]] | None = None
) -> dict[str, str]:
    """Each name of a function or method in src that sends the query it is handed, with the first
    place that defines it: a def with a `query` parameter that passes it to a call whole, or that
    sends GraphQL itself (by the places found, scanned when not given)"""
    found: dict[str, str] = {}
    known = places(package, src) if found_places is None else found_places
    sending = {key for key, ways in known.items() if Way.SENDS in ways}
    for path in sorted(package.rglob("*.py")):
        text, tree = _parsed(path)
        if tree is None or "query" not in text:
            continue
        for key, node in _defs(tree, module_name(path, src)):
            params = {a.arg for a in (*node.args.posonlyargs, *node.args.args, *node.args.kwonlyargs)}
            if "query" in params and (key in sending or _passes_query(node)):
                found.setdefault(node.name, key)
    return found


def _defs(tree: ast.Module, module: str) -> Iterator[tuple[str, ast.FunctionDef | ast.AsyncFunctionDef]]:
    def visit(node: ast.AST, scope: list[str]) -> Iterator[tuple[str, ast.FunctionDef | ast.AsyncFunctionDef]]:
        for child in ast.iter_child_nodes(node):
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                yield f"{module}:{'.'.join([*scope, child.name])}", child
                yield from visit(child, [*scope, child.name])
            elif isinstance(child, ast.ClassDef):
                yield from visit(child, [*scope, child.name])
            else:
                yield from visit(child, scope)

    return visit(tree, [])


def _passes_query(node: ast.FunctionDef | ast.AsyncFunctionDef) -> bool:
    """Whether a def passes its `query` whole to a call other than a builtin's (`len(query)`)"""
    for call in ast.walk(node):
        if isinstance(call, ast.Call) and _named(call) not in BUILTINS:
            args = [*call.args, *(k.value for k in call.keywords)]
            if any(isinstance(arg, ast.Name) and arg.id == "query" for arg in args):
                return True
    return False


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
