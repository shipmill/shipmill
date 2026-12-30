"""Test selection (spec 164 section 2). tests/conftest.py registers --test-map-select and calls
configure; under it the Plugin reads the test map tests/testmap.py's build wrote, diffs the map's
commit against the checked-out commit, and keeps a test when one of six rules holds:

1. function: a function it ran changed (a changed line of the map's commit inside its body, or in
   its decorators and def line)
2. name: a name it loads changed at module level, followed through imports, re-exports, derived
   module-level names and classes; a deleted or renamed measured file, and a module-level change
   that binds no name, keep every test depending on the file or on a measured module importing it
3. test module: its test module changed
4. helper: a tests/ module its test module imports, directly or through other tests/ modules (a
   test module imported for its fixtures and fakes too), changed
5. read: it opened the changed path, or listed or read in the folder of an added, deleted or
   renamed one, or its test module is one Layout.existence names (it checks a path exists, which
   the map can't see) and the diff adds, deletes or renames a path
6. always: it spawned Python or ran git on the checkout, has no data in the map, or failed there

The full suite runs instead, naming its cause, for the harness, the dependencies and the CI
workflows, a .py file outside the measured folders and tests/, and a map that is missing,
of another format, unparsable, or not at an ancestor of the checked-out commit. --shard then
splits the kept tests as before. Git runs on the checkout given (D-208: a test passes its own).

On a push to main whose pytest step failed, `python -m tests.selection miss` reads the map saved
for the commit's parent and names each failed test the selection would have left out (section 3)"""

import argparse
import ast
import bisect
import gc
import gzip
import json
import os
import posixpath
import re
import shutil
import subprocess
import sys
import tempfile
import zlib
from collections import defaultdict
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pytest

from . import testmap

OPTION = "--test-map-select"
WORKER_KEY = "test_map_select"  # the folder the controller hands each xdist worker for its summary
RULES = ("function", "name", "test module", "helper", "read", "always")
HUNK = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")
EMPTY_SHARD = "no test of this shard is affected"

type Sym = tuple[str, str]  # (module, name): a name bound in a module's namespace
type Run = Callable[..., subprocess.CompletedProcess[bytes]]


@dataclass(frozen=True)
class Layout:
    """Where things are in the checkout: the measured folders the map lists functions for, the
    folders whose .py files name modules below them (src/x/y.py is x.y), the tests folder, and the
    paths whose change runs the full suite"""

    measured: tuple[str, ...] = ("src", "skills", "hooks")
    import_roots: tuple[str, ...] = ("src",)
    tests: str = "tests"
    whole: tuple[str, ...] = (
        "pyproject.toml",
        "uv.lock",
        ".python-version",
        ".github/workflows/ci.yml",
        ".github/workflows/test-map.yml",
    )
    harness: tuple[str, ...] = ("conftest.py", "shards.py", "selection.py", "testmap.py")  # under tests
    # the test modules that check a repository path with Path.exists(), is_file() or is_dir(): a stat
    # raises no audit event, so the map never links them to the path, and rule 5 keeps them for any
    # added, deleted or renamed path (#3904). Each names the paths a text holds, so any move can break it
    existence: tuple[str, ...] = (
        "tests/test_s176_applies_to.py",  # the paths a standing decision's Applies to names
        "tests/test_s176_module_names.py",  # the modules a text names, dotted or by path
    )

    def is_measured(self, path: str) -> bool:
        return any(path.startswith(m + "/") for m in self.measured)

    def in_tests(self, path: str) -> bool:
        return path.startswith(self.tests + "/")

    def is_test_module(self, path: str) -> bool:
        name = posixpath.basename(path)
        return self.in_tests(path) and name.startswith("test_") and name.endswith(".py")

    def whole_suite(self, path: str) -> bool:
        return path in self.whole or path in {f"{self.tests}/{h}" for h in self.harness}

    def module_name(self, path: str) -> str:
        """path's dotted module name: below an import root for src/, from the checkout otherwise"""
        stem = path.removesuffix(".py")
        for root in self.import_roots:
            if stem.startswith(root + "/"):
                stem = stem[len(root) + 1 :]
                break
        parts = stem.split("/")
        if parts[-1] == "__init__":
            parts = parts[:-1]
        return ".".join(parts)


SHIPMILL = Layout()  # this checkout's


@dataclass(frozen=True)
class Checkout:
    """The checkout git runs on, and how it runs"""

    root: Path
    run: Run = subprocess.run

    def git(self, *args: str, given: bytes | None = None) -> subprocess.CompletedProcess[bytes]:
        return self.run(["git", "-C", str(self.root), *args], input=given, capture_output=True, check=False)

    def out(self, *args: str, given: bytes | None = None) -> bytes:
        done = self.git(*args, given=given)
        if done.returncode != 0:
            raise Unusable(f"git {' '.join(args[:3])} failed: {done.stderr.decode(errors='replace').strip()}")
        return done.stdout

    def blobs(self, specs: Sequence[str]) -> list[str | None]:
        """The text of each <rev>:<path>, None for one the commit lacks or that isn't UTF-8"""
        if not specs:
            return []
        out = self.out("cat-file", "--batch", given="".join(f"{s}\n" for s in specs).encode())
        found: list[str | None] = []
        pos = 0
        for _ in specs:
            end = out.index(b"\n", pos)
            header = out[pos:end].split()
            pos = end + 1
            if len(header) != 3 or header[1] != b"blob":
                found.append(None)
                continue
            size = int(header[2])
            try:
                found.append(out[pos : pos + size].decode("utf-8"))
            except UnicodeDecodeError:
                found.append(None)
            pos += size + 1
        return found

    def trees(self, specs: Sequence[str]) -> list[bool]:
        """Whether each <rev>:<path> names a folder"""
        if not specs:
            return []
        out = self.out("cat-file", "--batch-check", given="".join(f"{s}\n" for s in specs).encode())
        return [len(line.split()) == 3 and line.split()[1] == b"tree" for line in out.splitlines()]


class Unusable(Exception):
    """Why the selection can't run: the full suite's cause"""


