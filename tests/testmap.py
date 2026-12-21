"""The test map's recording plugin (spec 164 section 1). tests/conftest.py registers its option and
calls configure; only under --test-map-build does configure import coverage.py, start one
coverage.Coverage for the process (each xdist worker its own), add the audit hook, and register
the Recorder, which writes the process's map part into the option's folder at the session's end.
It observes through coverage.py's contexts and sys.addaudithook alone: nothing the code under test
reads is replaced (D-208)"""

import ast
import functools
import glob
import gzip
import json
import os
import platform
import re
import shlex
import sqlite3
import subprocess
import sys
import uuid
from collections import defaultdict
from collections.abc import Generator, Iterable, Sequence
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any

import pytest

if TYPE_CHECKING:
    import coverage

FORMAT = 1  # the map part's format version
OPTION = "--test-map-build"
ROOT = Path(__file__).resolve().parent.parent  # shipmill's checkout
MEASURED = ("src/shipmill", "skills", "hooks")  # the folders whose functions the map lists, under the root
SKIPPED = frozenset({".git", ".venv", "__pycache__"})  # a path under the root through one of these isn't recorded
SHARED_SCOPES = frozenset({"class", "module", "package", "session"})
EVENTS = frozenset({"open", "os.listdir", "os.scandir", "glob.glob/2", "subprocess.Popen"})
IMPORTING = "<frozen importlib._bootstrap_external>"  # the loader's file: its reads and listings are an import's
PYTHON = re.compile(r"python[0-9.]*(\.exe)?")
SPAWNED = frozenset({"shipmill", "uv", "uvx"})
SHELLS = frozenset({"sh", "bash", "zsh", "dash"})
GIT_OPTIONS_WITH_VALUE = frozenset({"-c", "--git-dir", "--work-tree", "--namespace", "--config-env"})
COVERAGE_SCHEMA = 7  # the coverage.py data file's schema the arcs are read from
QUIET = ["no-data-collected", "module-not-measured", "module-not-imported", "couldnt-parse"]


def add_option(parser: pytest.Parser) -> None:
    parser.addoption(
        OPTION,
        default=None,
        metavar="DIR",
        help="record the test map: write this process's map part into DIR (spec 164)",
    )


def configure(config: pytest.Config, root: Path = ROOT, measured: Sequence[str] = MEASURED) -> None:
    """Under --test-map-build, start recording this process; otherwise do nothing, importing no
    coverage module (S-164-3). xdist's controller runs no test, so it records nothing"""
    folder = config.getoption(OPTION)
    if folder is None:
        return
    workerinput: dict[str, Any] | None = getattr(config, "workerinput", None)
    if workerinput is not None:
        worker = str(workerinput["workerid"])
    elif getattr(config.option, "dist", "no") != "no":
        return
    else:
        worker = "main"
    root = root.resolve()
    dirs = tuple(root / m for m in measured if (root / m).is_dir())
    if not dirs:
        raise pytest.UsageError(f"{OPTION}: none of {', '.join(measured)} is a folder under {root}")
    config.pluginmanager.register(Recorder.start(Path(folder).resolve(), root, dirs, worker), "test-map")


@dataclass(frozen=True)
class Function:
    name: str  # qualified, as f, C.m, f.<locals>.g
    first: int  # its first line, decorators included
    last: int
    body: int  # its body's first line; the lines before it run in the enclosing scope
    parent: int | None  # the index of the function holding it


def functions(source: str) -> list[Function]:
    """source's functions, each before the ones inside it"""
    found: list[Function] = []

    def visit(node: ast.AST, prefix: str, parent: int | None) -> None:
        for child in ast.iter_child_nodes(node):
            if isinstance(child, ast.FunctionDef | ast.AsyncFunctionDef):
                first = min([child.lineno, *(d.lineno for d in child.decorator_list)])
                last = child.end_lineno or child.lineno
                found.append(Function(prefix + child.name, first, last, child.body[0].lineno, parent))
                visit(child, f"{prefix}{child.name}.<locals>.", len(found) - 1)
            elif isinstance(child, ast.ClassDef):
                visit(child, f"{prefix}{child.name}.", parent)
            else:
                visit(child, prefix, parent)

    visit(ast.parse(source), "", None)
    return found