@dataclass(frozen=True)
class TestMap:
    __test__ = False  # not a pytest class

    commit: str
    tests: list[str]
    files: dict[str, Any]  # per measured file: "tests", and "functions" with name, first, last, tests
    reads: dict[str, dict[str, list[int]]]  # per path, per mode
    listed: dict[str, list[int]]  # per folder
    spawning: list[int]
    git: list[int]
    failed: list[int]


def load(path: Path | None) -> TestMap:
    """The map at path, in the format tests/testmap.py writes; Unusable names why it can't be used"""
    if path is None or not path.is_file():
        raise Unusable(f"no map restored ({path} is missing)" if path is not None else "no map restored")
    try:
        raw = json.loads(gzip.decompress(path.read_bytes()))
    except (OSError, EOFError, ValueError, zlib.error) as e:
        raise Unusable(f"the map doesn't parse: {e}") from e
    if not isinstance(raw, dict):
        raise Unusable(f"the map doesn't parse: a JSON {type(raw).__name__}")
    if raw.get("format") != testmap.FORMAT:
        raise Unusable(f"the map's format is {raw.get('format')!r}, the selector reads {testmap.FORMAT}")
    try:
        found = TestMap(
            commit=raw["commit"],
            tests=raw["tests"],
            files=raw["files"],
            reads=raw["reads"],
            listed=raw["listed"],
            spawning=raw["spawning"],
            git=raw["git"],
            failed=raw["failed"],
        )
        ok = (
            isinstance(found.commit, str)
            and bool(found.commit)
            and isinstance(found.tests, list)
            and all(isinstance(t, str) for t in found.tests)
            and all(isinstance(e, dict) for e in (found.files, found.reads, found.listed))
            and all(isinstance(e, list) for e in (found.spawning, found.git, found.failed))
        )
    except KeyError as e:
        raise Unusable(f"the map doesn't parse: no {e} field") from e
    if not ok:
        raise Unusable("the map doesn't parse: a field of the wrong type")
    return found


@dataclass
class Change:
    """One path the diff changed: A, D, M or R, its old and new names, and its hunks' lines"""

    status: str
    old: str | None
    new: str | None
    old_lines: set[int] = field(default_factory=set)
    new_lines: set[int] = field(default_factory=set)

    @property
    def paths(self) -> list[str]:
        return list(dict.fromkeys(p for p in (self.old, self.new) if p is not None))


def lines(start: int, count: int) -> set[int]:
    """A hunk side's lines; an empty side, an insertion or deletion, counts the lines around it"""
    return {start, start + 1} if count == 0 else set(range(start, start + count))


def changes(checkout: Checkout, commit: str) -> list[Change]:
    """What changed from commit to the checked-out commit, renames detected"""
    raw = checkout.out("diff", "-z", "--name-status", "-M", "--no-ext-diff", commit, "HEAD")
    tokens = [t for t in raw.decode("utf-8", errors="replace").split("\0")]
    if tokens and tokens[-1] == "":
        tokens.pop()
    found: list[Change] = []
    i = 0
    while i < len(tokens):
        kind = tokens[i][:1]
        if kind in ("R", "C"):
            old, new = tokens[i + 1], tokens[i + 2]
            found.append(Change("R", old, new) if kind == "R" else Change("A", None, new))
            i += 3
        else:
            path = tokens[i + 1]
            status = kind if kind in ("A", "D") else "M"  # M, T: a change in place
            found.append(Change(status, None if status == "A" else path, None if status == "D" else path))
            i += 2
    if any(p.endswith(".py") for c in found for p in c.paths):
        hunks(checkout, commit, found)
    return found


def hunks(checkout: Checkout, commit: str, found: list[Change]) -> None:
    """Fill each .py change's old-side and new-side lines from the diff's hunks"""
    patch = checkout.out(
        "-c", "core.quotePath=false", "diff", "--no-color", "--no-ext-diff", "-M", "-U0",
        "--src-prefix=a/", "--dst-prefix=b/", commit, "HEAD", "--", "*.py",
    ).decode("utf-8", errors="replace")  # fmt: skip
    by_old = {c.old: c for c in found if c.old is not None}
    by_new = {c.new: c for c in found if c.new is not None}
    old: str | None = None
    current: Change | None = None
    for line in patch.splitlines():
        if line.startswith("diff --git "):
            old, current = None, None
        elif line.startswith("--- "):
            old = side(line[4:], "a/")
        elif line.startswith("+++ "):
            new = side(line[4:], "b/")
            current = by_new.get(new) if new is not None else None
            if current is None and old is not None:
                current = by_old.get(old)
        elif current is not None and (m := HUNK.match(line)):
            current.old_lines |= lines(int(m[1]), 1 if m[2] is None else int(m[2]))
            current.new_lines |= lines(int(m[3]), 1 if m[4] is None else int(m[4]))


def side(text: str, prefix: str) -> str | None:
    text = text.rstrip("\t")
    if text == "/dev/null":
        return None
    return text.removeprefix(prefix)


# --- the module graph at the map's commit


def bound(stmt: ast.stmt) -> set[str]:
    """The names a module-level statement binds in the module's namespace"""
    found: set[str] = set()
    stack: list[ast.AST] = [stmt]
    while stack:
        n = stack.pop()
        if isinstance(n, ast.FunctionDef | ast.AsyncFunctionDef):
            found.add(n.name)
            stack.extend([*n.decorator_list, n.args, *([n.returns] if n.returns else [])])
            continue
        if isinstance(n, ast.ClassDef):
            found.add(n.name)
            stack.extend([*n.decorator_list, *n.bases, *n.keywords])
            continue
        if isinstance(n, ast.Lambda):
            continue
        if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store):
            found.add(n.id)
        elif isinstance(n, ast.Import):
            found.update(a.asname or a.name.split(".")[0] for a in n.names)
        elif isinstance(n, ast.ImportFrom):
            found.update(a.asname or a.name for a in n.names if a.name != "*")
        elif isinstance(n, ast.ExceptHandler | ast.MatchAs | ast.MatchStar) and n.name:
            found.add(n.name)
        stack.extend(ast.iter_child_nodes(n))
    return found


def span(stmt: ast.stmt) -> tuple[int, int]:
    decorators = getattr(stmt, "decorator_list", [])
    return min([stmt.lineno, *(d.lineno for d in decorators)]), stmt.end_lineno or stmt.lineno


def is_docstring(stmt: ast.stmt, index: int) -> bool:
    return (
        index == 0
        and isinstance(stmt, ast.Expr)
        and isinstance(stmt.value, ast.Constant)
        and isinstance(stmt.value.value, str)
    )


def function_nodes(tree: ast.AST) -> dict[tuple[str, int, int], ast.FunctionDef | ast.AsyncFunctionDef]:
    """Each function by the (qualified name, first line, last line) tests/testmap.py names it with"""
    found: dict[tuple[str, int, int], ast.FunctionDef | ast.AsyncFunctionDef] = {}

    def visit(node: ast.AST, prefix: str) -> None:
        for child in ast.iter_child_nodes(node):
            if isinstance(child, ast.FunctionDef | ast.AsyncFunctionDef):
                first = min([child.lineno, *(d.lineno for d in child.decorator_list)])
                found[prefix + child.name, first, child.end_lineno or child.lineno] = child
                visit(child, f"{prefix}{child.name}.<locals>.")
            elif isinstance(child, ast.ClassDef):
                visit(child, f"{prefix}{child.name}.")
            else:
                visit(child, prefix)

    visit(tree, "")
    return found


def parse(source: str | None) -> ast.Module | None:
    if source is None:
        return None
    try:
        return ast.parse(source)
    except SyntaxError, ValueError:
        return None


def header_end(node: ast.FunctionDef | ast.AsyncFunctionDef) -> int:
    """The last line of a def's header: its def line, defaults and annotations"""
    args = node.args
    parts: list[ast.expr | None] = [
        *args.defaults,
        *args.kw_defaults,
        node.returns,
        *(a.annotation for a in (*args.posonlyargs, *args.args, *args.kwonlyargs, args.vararg, args.kwarg) if a),
    ]
    return max([node.lineno, *(p.end_lineno or p.lineno for p in parts if p is not None)])


def classes_of(body: Sequence[ast.stmt]) -> set[str]:
    """The classes a module's body defines in its namespace, inside an if, try or with too"""
    found: set[str] = set()
    for stmt in body:
        if isinstance(stmt, ast.ClassDef):
            found.add(stmt.name)
        elif isinstance(stmt, ast.If | ast.With | ast.AsyncWith | ast.For | ast.While):
            found |= classes_of([*stmt.body, *getattr(stmt, "orelse", [])])
        elif isinstance(stmt, ast.Try | ast.TryStar):
            handlers = [s for h in stmt.handlers for s in h.body]
            found |= classes_of([*stmt.body, *handlers, *stmt.orelse, *stmt.finalbody])
    return found


@dataclass
class Unit:
    """A module-level statement: its lines, the names it loads while it runs (its functions'
    bodies left out), and, read when needed, the names it binds"""

    stmt: ast.stmt
    docstring: bool
    loads: set[Sym]
    _bound: set[str] | None = None

    @property
    def function(self) -> bool:
        return isinstance(self.stmt, ast.FunctionDef | ast.AsyncFunctionDef)

    @property
    def bound(self) -> set[str]:
        if self._bound is None:
            self._bound = {"__doc__"} if self.docstring else bound(self.stmt)
        return self._bound


@dataclass
class Module:
    name: str
    path: str
    tree: ast.Module
    aliases: dict[str, str] = field(default_factory=dict)  # a local name for a module
    imports: set[str] = field(default_factory=set)  # the known modules it imports, its packages included
    froms: list[tuple[str, str, str]] = field(default_factory=list)  # (local, module, name) of a from-import
    stars: set[str] = field(default_factory=set)  # the modules it star-imports
    units: list[Unit] = field(default_factory=list)
    lines: list[int] = field(default_factory=list)  # the line of each name it loads, in order
    names: list[Sym] = field(default_factory=list)  # each name it loads, as lines orders them
    in_body: bytearray = field(default_factory=bytearray)  # by line: 1 inside a function's body
    everything: set[Sym] = field(default_factory=set)  # every name its code loads

    @property
    def package(self) -> str:
        return self.name if self.path.endswith("__init__.py") else self.name.rpartition(".")[0]

    @property
    def classes(self) -> set[str]:
        return classes_of(self.tree.body)

    def between(self, first: int, last: int, outside_bodies: bool = False) -> set[Sym]:
        """The names loaded on lines first to last, those inside a function's body left out when asked"""
        lo, hi = bisect.bisect_left(self.lines, first), bisect.bisect_right(self.lines, last)
        if not outside_bodies:
            return set(self.names[lo:hi])
        body = self.in_body
        return {self.names[i] for i in range(lo, hi) if not (self.lines[i] < len(body) and body[self.lines[i]])}