@dataclass(frozen=True)
class Scopes:
    """Which function each line of a file runs in"""

    functions: list[Function]
    owner: list[int | None]  # by line number: the innermost function whose body holds it

    @classmethod
    def of(cls, source: str) -> Scopes:
        found = functions(source)
        owner: list[int | None] = [None] * (source.count("\n") + 2)
        for index, f in enumerate(found):  # an inner function comes later, so it paints over its outer one
            for line in range(f.body, min(f.last, len(owner) - 1) + 1):
                owner[line] = index
        return cls(found, owner)

    def arc(self, start: int, end: int) -> int | None:
        """The innermost function holding both ends of a coverage.py arc, or None when one end runs
        outside every function; a negative end (a code object's entry or exit) is left out, as is a
        decorator or def line, which runs in the enclosing scope"""
        held = [self.owner[n] if n < len(self.owner) else None for n in (start, end) if n > 0]
        if not held or None in held:
            return None
        first, *rest = held
        for other in rest:
            first = self.common(first, other)
        return first

    def common(self, a: int | None, b: int | None) -> int | None:
        chain: set[int] = set()
        while a is not None:
            chain.add(a)
            a = self.functions[a].parent
        while b is not None and b not in chain:
            b = self.functions[b].parent
        return b


def inside(path: str, root: str) -> bool:
    return path == root or path.startswith(root + os.sep)


def checkout_path(raw: object, root: str, cwd: str | None = None) -> str | None:
    """raw's path relative to root when it is under root and outside .git, .venv and __pycache__"""
    if isinstance(raw, int) or raw is None:
        return None
    if not isinstance(raw, str | bytes | os.PathLike):
        return None
    path = os.fsdecode(os.fspath(raw))
    path = os.path.normpath(os.path.join(cwd or os.getcwd(), path))
    if not inside(path, root):
        return None
    relative = path[len(root) + 1 :] or "."
    if SKIPPED.intersection(relative.split(os.sep)):
        return None
    return relative


def globbed(pattern: str) -> str:
    """The folder a glob pattern lists: its parts before the first one holding a wildcard"""
    parts = pattern.split(os.sep)
    fixed = []
    for part in parts:
        if glob.has_magic(part):
            break
        fixed.append(part)
    else:
        fixed = parts[:-1]
    return os.sep.join(fixed) or ("" if not pattern.startswith(os.sep) else os.sep)


def argv(args: object) -> list[str]:
    if isinstance(args, str | bytes | os.PathLike):
        return [os.fsdecode(os.fspath(args))]
    if not isinstance(args, Iterable):
        return []
    return [os.fsdecode(os.fspath(a)) for a in args]


def shell_script(words: Sequence[str]) -> str | None:
    """The script a shell runs with -c, after its own options (bash -eo pipefail -c, sh -ec)"""
    if not words or os.path.basename(words[0]) not in SHELLS:
        return None
    for i, word in enumerate(words[1:-1], 1):
        if re.fullmatch(r"-[a-zA-Z]*c", word):
            return words[i + 1]
    return None


def script_words(script: str) -> list[str]:
    """A shell script's words, split at its operators too, so $(uv ...) and a && git ... show"""
    try:
        return list(shlex.shlex(script, posix=True, punctuation_chars=True))
    except ValueError:
        return script.split()


def spawn_kinds(args: object, cwd: object, root: str) -> frozenset[str]:
    """What a subprocess.Popen audit event spawned: "python" for a Python interpreter, shipmill,
    uv, uvx or a .py file, and "git" for git run on the checkout at root, save init and clone; a
    shell's -c script spawned what any word of it names, so a miss errs toward keeping a test"""
    words = argv(args)
    script = shell_script(words)
    if script is None:
        return command_kinds(words, cwd, root)
    found: set[str] = set()
    tokens = script_words(script)
    for i in range(len(tokens)):
        found |= command_kinds(tokens[i:], cwd, root)
    return frozenset(found)


def command_kinds(words: Sequence[str], cwd: object, root: str) -> frozenset[str]:
    if not words:
        return frozenset()
    program = words[0]
    name = os.path.basename(program)
    if PYTHON.fullmatch(name) or name in SPAWNED or name.endswith(".py") or program == sys.executable:
        return frozenset({"python"})
    if name in ("git", "git.exe") and git_on(words[1:], cwd, root):
        return frozenset({"git"})
    return frozenset()