class Graph:
    """The measured and tests/ modules at the map's commit: who imports whom, and what each
    module-level statement and each function loads"""

    def __init__(self, sources: dict[str, str], layout: Layout) -> None:
        self.layout = layout
        named = {path: layout.module_name(path) for path in sources}
        self.known = set(named.values())
        stems: defaultdict[str, list[str]] = defaultdict(list)
        for path, name in named.items():
            if not any(path.startswith(r + "/") for r in layout.import_roots) and not layout.in_tests(path):
                stems[name.rsplit(".", 1)[-1]].append(name)
        # a skill's script imports the guard beside it by its bare name (spec 148)
        self.stems = {s: names[0] for s, names in stems.items() if len(names) == 1 and s not in self.known}
        self.known |= set(self.stems)
        self.modules: dict[str, Module] = {}
        self.by_path: dict[str, Module] = {}
        paused = gc.isenabled()
        gc.disable()  # the trees are millions of objects that hold no cycle to collect
        try:
            for path, source in sources.items():
                tree = parse(source) or ast.Module(body=[], type_ignores=[])
                module = Module(named[path], path, tree)
                self.modules[module.name] = module
                self.by_path[path] = module
                self.read(module, source.count("\n") + 2)
        finally:
            if paused:
                gc.enable()
        self.function_loads: dict[str, dict[tuple[str, int, int], set[Sym]]] = {}

    def real(self, name: str) -> str:
        return self.stems.get(name, name)

    def absolute(self, module: Module, level: int, target: str | None) -> str | None:
        if level == 0:
            return target
        parts = module.package.split(".") if module.package else []
        if level - 1 > len(parts):
            return None
        base = parts[: len(parts) - (level - 1)]
        return ".".join([*base, *([target] if target else [])])

    def add_import(self, module: Module, name: str) -> None:
        parts = name.split(".")
        for n in range(1, len(parts) + 1):
            prefix = self.real(".".join(parts[:n]))
            if prefix in self.known and prefix != module.name:
                module.imports.add(prefix)

    def read(self, module: Module, length: int) -> None:
        """One walk of module's tree: its imports, the names it loads by line, its function bodies'
        lines; then its module-level statements"""
        self.add_import(module, module.name.rpartition(".")[0])  # a module runs its packages first
        module.in_body = bytearray(length)
        loaded: list[tuple[int, Sym]] = []
        attributes: list[ast.Attribute] = []
        for node in ast.walk(module.tree):
            kind = type(node)
            if kind is ast.Name:
                if type(node.ctx) is ast.Load:  # type: ignore[attr-defined]
                    loaded.append((node.lineno, (module.name, node.id)))  # type: ignore[attr-defined]
            elif kind is ast.Attribute:
                attributes.append(node)  # type: ignore[arg-type]
            elif kind is ast.FunctionDef or kind is ast.AsyncFunctionDef:
                self.mark_body(module, node)  # type: ignore[arg-type]
            elif kind is ast.Import:
                self.read_import(module, node)  # type: ignore[arg-type]
            elif kind is ast.ImportFrom:
                self.read_import_from(module, node)  # type: ignore[arg-type]
        for attribute in attributes:
            sym = self.attribute(module, attribute)
            if sym is not None:
                loaded.append((attribute.lineno, sym))
        loaded.sort(key=lambda pair: pair[0])
        module.lines = [line for line, _ in loaded]
        module.names = [sym for _, sym in loaded]
        module.everything = set(module.names)
        for index, stmt in enumerate(module.tree.body):
            first, last = span(stmt)
            module.units.append(Unit(stmt, is_docstring(stmt, index), module.between(first, last, outside_bodies=True)))

    @staticmethod
    def mark_body(module: Module, node: ast.FunctionDef | ast.AsyncFunctionDef) -> None:
        start = max(node.body[0].lineno, header_end(node) + 1)
        end = min(node.end_lineno or node.lineno, len(module.in_body) - 1)
        if start <= end:
            module.in_body[start : end + 1] = b"\x01" * (end + 1 - start)

    def read_import(self, module: Module, node: ast.Import) -> None:
        for a in node.names:
            if a.asname:
                module.aliases[a.asname] = self.real(a.name)
            else:
                top = a.name.split(".")[0]
                module.aliases[top] = self.real(top)
            self.add_import(module, a.name)

    def read_import_from(self, module: Module, node: ast.ImportFrom) -> None:
        base = self.absolute(module, node.level, node.module)
        if base is None:
            return
        base = self.real(base)
        self.add_import(module, base)
        for a in node.names:
            if a.name == "*":
                module.stars.add(base)
                continue
            full = f"{base}.{a.name}" if base else a.name
            local = a.asname or a.name
            if full in self.known:
                module.aliases[local] = full
                self.add_import(module, full)
            else:
                module.froms.append((local, base, a.name))

    def attribute(self, module: Module, node: ast.Attribute) -> Sym | None:
        """module.attr's name, through the aliases module holds: alias.X is X of the module it names"""
        chain: list[str] = []
        value: ast.expr = node
        while isinstance(value, ast.Attribute):
            chain.append(value.attr)
            value = value.value
        if not isinstance(value, ast.Name) or value.id not in module.aliases:
            return None
        target = module.aliases[value.id]
        for attr in reversed(chain):
            deeper = f"{target}.{attr}"
            if deeper not in self.known:
                return target, attr
            target = deeper
        return None

    def functions(self, path: str) -> dict[tuple[str, int, int], set[Sym]]:
        """What each function of the file at path loads: its body, defaults, decorators and annotations"""
        if path not in self.function_loads:
            module = self.by_path.get(path)
            self.function_loads[path] = (
                {} if module is None else {key: module.between(key[1], key[2]) for key in function_nodes(module.tree)}
            )
        return self.function_loads[path]

    def follow(self, changed: set[Sym]) -> set[Sym]:
        """changed with every name derived from it: an import or re-export of it, a module-level
        statement whose run loads it, a class whose body, bases or decorators load it"""
        found = set(changed)
        grew = True
        while grew:
            grew = False
            for module in self.modules.values():
                derived: set[Sym] = set()
                for local, source, name in module.froms:
                    if (source, name) in found:
                        derived.add((module.name, local))
                for star in module.stars:
                    derived.update((module.name, n) for m, n in found if m == star and not n.startswith("_"))
                for unit in module.units:
                    if not unit.loads.isdisjoint(found) and not unit.function:
                        derived.update((module.name, n) for n in unit.bound)
                if not derived <= found:
                    found |= derived
                    grew = True
        return found

    def calling(self, found: set[Sym]) -> set[str]:
        """The modules a module-level statement binding no name runs in with one of found loaded:
        a bare call at import (register(NAME, f)) whose effect a changed name changes"""
        return {
            module.name
            for module in self.modules.values()
            for unit in module.units
            if not unit.loads.isdisjoint(found) and not unit.function and not unit.docstring and not unit.bound
        }

    def importers(self, names: set[str], through: Callable[[Module], bool]) -> set[str]:
        """names and every module through admits that imports one of them, directly or through
        others it admits"""
        found = set(names)
        grew = True
        while grew:
            grew = False
            for module in self.modules.values():
                if module.name not in found and through(module) and not module.imports.isdisjoint(found):
                    found.add(module.name)
                    grew = True
        return found

    def reach(self, start: str, through: Callable[[Module], bool]) -> set[str]:
        """The modules start imports, directly or through the modules through admits"""
        found: set[str] = set()
        todo = [start]
        while todo:
            module = self.modules.get(todo.pop())
            if module is None:
                continue
            for name in module.imports - found:
                found.add(name)
                if name in self.modules and through(self.modules[name]):
                    todo.append(name)
        return found


# --- the selection


@dataclass
class Selection:
    """Which collected tests run, and why: each kept test's first rule and what is behind it"""

    total: int
    kept: dict[str, tuple[str, str]]  # nodeid: (rule, the path or function behind it)
    cause: str | None = None  # the full suite's cause
    commit: str = ""
    behind: int | None = None
    changed: tuple[str, ...] = ()
    counts: dict[str, int] = field(default_factory=dict)  # tests each rule holds for
    always: int = 0

    def summary(self) -> str:
        if self.cause is not None:
            return f"test selection: full suite: {self.cause}"
        share = 100 * len(self.kept) / self.total if self.total else 0
        behind = "?" if self.behind is None else str(self.behind)
        changed = ", ".join(self.changed) if self.changed else "none"
        rules = ", ".join(f"{rule} {self.counts.get(rule, 0)}" for rule in RULES[:-1])
        return (
            f"test selection: map {self.commit[:12]}, {behind} commit{'' if self.behind == 1 else 's'} behind; "
            f"changed: {changed}; "
            f"kept {len(self.kept)} of {self.total} tests ({share:.0f}%): {rules}; always-run {self.always}"
        )

    def details(self) -> list[str]:
        return [f"kept {nodeid}: {rule}, {why}" for nodeid, (rule, why) in self.kept.items()]


def full(nodeids: Sequence[str], cause: str, commit: str = "") -> Selection:
    return Selection(len(nodeids), {n: ("full suite", cause) for n in nodeids}, cause, commit)


def select(map_path: Path | None, nodeids: Sequence[str], checkout: Checkout, layout: Layout = SHIPMILL) -> Selection:
    """The tests of nodeids the diff from the map's commit to the checked-out commit can reach, or
    every one, naming why, when the map can't be used or the diff touches what every test runs"""
    try:
        found = load(map_path)
        ancestor = checkout.git("merge-base", "--is-ancestor", found.commit, "HEAD")
        if ancestor.returncode != 0:
            raise Unusable(f"the map's commit {found.commit[:12]} is not an ancestor of the checked-out commit")
        behind = int(checkout.out("rev-list", "--count", f"{found.commit}..HEAD").decode().strip() or 0)
        diff = changes(checkout, found.commit)
        try:
            return Selector(found, diff, nodeids, checkout, layout).run(behind)
        except (KeyError, IndexError, TypeError, AttributeError, ValueError) as e:  # an entry of the wrong shape
            raise Unusable(f"the map doesn't parse: {e!r}") from e
    except Unusable as e:
        return full(nodeids, str(e))