def git_on(words: Sequence[str], cwd: object, root: str) -> bool:
    """Whether git with these arguments, run in cwd, acts on a repository inside root"""
    where = os.fsdecode(os.fspath(cwd)) if isinstance(cwd, str | bytes | os.PathLike) else os.getcwd()
    i = 0
    while i < len(words):
        word = words[i]
        if word == "-C" and i + 1 < len(words):
            where = os.path.join(where, words[i + 1])
            i += 2
        elif word in GIT_OPTIONS_WITH_VALUE:
            i += 2
        elif word.startswith("-"):
            i += 1
        else:
            break
    if i < len(words) and words[i] in ("init", "clone"):
        return False
    return inside(os.path.normpath(os.path.abspath(where)), root)


def opened_mode(mode: object, flags: object) -> str:
    """The open audit event's mode, or os.open's flags as r or w"""
    if isinstance(mode, str):
        return mode
    if isinstance(flags, int) and flags & (os.O_WRONLY | os.O_RDWR):
        return "w"
    return "r"


def cache_wrappers(measured: Sequence[Path]) -> list[functools._lru_cache_wrapper[Any]]:
    """Every functools.cache or lru_cache wrapper in the namespaces of the loaded modules under
    measured, and in their classes"""
    prefixes = tuple(f"{m}{os.sep}" for m in measured)
    found: dict[int, functools._lru_cache_wrapper[Any]] = {}
    for module in list(sys.modules.values()):
        file = getattr(module, "__file__", None)
        if not isinstance(file, str) or not os.path.realpath(file).startswith(prefixes):
            continue
        for value in list(vars(module).values()):
            members = list(vars(value).values()) if isinstance(value, type) else [value]
            for member in members:
                if isinstance(member, staticmethod | classmethod):
                    member = member.__func__
                if isinstance(member, functools._lru_cache_wrapper):
                    found[id(member)] = member
    return list(found.values())


def case_label(nodeid: str) -> str:
    return f"test:{nodeid}"


def module_label(nodeid: str) -> str:
    return f"module:{nodeid}"


def fixture_label(fixturedef: pytest.FixtureDef[Any]) -> str:
    return f"fixture:{fixturedef.baseid}::{fixturedef.argname}"


def owners(item: pytest.Item) -> set[str]:
    """The contexts whose records go to item: its own, its module's collection, and the setup and
    teardown of each shared fixture its fixturenames name"""
    found = {case_label(item.nodeid)}
    module = item.getparent(pytest.Module)
    if module is not None:
        found.add(module_label(module.nodeid))
    if isinstance(item, pytest.Function):
        defs = item._fixtureinfo.name2fixturedefs
        found.update(
            fixture_label(d) for name in item.fixturenames for d in defs.get(name, ()) if d.scope in SHARED_SCOPES
        )
    return found


def arcs(data_file: Path) -> Iterable[tuple[str, str, int, int]]:
    """(context, file, from, to) of each arc coverage.py saved in data_file"""
    if not data_file.exists():
        return []
    with closing(sqlite3.connect(data_file)) as db:
        (version,) = db.execute("select version from coverage_schema").fetchone()
        if version != COVERAGE_SCHEMA:
            raise RuntimeError(f"{data_file}: coverage.py schema {version}, the test map reads {COVERAGE_SCHEMA}")
        return db.execute(
            "select context.context, file.path, arc.fromno, arc.tono from arc"
            " join file on file.id = arc.file_id join context on context.id = arc.context_id"
        ).fetchall()


def data_file(folder: Path, name: str) -> Path:
    return folder / f".coverage.{name}"


def head_commit(root: Path) -> str | None:
    done = subprocess.run(["git", "-C", str(root), "rev-parse", "HEAD"], capture_output=True, text=True, check=False)
    return done.stdout.strip() if done.returncode == 0 else None


class Span:
    """A shared fixture's teardown under its own context: enter runs before the fixture's own
    finalizers and leave after them, so the context switches back to whatever ran before"""

    def __init__(self, recorder: Recorder, label: str) -> None:
        self.recorder = recorder
        self.label = label
        self.saved: str | None = None
        self.entered = False

    def enter(self) -> None:
        self.saved = self.recorder.owner
        self.entered = True
        self.recorder.switch(self.label)

    def leave(self) -> None:
        if self.entered:
            self.recorder.switch(self.saved)