class Selector:
    def __init__(
        self, found: TestMap, diff: list[Change], nodeids: Sequence[str], checkout: Checkout, layout: Layout
    ) -> None:
        self.map = found
        self.diff = diff
        self.nodeids = list(nodeids)
        self.collected = set(nodeids)
        self.checkout = checkout
        self.layout = layout
        self.by_module: defaultdict[str, list[str]] = defaultdict(list)
        for nodeid in self.nodeids:
            self.by_module[nodeid.split("::", 1)[0]].append(nodeid)
        self.held: dict[str, dict[str, str]] = {rule: {} for rule in RULES}
        self._graph: Graph | None = None

    # each rule's keep

    def keep(self, rule: str, nodeids: Iterable[str], why: str) -> None:
        held = self.held[rule]
        for nodeid in nodeids:
            if nodeid in self.collected and nodeid not in held:
                held[nodeid] = why

    def keep_indexes(self, rule: str, indexes: Iterable[int], why: str) -> None:
        tests = self.map.tests
        self.keep(rule, (tests[i] for i in indexes if 0 <= i < len(tests)), why)

    def keep_module(self, rule: str, path: str, why: str) -> None:
        self.keep(rule, self.by_module.get(path, ()), why)

    # what the checkout holds

    def graph(self) -> Graph:
        """Every measured and tests/ module at the map's commit"""
        if self._graph is None:
            roots = [*self.layout.measured, self.layout.tests]
            listed = self.checkout.out("ls-tree", "-r", "-z", "--name-only", self.map.commit, "--", *roots)
            paths = [p for p in listed.decode("utf-8", errors="replace").split("\0") if p.endswith(".py")]
            texts = self.checkout.blobs([f"{self.map.commit}:{p}" for p in paths])
            self._graph = Graph({p: t for p, t in zip(paths, texts, strict=True) if t is not None}, self.layout)
        return self._graph

    def sources(self, rev: str, paths: Sequence[str]) -> dict[str, str | None]:
        return dict(zip(paths, self.checkout.blobs([f"{rev}:{p}" for p in paths]), strict=True))

    # the run

    def run(self, behind: int) -> Selection:
        changed = tuple(sorted({p for c in self.diff for p in c.paths}))
        cause = self.whole_cause(changed)
        if cause is not None:
            return replace_cause(full(self.nodeids, cause, self.map.commit), behind, changed)
        self.functions_and_names()
        self.test_modules_and_helpers()
        self.reads()
        self.always()
        kept: dict[str, tuple[str, str]] = {}
        for nodeid in self.nodeids:
            for rule in RULES:
                why = self.held[rule].get(nodeid)
                if why is not None:
                    kept[nodeid] = (rule, why)
                    break
        counts = {rule: len(self.held[rule]) for rule in RULES}
        return Selection(
            len(self.nodeids), kept, None, self.map.commit, behind, changed, counts, len(self.held["always"])
        )

    def whole_cause(self, changed: Sequence[str]) -> str | None:
        layout = self.layout
        for path in changed:
            if layout.whole_suite(path):
                return f"the diff touches {path}"
        for path in changed:
            if path.endswith(".py") and not (layout.is_measured(path) or layout.in_tests(path)):
                folders = ", ".join(f"{m}/" for m in layout.measured)
                return f"the diff touches {path}, a .py file outside {folders} and {layout.tests}/"
        helpers = [p for p in changed if layout.in_tests(p) and p.endswith(".py") and not layout.is_test_module(p)]
        if helpers:
            graph = self.graph()
            conftest = layout.module_name(f"{layout.tests}/conftest.py")
            reached = graph.reach(conftest, lambda m: layout.in_tests(m.path))
            for path in helpers:
                if layout.module_name(path) in reached:
                    return f"the diff touches {path}, which {layout.tests}/conftest.py imports"
        return None

    def functions_and_names(self) -> None:
        """Rules 1 and 2 over the measured .py files the diff changed"""
        layout = self.layout
        py = [c for c in self.diff if any(p.endswith(".py") and layout.is_measured(p) for p in c.paths)]
        if not py:
            return
        olds = [c.old for c in py if c.old is not None and c.old.endswith(".py")]
        news = [c.new for c in py if c.new is not None and c.new.endswith(".py") and c.status == "M"]
        old_text = self.sources(self.map.commit, olds)
        new_text = self.sources("HEAD", news)
        names: set[Sym] = set()
        wide: dict[str, str] = {}  # path: why every test depending on it runs
        for change in py:
            if change.status in ("D", "R") and change.old is not None and change.old.endswith(".py"):
                wide[change.old] = f"{change.old} {'deleted' if change.status == 'D' else 'renamed'}"
            if change.status != "M" or change.old is None:
                continue
            path = change.old
            old = old_text.get(path)
            self.functions_changed(path, old, change.old_lines)
            module = layout.module_name(path)
            for source, changed_lines in ((old, change.old_lines), (new_text.get(path), change.new_lines)):
                found, nameless = module_level(source, changed_lines)
                names.update((module, n) for n in found)
                if nameless:
                    wide[path] = f"a module-level change binding no name in {path}"
        if names:
            self.names_changed(names)
        for path, why in wide.items():
            self.depending(path, why)

    def functions_changed(self, path: str, source: str | None, changed_lines: set[int]) -> None:
        """Rule 1: the tests the map lists under the innermost function holding each changed line,
        and under the function whose body runs a changed decorator or def line"""
        entry = self.map.files.get(path)
        if not isinstance(entry, dict):
            return
        listed = {(f["name"], f["first"], f["last"]): f["tests"] for f in entry.get("functions", [])}
        try:
            scopes = testmap.Scopes.of(source) if source is not None else None
        except SyntaxError, ValueError:
            scopes = None
        spans = [(f["name"], f["first"], f["last"]) for f in entry.get("functions", [])]
        if scopes is not None:
            spans = [(f.name, f.first, f.last) for f in scopes.functions]
        for line in sorted(changed_lines):
            held = [k for k in spans if k[1] <= line <= k[2]]
            keys = set()
            if held:
                keys.add(min(held, key=lambda k: k[2] - k[1]))
            owner = scopes.owner[line] if scopes is not None and 0 < line < len(scopes.owner) else None
            if scopes is not None and owner is not None:  # a changed def line of an inner function runs in its owner
                f = scopes.functions[owner]
                keys.add((f.name, f.first, f.last))
            for key in keys:
                self.keep_indexes("function", listed.get(key, ()), f"{path}::{key[0]}")

    def names_changed(self, changed: set[Sym]) -> None:
        """Rule 2: the tests that ran a function loading a changed or derived name, that ran a
        method of a changed or derived class, and every test of a test module loading one"""
        graph = self.graph()
        layout = self.layout
        derived = graph.follow(changed)
        shown = ", ".join(sorted(f"{m}.{n}" for m, n in changed))
        for path, entry in self.map.files.items():
            if not isinstance(entry, dict):
                continue
            module = graph.by_path.get(path)
            loads = graph.functions(path)
            classes = set() if module is None else {c for c in module.classes if (module.name, c) in derived}
            for f in entry.get("functions", []):
                key = (f["name"], f["first"], f["last"])
                hit = not loads.get(key, set()).isdisjoint(derived)
                if not hit and classes:
                    hit = f["name"].split(".", 1)[0] in classes and "." in f["name"]
                if hit:
                    self.keep_indexes("name", f["tests"], f"{shown}, loaded by {path}::{f['name']}")
        helpers: set[str] = set()
        for module in graph.modules.values():
            if not layout.in_tests(module.path) or module.everything.isdisjoint(derived):
                continue
            if layout.is_test_module(module.path):
                self.keep_module("name", module.path, f"{shown}, loaded by {module.path}")
            helpers.add(module.name)  # a test module is imported for its fixtures and fakes too
        if helpers:
            self.through_helpers("name", helpers, f"{shown}, loaded by a helper")
        for name in sorted(graph.calling(derived)):  # a bare call loading one: every test of its file
            path = graph.modules[name].path
            if layout.is_measured(path):
                self.depending(path, f"{shown}, loaded by a module-level statement binding no name in {path}")

    def depending(self, path: str, why: str) -> None:
        """Rule 2's wide keep: every test that ran a line of path or of a measured module importing
        it, directly or through others, and every test whose test module imports any of them"""
        graph = self.graph()
        layout = self.layout
        start = layout.module_name(path)
        if start not in graph.modules:
            return
        reach = graph.importers({start}, lambda m: layout.is_measured(m.path))
        for name in reach:
            entry = self.map.files.get(graph.modules[name].path)
            if isinstance(entry, dict):
                self.keep_indexes("name", entry.get("tests", []), why)
        self.through_helpers("name", reach, why)

    def through_helpers(self, rule: str, names: set[str], why: str) -> None:
        """Every test of a test module importing one of names, directly or through other tests/
        modules, test modules included (from .test_app import REPO); and every test below a
        conftest.py that is one of names or imports one, since its fixtures serve tests that
        never import it"""
        graph = self.graph()
        layout = self.layout
        for module in graph.modules.values():
            if layout.in_tests(module.path) and posixpath.basename(module.path) == "conftest.py":
                imported = {module.name} | graph.reach(module.name, lambda m: layout.in_tests(m.path))
                if not imported.isdisjoint(names):
                    folder = posixpath.dirname(module.path) + "/"
                    for path, nodeids in self.by_module.items():
                        if path.startswith(folder):
                            self.keep(rule, nodeids, why)
                continue
            if not layout.is_test_module(module.path):
                continue
            imported = graph.reach(module.name, lambda m: layout.in_tests(m.path))
            if not imported.isdisjoint(names):
                self.keep_module(rule, module.path, why)

    def test_modules_and_helpers(self) -> None:
        """Rules 3 and 4"""
        layout = self.layout
        helpers: dict[str, str] = {}
        for change in self.diff:
            for path in change.paths:
                if layout.is_test_module(path):
                    self.keep_module("test module", path, path)
                    helpers[layout.module_name(path)] = path  # and the test modules importing it
                elif layout.in_tests(path) and posixpath.basename(path) == "conftest.py":
                    folder = posixpath.dirname(path) + "/"
                    for module, nodeids in self.by_module.items():
                        if module.startswith(folder):
                            self.keep("helper", nodeids, path)
                elif layout.in_tests(path) and path.endswith(".py"):
                    helpers[layout.module_name(path)] = path
        for name, path in helpers.items():
            self.through_helpers("helper", {name}, path)

    def reads(self) -> None:
        """Rule 5"""
        reads = self.map.reads
        for change in self.diff:
            for path in change.paths:
                for indexes in reads.get(path, {}).values():
                    self.keep_indexes("read", indexes, path)
                if change.status == "M":
                    continue
                for module in self.layout.existence:
                    self.keep_module("read", module, f"{module} checks repository paths exist, {path} {change.status}")
                folder = posixpath.dirname(path) or "."
                for listed in self.folders(folder):
                    self.keep_indexes(
                        "read", self.map.listed.get(listed, []), f"{listed}/ listed, {path} {change.status}"
                    )
                for read, modes in reads.items():
                    if (posixpath.dirname(read) or ".") == folder:
                        for indexes in modes.values():
                            self.keep_indexes("read", indexes, f"{read} read, {path} {change.status}")

    def folders(self, folder: str) -> list[str]:
        """The folders whose listing a path added to or gone from folder changes: folder and, up the
        tree, each parent of a folder that it creates or empties, to the first held at both the
        map's commit and HEAD (skills/new/SKILL.md added lists anew in skills)"""
        chain = [folder]
        while chain[-1] != ".":
            chain.append(posixpath.dirname(chain[-1]) or ".")
        steps = chain[:-1]
        held = self.checkout.trees([f"{rev}:{f}" for f in steps for rev in (self.map.commit, "HEAD")])
        for index in range(len(steps)):
            if held[2 * index] and held[2 * index + 1]:
                return chain[: index + 1]
        return chain

    def always(self) -> None:
        """Rule 6"""
        self.keep_indexes("always", self.map.spawning, "it spawned a Python interpreter, shipmill, uv or uvx")
        self.keep_indexes("always", self.map.git, "it ran git on the checkout")
        self.keep_indexes("always", self.map.failed, "it failed in the map's run")
        known = set(self.map.tests)
        with_data: set[int] = set()
        for entry in self.map.files.values():
            if isinstance(entry, dict):
                with_data.update(entry.get("tests", []))
        for modes in self.map.reads.values():
            for indexes in modes.values():
                with_data.update(indexes)
        for indexes in self.map.listed.values():
            with_data.update(indexes)
        with_data.update(self.map.spawning)
        with_data.update(self.map.git)
        recorded = {self.map.tests[i] for i in with_data if 0 <= i < len(self.map.tests)}
        self.keep("always", (n for n in self.nodeids if n not in known), "not in the map")
        self.keep("always", (n for n in self.nodeids if n in known and n not in recorded), "no data in the map")