class Recorder:
    """One process's recording: who owns what runs now (a test, a module being collected, or a
    shared fixture), what each owner ran, read, listed and spawned, and the map part it makes"""

    def __init__(
        self, folder: Path, root: Path, measured: Sequence[Path], name: str, cov: coverage.Coverage, commit: str | None
    ) -> None:
        self.folder = folder
        self.root = str(root)
        self.measured = tuple(measured)
        self.name = name  # the process's own, so xdist workers and shards write apart
        self.cov = cov
        self.data_file = data_file(folder, name)
        self.commit = commit
        self.owner: str | None = None
        self.test: str | None = None  # the test running now
        self.tests: dict[str, set[str]] = {}  # each test run, with its owners
        self.failed: set[str] = set()
        self.reads: defaultdict[str, set[tuple[str, str]]] = defaultdict(set)  # by owner: (path, mode)
        self.listed: defaultdict[str, set[str]] = defaultdict(set)  # by owner: folders
        self.spawned: defaultdict[str, set[str]] = defaultdict(set)  # by owner: "python", "git"
        self.caches: list[functools._lru_cache_wrapper[Any]] = []
        self.errors = 0  # audit events the hook failed to read
        own = checkout_path(folder, self.root, "/")
        self.own = None if own is None else own + os.sep  # the part's folder, when under the root

    @classmethod
    def start(cls, folder: Path, root: Path, measured: Sequence[Path], worker: str) -> Recorder:
        import coverage

        folder.mkdir(parents=True, exist_ok=True)
        name = f"{worker}-{uuid.uuid4().hex[:8]}"
        cov = coverage.Coverage(
            data_file=str(data_file(folder, name)), branch=True, source=[str(m) for m in measured], config_file=False
        )
        cov.set_option("run:core", "ctrace")  # sysmon on 3.14 gives each arc to its first context only
        cov.set_option("run:disable_warnings", QUIET)
        recorder = cls(folder, root, measured, name, cov, head_commit(root))
        cov.start()
        sys.addaudithook(recorder.audit)
        return recorder

    def switch(self, owner: str | None) -> None:
        self.owner = owner
        self.cov.switch_context(owner or "")

    def audit(self, event: str, args: tuple[Any, ...]) -> None:
        owner = self.owner
        if owner is None or event not in EVENTS:
            return
        try:
            if event == "subprocess.Popen":
                kinds = spawn_kinds(args[1], args[2], self.root)
                if kinds:
                    self.spawned[owner].update(kinds)
                return
            if sys._getframe(1).f_code.co_filename == IMPORTING:
                return
            if event == "open":
                path = checkout_path(args[0], self.root)
                if path is not None and not self.ours(path):
                    self.reads[owner].add((path, opened_mode(args[1], args[2])))
                return
            if event == "glob.glob/2":
                pattern, root_dir = os.fsdecode(args[0]), args[2]
                base = os.fsdecode(os.fspath(root_dir)) if root_dir is not None else None
                path = checkout_path(globbed(pattern), self.root, base)
            else:
                path = checkout_path(args[0] if args[0] is not None else ".", self.root)
            if path is not None and not self.ours(path):
                self.listed[owner].add(path)
        except Exception:  # noqa: BLE001  an exception here would fail the call it audits
            self.errors += 1

    def ours(self, path: str) -> bool:
        return self.own is not None and path.startswith(self.own)

    @pytest.hookimpl(wrapper=True)
    def pytest_make_collect_report(self, collector: pytest.Collector) -> Generator[None, Any, Any]:
        module = collector.getparent(pytest.Module) if isinstance(collector, pytest.Module | pytest.Class) else None
        if module is None:
            return (yield)
        saved = self.owner
        self.switch(module_label(module.nodeid))
        try:
            return (yield)
        finally:
            self.switch(saved)

    def pytest_collection_finish(self, session: pytest.Session) -> None:
        self.caches = cache_wrappers(self.measured)

    @pytest.hookimpl(wrapper=True, tryfirst=True)
    def pytest_runtest_protocol(self, item: pytest.Item, nextitem: pytest.Item | None) -> Generator[None, Any, Any]:
        self.tests[item.nodeid] = owners(item)
        for wrapper in self.caches:
            wrapper.cache_clear()
        self.test = item.nodeid
        self.switch(case_label(item.nodeid))
        try:
            return (yield)
        finally:
            self.switch(None)
            self.test = None

    @pytest.hookimpl(wrapper=True)
    def pytest_fixture_setup(
        self, fixturedef: pytest.FixtureDef[Any], request: pytest.FixtureRequest
    ) -> Generator[None, Any, Any]:
        if fixturedef.scope not in SHARED_SCOPES:
            return (yield)
        label = fixture_label(fixturedef)
        if self.test is not None:  # a fixture asked for by getfixturevalue is in no fixturenames
            self.tests[self.test].add(label)
        span = Span(self, label)
        fixturedef.addfinalizer(span.leave)  # finalizers run last first: this one after the fixture's own
        saved = self.owner
        self.switch(label)
        try:
            result = yield
        finally:
            self.switch(saved)
        fixturedef.addfinalizer(span.enter)  # and this one before them
        return result

    def pytest_runtest_logreport(self, report: pytest.TestReport) -> None:
        if report.failed:
            self.failed.add(report.nodeid)

    @pytest.hookimpl(trylast=True)
    def pytest_sessionfinish(self, session: pytest.Session) -> None:
        self.switch(None)
        self.cov.stop()
        self.cov.save()
        part = self.part()
        with gzip.open(self.folder / f"part-{self.name}.json.gz", "wt", encoding="utf-8") as out:
            json.dump(part, out, sort_keys=True)

    def part(self) -> dict[str, Any]:
        """The process's map part: per measured file its functions with the tests that ran each, and
        the tests that ran any of its lines; per path the tests that opened it, by mode; per folder
        the tests that listed it; and the spawning, git-on-checkout and failed tests"""
        import coverage

        ran: defaultdict[str, set[tuple[str, int | None]]] = defaultdict(set)  # by context: (file, function)
        scopes: dict[str, Scopes | None] = {}
        for context, file, start, end in arcs(self.data_file):
            relative = checkout_path(file, self.root, "/")
            if relative is None:
                continue
            if relative not in scopes:
                scopes[relative] = self.scopes(file)
            known = scopes[relative]
            ran[context].add((relative, None if known is None else known.arc(start, end)))
        ids = sorted(self.tests)
        index = {nodeid: i for i, nodeid in enumerate(ids)}
        by_function: defaultdict[tuple[str, int], set[int]] = defaultdict(set)
        by_file: defaultdict[str, set[int]] = defaultdict(set)
        reads: defaultdict[str, defaultdict[str, set[int]]] = defaultdict(lambda: defaultdict(set))
        listed: defaultdict[str, set[int]] = defaultdict(set)
        spawning: set[int] = set()
        git: set[int] = set()
        for nodeid, labels in self.tests.items():
            i = index[nodeid]
            for label in labels:
                for file, function in ran.get(label, ()):
                    by_file[file].add(i)
                    if function is not None:
                        by_function[file, function].add(i)
                for path, mode in self.reads.get(label, ()):
                    reads[path][mode].add(i)
                for path in self.listed.get(label, ()):
                    listed[path].add(i)
                kinds = self.spawned.get(label, set())
                if "python" in kinds:
                    spawning.add(i)
                if "git" in kinds:
                    git.add(i)
        files: dict[str, Any] = {}
        for file, tests in sorted(by_file.items()):
            known = scopes.get(file)
            files[file] = {
                "tests": sorted(tests),
                "functions": [
                    {"name": f.name, "first": f.first, "last": f.last, "tests": sorted(by_function.get((file, n), ()))}
                    for n, f in enumerate(known.functions if known else ())
                ],
            }
        return {
            "format": FORMAT,
            "commit": self.commit,
            "coverage": coverage.__version__,
            "python": platform.python_version(),
            "part": self.name,
            "tests": ids,
            "files": files,
            "reads": {p: {m: sorted(t) for m, t in sorted(modes.items())} for p, modes in sorted(reads.items())},
            "listed": {p: sorted(t) for p, t in sorted(listed.items())},
            "spawning": sorted(spawning),
            "git": sorted(git),
            "failed": sorted(index[n] for n in self.failed if n in index),
            "audit_errors": self.errors,
        }

    @staticmethod
    def scopes(file: str) -> Scopes | None:
        try:
            return Scopes.of(Path(file).read_text(encoding="utf-8"))
        except OSError, SyntaxError, UnicodeDecodeError:
            return None