def replace_cause(selection: Selection, behind: int, changed: tuple[str, ...]) -> Selection:
    selection.behind = behind
    selection.changed = changed
    return selection


def module_level(source: str | None, changed_lines: set[int]) -> tuple[set[str], bool]:
    """The names bound by the module-level statements holding a changed line outside every
    function body, and whether one of them binds none"""
    if source is None or not changed_lines:
        return set(), False
    tree = parse(source)
    if tree is None:
        return set(), True  # a file that doesn't parse can't say what it binds
    scopes = testmap.Scopes.of(source)
    names: set[str] = set()
    nameless = False
    for index, stmt in enumerate(tree.body):
        first, last = span(stmt)
        hit = [n for n in changed_lines if first <= n <= last and (n >= len(scopes.owner) or scopes.owner[n] is None)]
        if not hit:
            continue
        found = {"__doc__"} if is_docstring(stmt, index) else bound(stmt)
        if found:
            names |= found
        else:
            nameless = True
    return names, nameless


# --- a selection miss (spec 164 section 3)

MISS = "selection miss"
NO_MISS = "no selection miss"
LAST_FAILED = Path(".pytest_cache/v/cache/lastfailed")  # where pytest's cache keeps the run's failures


def misses(
    map_path: Path, parent: str, failed: Sequence[str], checkout: Checkout, layout: Layout = SHIPMILL
) -> list[str]:
    """What a failed run on main prints (S-164-17): `selection miss: <test id>` for each failed test
    the selection from parent's map to the checked-out commit would have left out, else `no
    selection miss`; `selection miss: unknown, ...` when parent has no usable map. A diff that runs
    the full suite leaves nothing out"""
    if not map_path.is_file():
        return [f"{MISS}: unknown, no map for {parent}"]
    try:
        found = load(map_path)
        if found.commit != parent:
            raise Unusable(f"the map restored is of {found.commit}, not of {parent}")
        try:
            chosen = Selector(found, changes(checkout, found.commit), failed, checkout, layout).run(1)
        except (KeyError, IndexError, TypeError, AttributeError, ValueError) as e:
            raise Unusable(f"the map doesn't parse: {e!r}") from e
    except Unusable as e:
        return [f"{MISS}: unknown, {e}"]
    left = [nodeid for nodeid in dict.fromkeys(failed) if nodeid not in chosen.kept]
    return [f"{MISS}: {nodeid}" for nodeid in left] or [NO_MISS]


def last_failed(path: Path) -> list[str]:
    """The test ids pytest's cache recorded as failed, in its order; none when it recorded none"""
    try:
        recorded = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return []
    return [str(nodeid) for nodeid in recorded] if isinstance(recorded, dict) else []


def main(argv: Sequence[str] | None = None, root: Path = testmap.ROOT) -> int:
    parser = argparse.ArgumentParser(prog="python -m tests.selection", description="Test selection (spec 164)")
    commands = parser.add_subparsers(dest="command", required=True)
    missed = commands.add_parser("miss", help="name each failed test the selection from the parent's map left out")
    missed.add_argument("--parent", required=True, help="the checked-out commit's parent, the map's commit")
    missed.add_argument(
        "--failed", type=Path, default=None, help=f"pytest's record of the failed tests (default: {LAST_FAILED})"
    )
    missed.add_argument("map", type=Path, help="the map restored for the parent")
    args = parser.parse_args(argv)
    failed = last_failed(args.failed if args.failed is not None else root / LAST_FAILED)
    for line in misses(args.map, args.parent, failed, Checkout(root)):
        print(line)
    return 0


# --- the pytest plugin


def add_option(parser: pytest.Parser) -> None:
    parser.addoption(
        OPTION,
        default=None,
        metavar="MAP",
        help="run only the tests the diff from MAP's commit can reach, or all when MAP can't be used (spec 164)",
    )


def configure(config: pytest.Config, root: Path = testmap.ROOT, layout: Layout = SHIPMILL) -> None:
    """Under --test-map-select, register the Plugin; otherwise do nothing"""
    path = config.getoption(OPTION)
    if path is None:
        return
    config.pluginmanager.register(Plugin(config, Path(path), Checkout(root), layout), "test-map-select")


class Plugin:
    """Selects the collected tests before --shard splits them, prints the summary before the tests
    (under xdist, the controller prints what the first worker wrote), and passes a shard that keeps
    no test"""

    def __init__(self, config: pytest.Config, path: Path, checkout: Checkout, layout: Layout) -> None:
        self.config = config
        self.path = path
        self.checkout = checkout
        self.layout = layout
        self.selection: Selection | None = None
        self.shard_kept: int | None = None
        self.printed = False
        self.folder: str | None = None  # the controller's, for its workers' summaries

    @pytest.hookimpl(tryfirst=True)
    def pytest_collection_modifyitems(self, config: pytest.Config, items: list[pytest.Item]) -> None:
        self.selection = select(self.path, [item.nodeid for item in items], self.checkout, self.layout)
        kept = [item for item in items if item.nodeid in self.selection.kept]
        dropped = [item for item in items if item.nodeid not in self.selection.kept]
        if dropped:
            config.hook.pytest_deselected(items=dropped)
        items[:] = kept

    def pytest_collection_finish(self, session: pytest.Session) -> None:
        if self.selection is None:
            return
        self.shard_kept = len(session.items)
        report = self.report()
        workerinput: dict[str, Any] | None = getattr(self.config, "workerinput", None)
        if workerinput is not None:
            folder = workerinput.get(WORKER_KEY)
            if folder:
                target = Path(folder) / f"{workerinput['workerid']}.json"
                temporary = target.with_suffix(".tmp")
                temporary.write_text(json.dumps({"lines": report, "kept": self.shard_kept}), encoding="utf-8")
                os.replace(temporary, target)
            return
        self.write(report)

    def report(self) -> list[str]:
        assert self.selection is not None
        line = self.selection.summary()
        shard = self.config.getoption("--shard", None)
        if shard is not None:
            line += f"; shard {shard} runs {self.shard_kept}"
        verbose = self.config.getoption("verbose", 0)
        details = self.selection.details() if verbose and self.selection.cause is None else []
        return [line, *details]

    def write(self, text: Sequence[str]) -> None:
        if self.printed:
            return
        self.printed = True
        reporter = self.config.pluginmanager.get_plugin("terminalreporter")
        for line in text:
            if reporter is not None:
                reporter.write_line(line)
            else:
                print(line)

    @pytest.hookimpl(optionalhook=True)
    def pytest_configure_node(self, node: Any) -> None:
        if self.folder is None:
            self.folder = tempfile.mkdtemp(prefix="test-map-select-")
        node.workerinput[WORKER_KEY] = self.folder

    @pytest.hookimpl(optionalhook=True)
    def pytest_xdist_node_collection_finished(self, node: Any, ids: Sequence[str]) -> None:
        if self.folder is None:
            return
        target = Path(self.folder) / f"{node.workerinput['workerid']}.json"
        try:
            written = json.loads(target.read_text(encoding="utf-8"))
        except OSError, ValueError:
            return
        self.shard_kept = int(written["kept"])
        self.write(written["lines"])

    @pytest.hookimpl(tryfirst=True)
    def pytest_sessionfinish(self, session: pytest.Session, exitstatus: int) -> None:
        if exitstatus == pytest.ExitCode.NO_TESTS_COLLECTED and self.shard_kept == 0:
            session.exitstatus = pytest.ExitCode.OK
            if getattr(self.config, "workerinput", None) is None:
                self.write_after(EMPTY_SHARD)

    def write_after(self, line: str) -> None:
        reporter = self.config.pluginmanager.get_plugin("terminalreporter")
        if reporter is not None:
            reporter.write_line(line)
        else:
            print(line)

    def pytest_unconfigure(self, config: pytest.Config) -> None:
        if self.folder is not None:
            shutil.rmtree(self.folder, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
