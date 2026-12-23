"""Spec 166 section 3: the import test. It reads the imports of every module of the v2 packages,
`views/` included, with an AST walk (type-only imports under `TYPE_CHECKING` and imports
inside functions included), and holds the layer rules of `docs/v2-architecture.md` section 2.

A top-level name is a v2 layer only once it is a package: a flat module of the name is a module of
the old tree, which a v2 module imports through `ALLOWED` alone.

The three lists only shrink: an entry no import uses fails the test. A build pull request that
needs another entry adds it with its reason and the phase that removes it"""

import ast
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from pathlib import Path

import pytest

from shipmill import domain, errors

SRC = Path(__file__).resolve().parent.parent / "src" / "shipmill"

LAYERS = ("domain", "ops", "policy", "forge", "store", "present", "commands", "views")
"""The v2 layers, each a package"""

ALLOWED: tuple[tuple[str, str, tuple[str, ...], str], ...] = (
    (
        "shipmill.domain.triage_states",
        "shipmill.item_rules",
        (),
        "the state table STATES with the triage rules (#3114), 3,473 lines importing a dozen old modules;"
        " lifting it is the state readers' move. Removed by 4.1, the state readers",
    ),
    (
        "shipmill.domain.triage_states",
        "shipmill.state",
        ("triage",),
        "the triage read's script module, which triage_states registers for the skill scripts; cut when"
        " the state readers move. Removed by 4.1, the state readers",
    ),
    (
        "shipmill.domain.watch_row",
        "shipmill.start",
        ("Start", "start_json"),
        "a watch row's start records (S-130-11), whose type and JSON are the start predicate's; removed when those"
        " two move into `domain`, 4.1",
    ),
    *(
        (
            "shipmill.forge.item_facts",
            f"shipmill.{old}",
            (),
            "the per-kind readers of the marks an item's facts carry; each moves with the family that"
            " writes its kind. Removed by 4.1 (readings) and 4.2 (the rest)",
        )
        for old in ("command_marks", "item_marks", "thread_marks", "readings")
    ),
    (
        "shipmill.forge.gh_call",
        "shipmill.gh_call",
        (),
        "gh_call.py's rules hand a gh call with no runner of its own to gh_call.run, which passes the host's"
        " state folder to forge.call (F-5), inside a function as before the lift; removed when the old"
        " tree's callers of gh_call.run call forge.call with the folder, 4.1 to 4.5 (F-8)",
    ),
    (
        "shipmill.policy.decide",
        "shipmill.scripts",
        ("decisions",),
        "the zone table and the decisions log's parser, which `decide.py` read through it (spec 148); R-13 merges"
        " the two [decisions] parsers. Removed by 4.2, asking and deciding",
    ),
    (
        "shipmill.policy.agents",
        "shipmill.cli_command",
        (),
        "the CLI's form a [product] refusal names (#236), the package root's; removed when the hint's form"
        " moves with setup's commands, 4.5",
    ),
    (
        "shipmill.policy.legacy",
        "shipmill.refused",
        (),
        "the old reader's wrapper (spec 166 section 6): `Settings.load` and `.parse`, `AgentsConfig.parse` and"
        " `.load`, `read_prompt` and `SOAK_REMOVED` hand to it inside functions, so `policy/` holds no catalogued"
        " key. Removed by 4.6, with the old reader",
    ),
    (
        "shipmill.commands.states",
        "shipmill.walk",
        ("TIERS",),
        "the walk's tiers, whose sixth lists the kinds `states` prints a row for (S-129-8). Removed by 4.3, the gate",
    ),
    (
        "shipmill.store.gates",
        "shipmill.launchd",
        ("gate_repos", "loaded", "read_job"),
        "the host's gate jobs, read from their plists as `launchd install` writes them; it imports no gate."
        " Removed by 4.5, with setup's `launchd`",
    ),
    (
        "shipmill.commands.states",
        "shipmill.snapshot",
        ("SNAPSHOT", "TIER_6_KEYS", "state_counts"),
        "the readings the gate's snapshot.json keeps, one sample for a gate whose ticks kept no states (S-129-5),"
        " imported inside the function that needs it. Removed by 4.3, with the gate's snapshot",
    ),
    (
        "shipmill.commands.entry",
        "shipmill.cli",
        (),
        "the entry point hands a command that hasn't moved to `cli.run`, imported inside the function so a moved"
        " command never loads it (D-224 (5)). Removed by 4.6, with the old CLI",
    ),
)
"""`(v2 module, old module, names, reason)`: an old flat module a v2 module still imports, each
named with the phase that removes it (spec 166 section 3)"""

RE_ALLOWED: tuple[tuple[str, str], ...] = (
    ("shipmill.domain.codec", "the marker codec: keys' value shapes and the visible lines' templates (M-3)"),
    ("shipmill.domain.grammar", "refs, ids, logins, SHAs, times, dates, owner/name (M-2, R-7)"),
    ("shipmill.domain.closing", "a closing keyword in a commit message or a title (D-79, D-224)"),
    ("shipmill.domain.plan_section", "the `## Plan` heading and the fences of a pull request's body (D-224)"),
    ("shipmill.domain.claim", "the claim ref's commit message, a git object and not GitHub text (C-8)"),
    ("shipmill.domain.eval_suite", "an eval case's path, its commit, and its files' YAML, which no library here reads"),
    ("shipmill.commands.evals_explain", "the eval runner's and its graders' error texts"),
    ("shipmill.domain.version", "version strings (spec 166 section 3)"),
    ("shipmill.store.files", "the cache's file name, its folder's path, `mount`'s lines (S-9)"),
    (
        "shipmill.forge.gh_output",
        "gh's and GitHub's text: a rate limit, a transient failure, a status line, and the words of a gh"
        " call the budget and the kinds read, an endpoint (F-9)",
    ),
    *(
        (
            f"shipmill.policy.{module}",
            f"a value of the config file's own grammar: {kind} (R-1)",
        )
        for module, kind in (
            ("agents", "a role's name, a team"),
            ("autonomy", "an environment's name"),
            ("direction", "a line of `docs/product.md`, a file of its own (spec 024, D-224)"),
            ("downstream", "a downstream's name, its owner/name"),
            ("environments", "an environment's name, a probe's name and path, a health URL, a JSON pointer"),
            ("land_window", "a land window's entry"),
            ("release", "a version line's pattern, a notice's placeholder"),
            ("requires", "a version bound"),
            ("sandbox", "a host, a user, a port"),
            ("schedule", "a lane's window"),
        )
    ),
)
"""`(module, kind of text)`: the v2 modules that import `re`, each naming the kind of text it
reads (spec 166 section 3 and 11.2)"""

TOML_ALLOWED: tuple[tuple[str, str], ...] = ()
"""`(module, reason)`: the v2 modules outside `policy` that import `tomllib` (R-14). Empty"""

MAY_IMPORT: dict[str, frozenset[str]] = {
    "domain": frozenset({"domain"}),
    "policy": frozenset({"domain", "policy"}),
    "ops": frozenset({"domain", "policy", "ops"}),
    "forge": frozenset({"domain", "policy", "forge"}),
    "store": frozenset({"domain", "policy", "store"}),
    "views": frozenset({"domain", "ops", "commands", "views"}),
    "present": frozenset({"present", "views"}),
    "commands": frozenset({"domain", "ops", "policy", "forge", "store", "commands"}),
}
"""The v2 layers each layer may import (spec 166 section 3). `views` imports result types
(`ops`'s, a command's, and the graph's `domain` types) and declares `View`; `present` imports only
its own `Result` and `views.View`, which `PRESENT_NAMES` holds; `commands` never imports `views`,
`present`, `cli` or `gate`, save its entry point (spec 169 section 2, `RUNNER`)"""

RUNNER = "shipmill.commands.entry"
"""The one module of `commands` that prints: it may import `views`, `present` and, through
`ALLOWED`, `cli`"""

NEVER_IN_COMMANDS = ("shipmill.cli", "shipmill.gate")
"""The old modules no command imports, not even through an `ALLOWED` entry (S-169-1)"""

PRESENT_NAMES = frozenset({"View"})
"""The one name `present` may import from `views`"""

DOMAIN_BANNED = ("subprocess", "asyncio.subprocess", "socket", "urllib", "http", "sqlite3", "importlib")
"""What `domain` never imports, nor any module under it (`importlib`, so no import by name gets
round the rest)"""

CLOCK_AND_ENVIRONMENT = frozenset(
    {
        "os.environ",
        "os.environb",
        "os.getenv",
        "os.getenvb",
        "os.system",
        "os.popen",
        "os.fork",
        "time.time",
        "time.time_ns",
        "time.monotonic",
        "time.monotonic_ns",
        "time.perf_counter",
        "time.perf_counter_ns",
        "time.process_time",
        "time.process_time_ns",
        "time.localtime",
        "time.gmtime",
        "time.ctime",
        "time.asctime",
        "time.strftime",
        "datetime.datetime.now",
        "datetime.datetime.utcnow",
        "datetime.datetime.today",
        "datetime.date.today",
    }
)
"""A read of the clock, the environment or a process `domain` never makes, by its full dotted
name: as an import (`from os import environ`) or an attribute through any alias (`os.environ`,
`o.environ` after `import os as o`, `D.now` after `from datetime import datetime as D`)"""

CLOCK_AND_ENVIRONMENT_PREFIXES = ("os.exec", "os.spawn", "os.posix_spawn")
"""The families of process calls named by prefix (`os.execv`, `os.spawnl`)"""


@dataclass(frozen=True)
class Import:
    """One import a v2 module makes: its dotted target and the names it takes from it, empty for
    `import x`"""

    module: str
    target: str
    names: tuple[str, ...]
    line: int


def module_name(root: Path, path: Path) -> str:
    """`shipmill.domain.errors` for `<root>/domain/errors.py`; a package's `__init__.py` is the
    package"""
    parts = path.relative_to(root).with_suffix("").parts
    if parts[-1] == "__init__":
        parts = parts[:-1]
    return ".".join(("shipmill", *parts))


def v2_files(root: Path) -> Iterator[Path]:
    """Every module of the v2 layers under `root`"""
    for layer in LAYERS:
        package = root / layer
        if (package / "__init__.py").is_file():
            yield from sorted(package.rglob("*.py"))


def is_v2(root: Path, top: str) -> bool:
    """Whether `shipmill.<top>` is a v2 layer under `root`: a layer name that is a package"""
    return top in LAYERS and (root / top / "__init__.py").is_file()


def imports(root: Path, path: Path) -> Iterator[Import]:
    """Every import of the module at `path`, at any depth: a function's body and a
    `TYPE_CHECKING` block included. `from shipmill import x` names the module `shipmill.x`, and a
    relative import resolves against the module's package"""
    module = module_name(root, path)
    package = module if path.name == "__init__.py" else module.rpartition(".")[0]
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"), str(path))):
        if isinstance(node, ast.Import):
            for alias in node.names:
                yield Import(module, alias.name, (), node.lineno)
        elif isinstance(node, ast.ImportFrom):
            base = node.module or ""
            if node.level:
                anchor = package.split(".")
                if node.level > len(anchor):
                    raise ValueError(f"{path}:{node.lineno}: a relative import climbs past the shipmill package")
                anchor = anchor[: len(anchor) - (node.level - 1)]
                base = ".".join([*anchor, base]) if base else ".".join(anchor)
            names = tuple(alias.name for alias in node.names)
            if base == "shipmill":
                for name in names:
                    yield Import(module, f"shipmill.{name}", (), node.lineno)
            else:
                yield Import(module, base, names, node.lineno)


def dotted(node: ast.expr) -> tuple[str, ...]:
    """`("dt", "datetime", "now")` for `dt.datetime.now`; empty for anything but names and
    attributes"""
    if isinstance(node, ast.Name):
        return (node.id,)
    if isinstance(node, ast.Attribute):
        owner = dotted(node.value)
        return (*owner, node.attr) if owner else ()
    return ()


def is_clock_read(name: str) -> bool:
    """Whether the full dotted `name` reads the clock, the environment or a process"""
    return name in CLOCK_AND_ENVIRONMENT or name.startswith(CLOCK_AND_ENVIRONMENT_PREFIXES)


def clock_reads(path: Path) -> Iterator[tuple[int, str]]:
    """Each read of the clock or the environment in the module at `path`, as an import of the
    name or an attribute naming it, the attribute's first name resolved through the module's
    import aliases (one table for the whole module, which errs strict)"""
    nodes = list(ast.walk(ast.parse(path.read_text(encoding="utf-8"), str(path))))
    bound: dict[str, str] = {}
    for node in nodes:
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.asname:
                    bound[alias.asname] = alias.name
                else:
                    top = alias.name.partition(".")[0]
                    bound[top] = top
        elif isinstance(node, ast.ImportFrom) and node.module and not node.level:
            for alias in node.names:
                full = f"{node.module}.{alias.name}"
                bound[alias.asname or alias.name] = full
                if is_clock_read(full):
                    yield node.lineno, full
    for node in nodes:
        if isinstance(node, ast.Attribute):
            chain = dotted(node)
            if len(chain) >= 2:
                full = ".".join((bound.get(chain[0], chain[0]), *chain[1:]))
                if is_clock_read(full):
                    yield node.lineno, full


def layer_of(module: str) -> str:
    """`domain` for `shipmill.domain.errors`, `views` for `shipmill.views.base`"""
    return module.split(".")[1]


def under(target: str, roots: Sequence[str]) -> bool:
    """Whether the dotted `target` is one of `roots` or a module under one"""
    return any(target == root or target.startswith(f"{root}.") for root in roots)


def covers(names: tuple[str, ...], imported: tuple[str, ...]) -> bool:
    """Whether an `ALLOWED` entry naming `names` covers an import taking `imported`: an entry with
    no names covers the whole module's import alone, and one with names covers only an import of
    some of them, never the whole module"""
    if not names:
        return not imported
    return bool(imported) and set(imported) <= set(names)


def beyond_results(root: Path, imp: Import) -> str | None:
    """S-169-8: what an import of `commands` takes beyond what its importer may: a view takes
    result types alone, another command those and `read`, by name; None when it is within. The
    package `shipmill.commands` itself holds what every command shares"""
    within = imp.target.split(".")[2:]
    if not within:  # `from shipmill.commands import arguments`, or a command's module taken whole
        if layer_of(imp.module) == "views":
            return "more than a result type of its command's module"
        whole = [name for name in imp.names if (root / "commands" / f"{name}.py").is_file()]
        return f"the module {whole[0]} whole" if whole else None
    if imp.target == RUNNER:
        return "the runner"
    if not imp.names:
        return "the module whole"
    beyond = [name for name in imp.names if not is_type_name(name)]
    if layer_of(imp.module) == "commands":
        beyond = [name for name in beyond if name != "read"]
    return ", ".join(beyond) or None


def is_type_name(name: str) -> bool:
    """`BudgetSpend`, a type by its spelling, and not `read` or `NAME`"""
    return name[0].isupper() and not name.isupper()


def cycles(edges: dict[str, set[str]]) -> list[str]:
    """Each command module that imports itself through others, with the way round"""
    found = []
    for start in sorted(edges):
        ways: list[tuple[str, ...]] = [(start, target) for target in sorted(edges[start])]
        seen: set[str] = set()
        while ways:
            way = ways.pop()
            if way[-1] == start:
                found.append(f"commands import each other in a cycle: {' -> '.join(way)}")
                break
            if way[-1] not in seen:
                seen.add(way[-1])
                ways += [(*way, target) for target in sorted(edges.get(way[-1], ()))]
    return found


def violations(
    root: Path,
    allowed: Sequence[tuple[str, str, tuple[str, ...], str]] = ALLOWED,
    re_allowed: Sequence[tuple[str, str]] = RE_ALLOWED,
    toml_allowed: Sequence[tuple[str, str]] = TOML_ALLOWED,
) -> list[str]:
    """Every break of section 3's rules in the v2 modules under `root`, and every list entry no
    import uses, one line each"""
    found: list[str] = []
    used_allowed: set[int] = set()
    re_users: set[str] = set()
    toml_users: set[str] = set()
    edges: dict[str, set[str]] = {}
    for path in v2_files(root):
        rel = path.relative_to(root.parent)
        for imp in imports(root, path):
            layer = layer_of(imp.module)
            where = f"{rel}:{imp.line}"
            if under(imp.target, ("re",)):
                re_users.add(imp.module)
                if imp.module not in {module for module, _ in re_allowed}:
                    found.append(f"{where}: {imp.module} imports re, and RE_ALLOWED doesn't name it")
            if under(imp.target, ("tomllib",)):
                toml_users.add(imp.module)
                if layer != "policy" and imp.module not in {module for module, _ in toml_allowed}:
                    found.append(f"{where}: {imp.module} imports tomllib outside policy and TOML_ALLOWED")
            if layer == "domain" and under(imp.target, DOMAIN_BANNED):
                found.append(f"{where}: domain module {imp.module} imports {imp.target}")
            if not under(imp.target, ("shipmill",)):
                continue
            parts = imp.target.split(".")
            top = parts[1] if len(parts) > 1 else ""
            if layer == "commands" and imp.module != RUNNER and under(imp.target, NEVER_IN_COMMANDS):
                found.append(f"{where}: command module {imp.module} imports {imp.target}, which no command may")
            if is_v2(root, top):
                if imp.module == RUNNER and top in ("views", "present"):
                    continue
                if top not in MAY_IMPORT[layer]:
                    found.append(f"{where}: {layer} module {imp.module} imports {imp.target} ({top})")
                elif layer == "present" and top == "views" and not (imp.names and set(imp.names) <= PRESENT_NAMES):
                    found.append(f"{where}: present module {imp.module} imports {imp.target} beyond views.View")
                elif top == "commands" and imp.module != RUNNER:
                    beyond = beyond_results(root, imp)
                    if beyond is not None:
                        found.append(f"{where}: {layer} module {imp.module} imports {imp.target}, taking {beyond}")
                    if layer == "commands" and len(parts) > 2:
                        edges.setdefault(imp.module, set()).add(imp.target)
                continue
            entries = [
                index
                for index, (module, old, names, _) in enumerate(allowed)
                if module == imp.module and old == imp.target and covers(names, imp.names)
            ]
            if not entries:
                found.append(f"{where}: {imp.module} imports the old module {imp.target}, and ALLOWED doesn't name it")
            used_allowed.update(entries)
        if layer_of(module_name(root, path)) == "domain":
            for line, read in clock_reads(path):
                found.append(f"{rel}:{line}: domain module {module_name(root, path)} reads {read}")
    found += cycles(edges)
    for index, (module, old, names, _) in enumerate(allowed):
        if index not in used_allowed:
            found.append(f"ALLOWED entry ({module}, {old}, {names}) matches no import")
    for module, _ in re_allowed:
        if module not in re_users:
            found.append(f"RE_ALLOWED entry {module} imports no re")
    for module, _ in toml_allowed:
        if module not in toml_users:
            found.append(f"TOML_ALLOWED entry {module} imports no tomllib")
    return found


def tree(tmp_path: Path, files: dict[str, str]) -> Path:
    """A `shipmill` source tree under `tmp_path` holding `files`, each package with its
    `__init__.py`"""
    root = tmp_path / "shipmill"
    for name, text in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        for parent in path.relative_to(root).parents:
            if parent != Path("."):
                init = root / parent / "__init__.py"
                if not init.exists():
                    init.write_text("", encoding="utf-8")
        path.write_text(text, encoding="utf-8")
    return root


def test_s166_3_s166_4_s166_5_s166_6_the_v2_packages_hold_the_layer_rules() -> None:
    """S-166-3, S-166-4, S-166-5, S-166-6: the real tree breaks no rule and every list entry is
    used"""
    assert violations(SRC) == []


def test_s166_1_the_packages_exist() -> None:
    """S-166-1, reworded by D-224 (1): each v2 layer is a package, `views` among them"""
    for package in LAYERS:
        assert (SRC / package / "__init__.py").is_file(), package


def test_s166_7_release_error_is_the_domain_error_base() -> None:
    """S-166-7 (A-1): `errors.ReleaseError` is `domain.ShipmillError`, so every `except
    ReleaseError` catches it, and no v2 module imports `errors`"""
    assert errors.ReleaseError is domain.ShipmillError
    error = errors.ReleaseError("bad", fix="run this")
    assert (str(error), error.fix) == ("bad", "run this")
    for path in v2_files(SRC):
        assert not [imp for imp in imports(SRC, path) if under(imp.target, ("shipmill.errors",))], path


@pytest.mark.parametrize(
    ("text", "reason"),
    [
        ("from shipmill import config\n", "imports the old module shipmill.config"),
        ("import shipmill.cli\n", "imports the old module shipmill.cli"),
        ("from shipmill.ops import Code\n", "domain module shipmill.domain.item imports shipmill.ops (ops)"),
        ("def f():\n    from shipmill.forge import call\n", "imports shipmill.forge (forge)"),
        (
            "from typing import TYPE_CHECKING\nif TYPE_CHECKING:\n    from shipmill import model\n",
            "imports the old module shipmill.model",
        ),
        ("import subprocess\n", "imports subprocess"),
        ("import asyncio.subprocess\n", "imports asyncio.subprocess"),
        ("from urllib.request import urlopen\n", "imports urllib.request"),
        ("import http.client\n", "imports http.client"),
        ("def f():\n    import sqlite3\n", "imports sqlite3"),
        ("import socket\n", "imports socket"),
        ("import importlib\nm = importlib.import_module('subprocess')\n", "imports importlib"),
        ("import os\nX = os.environ['A']\n", "reads os.environ"),
        ("import os as o\nX = o.environ\n", "reads os.environ"),
        ("import os\nos.system('ls')\n", "reads os.system"),
        ("import os\nos.execv('a', [])\n", "reads os.execv"),
        ("from os import getenv\n", "reads os.getenv"),
        ("import time\nX = time.time()\n", "reads time.time"),
        ("import time as t\nX = t.time()\n", "reads time.time"),
        ("import time\nX = time.monotonic_ns()\n", "reads time.monotonic_ns"),
        ("import time\nX = time.perf_counter()\n", "reads time.perf_counter"),
        ("import time\nX = time.strftime('%Y')\n", "reads time.strftime"),
        ("from datetime import datetime\nX = datetime.now()\n", "reads datetime.datetime.now"),
        ("from datetime import datetime as D\nX = D.now()\n", "reads datetime.datetime.now"),
        ("import datetime as dt\nX = dt.datetime.now()\n", "reads datetime.datetime.now"),
        ("from datetime import date\nX = date.today()\n", "reads datetime.date.today"),
        ("from .. import cli\n", "imports the old module shipmill.cli"),
    ],
)
def test_s166_3_a_domain_module_reaching_outside_fails(tmp_path: Path, text: str, reason: str) -> None:
    """S-166-3: a `domain` module importing shipmill outside `domain`, a process, socket, URL,
    HTTP or database module, or reading the clock or the environment fails, type-only and
    function-level imports and aliases included"""
    root = tree(tmp_path, {"domain/item.py": text, "ops/__init__.py": "", "forge/__init__.py": ""})
    found = violations(root, (), (), ())
    assert len(found) == 1
    assert found[0].startswith("shipmill/domain/item.py:")
    assert reason in found[0]


def test_s166_3_a_relative_import_past_the_package_fails_fast(tmp_path: Path) -> None:
    """S-166-3: a relative import that climbs past `shipmill` is an error, not an import the
    test skips"""
    root = tree(tmp_path, {"domain/item.py": "from ... import cli\n"})
    with pytest.raises(ValueError, match="climbs past the shipmill package"):
        violations(root, (), (), ())


def test_s166_3_a_domain_module_importing_domain_passes(tmp_path: Path) -> None:
    """S-166-3: `domain` importing itself, absolutely or relatively, and the clock as an
    argument, break nothing"""
    root = tree(
        tmp_path,
        {
            "domain/errors.py": "import datetime as dt\ndef late(now: dt.datetime) -> bool:\n    return now.hour > 1\n",
            "domain/item.py": (
                "from shipmill.domain.errors import late\nfrom . import errors\nfrom .errors import late as l\n"
            ),
        },
    )
    assert violations(root, (), (), ()) == []


@pytest.mark.parametrize(
    ("name", "text", "reason"),
    [
        ("ops/base.py", "from shipmill.forge import call\n", "ops module shipmill.ops.base imports shipmill.forge"),
        ("ops/base.py", "from shipmill.store import Kept\n", "ops module shipmill.ops.base imports shipmill.store"),
        ("ops/base.py", "from shipmill import views\n", "ops module shipmill.ops.base imports shipmill.views"),
        ("ops/base.py", "from shipmill import operations\n", "imports the old module shipmill.operations"),
        (
            "forge/reads.py",
            "from shipmill.ops import Refused\n",
            "forge module shipmill.forge.reads imports shipmill.ops",
        ),
        (
            "forge/reads.py",
            "from shipmill.store import Kept\n",
            "forge module shipmill.forge.reads imports shipmill.store",
        ),
        ("store/cache.py", "from shipmill import forge\n", "store module shipmill.store.cache imports shipmill.forge"),
        (
            "store/cache.py",
            "from shipmill.ops.answer import run\n",
            "store module shipmill.store.cache imports shipmill.ops",
        ),
        (
            "policy/load.py",
            "from shipmill.ops import Code\n",
            "policy module shipmill.policy.load imports shipmill.ops",
        ),
        (
            "present/__init__.py",
            "from shipmill.ops import Result\n",
            "present module shipmill.present imports shipmill.ops",
        ),
        (
            "present/__init__.py",
            "from shipmill.domain import ItemGraph\n",
            "present module shipmill.present imports shipmill.domain",
        ),
        ("present/__init__.py", "from shipmill.views import GraphView\n", "beyond views.View"),
        ("present/__init__.py", "from shipmill import views\n", "beyond views.View"),
        (
            "views/__init__.py",
            "from shipmill.forge import call\n",
            "views module shipmill.views imports shipmill.forge",
        ),
        (
            "views/__init__.py",
            "from shipmill.store import Kept\n",
            "views module shipmill.views imports shipmill.store",
        ),
        (
            "views/__init__.py",
            "from shipmill.policy import Settings\n",
            "views module shipmill.views imports shipmill.policy",
        ),
        (
            "views/__init__.py",
            "from shipmill.present import Result\n",
            "views module shipmill.views imports shipmill.present",
        ),
    ],
)
def test_s166_4_a_layer_importing_outside_its_rule_fails(tmp_path: Path, name: str, text: str, reason: str) -> None:
    """S-166-4: `ops` imports only `domain`, `policy` and itself; `forge` and `store` never
    `ops` nor each other; `present` only its own `Result` and `views.View`; `views` only result
    types"""
    root = tree(
        tmp_path,
        {
            "domain/__init__.py": "",
            "ops/__init__.py": "",
            "forge/__init__.py": "",
            "store/__init__.py": "",
            "policy/__init__.py": "",
            "present/__init__.py": "",
            "views/__init__.py": "",
        }
        | {name: text},
    )
    found = violations(root, (), (), ())
    assert len(found) == 1
    assert reason in found[0]


def test_s166_4_each_layer_importing_within_its_rule_passes(tmp_path: Path) -> None:
    """S-166-4: the imports section 3 allows break nothing"""
    root = tree(
        tmp_path,
        {
            "domain/__init__.py": "",
            "policy/__init__.py": "from shipmill import domain\n",
            "ops/__init__.py": "from shipmill import domain, policy\nfrom shipmill.ops import base\n",
            "ops/base.py": "",
            "forge/__init__.py": "from shipmill.policy import x\nfrom shipmill.domain import y\n",
            "store/__init__.py": "from shipmill.policy import x\nfrom shipmill.domain import y\n",
            "views/__init__.py": "from shipmill.ops import Result\n",
            "present/__init__.py": "from shipmill.views import View\nfrom shipmill.present.result import Result\n",
            "present/result.py": "",
            "commands/__init__.py": "from shipmill import ops, forge, store, policy, domain\n",
        },
    )
    assert violations(root, (), (), ()) == []


def test_s166_5_an_old_module_is_imported_only_through_allowed(tmp_path: Path) -> None:
    """S-166-5: an old flat module (`cli` included) imported with no `ALLOWED` entry fails; an
    entry naming the import and its names passes; an entry no import uses fails"""
    files = {
        "forge/facts.py": "from shipmill.readings import app_of\n",
        "commands/entry.py": "import shipmill.cli\n",
    }
    root = tree(tmp_path, files)
    entry = ("shipmill.forge.facts", "shipmill.readings", ("app_of",), "moves with readings, 4.1")
    cli = ("shipmill.commands.entry", "shipmill.cli", (), "test")
    assert len(violations(root, (), (), ())) == 2
    assert violations(root, (entry,), (), ()) == [
        "shipmill/commands/entry.py:1: shipmill.commands.entry imports the old module shipmill.cli,"
        " and ALLOWED doesn't name it"
    ]
    assert violations(root, (entry, cli), (), ()) == []
    narrower = ("shipmill.forge.facts", "shipmill.readings", ("other",), "a name it doesn't import")
    assert violations(root, (narrower, cli), (), ())
    whole = tree(tmp_path / "whole", {"forge/facts.py": "from shipmill import readings\nimport shipmill.readings\n"})
    assert len(violations(whole, (entry,), (), ())) == 3
    module = ("shipmill.forge.facts", "shipmill.readings", (), "the whole module")
    assert violations(whole, (module,), (), ()) == []
    stale = ("shipmill.forge.facts", "shipmill.lanes", ("Lane",), "no import uses it")
    assert violations(root, (entry, cli, stale), (), ()) == [
        "ALLOWED entry (shipmill.forge.facts, shipmill.lanes, ('Lane',)) matches no import"
    ]


def test_s166_5_a_flat_module_with_a_v2_name_is_an_old_module(tmp_path: Path) -> None:
    """S-166-5: until `policy.py` becomes the package `policy`, importing it is importing an old
    module"""
    root = tree(tmp_path, {"ops/__init__.py": "from shipmill.policy import Policy\n", "policy.py": ""})
    assert violations(root, (), (), ())
    (root / "policy.py").unlink()
    tree(tmp_path, {"policy/__init__.py": ""})
    assert violations(root, (), (), ()) == []


def test_s166_6_re_and_tomllib_only_where_listed(tmp_path: Path) -> None:
    """S-166-6: `re` only in `RE_ALLOWED`'s modules, `tomllib` only in `policy` and
    `TOML_ALLOWED`'s; an entry whose module imports neither fails"""
    root = tree(
        tmp_path,
        {
            "domain/grammar.py": "import re\n",
            "forge/conf.py": "def f():\n    import tomllib\n",
            "policy/__init__.py": "import tomllib\n",
            "present/__init__.py": "from re import compile\n",
            "store/parse.py": "import re._parser\nfrom tomllib import _parser\n",
        },
    )
    assert len(violations(root, (), (), ())) == 5
    root = tree(tmp_path, {"store/parse.py": ""})
    grammar = ("shipmill.domain.grammar", "refs and ids")
    conf = ("shipmill.forge.conf", "a raw read")
    assert len(violations(root, (), (grammar,), (conf,))) == 1
    stale = ("shipmill.store.files", "the cache's file name")
    assert violations(root, (), (grammar, stale), (conf,)) == [
        "shipmill/present/__init__.py:1: shipmill.present imports re, and RE_ALLOWED doesn't name it",
        "RE_ALLOWED entry shipmill.store.files imports no re",
    ]


def test_s166_6_present_is_on_neither_list() -> None:
    """S-166-6: `present` is on neither `RE_ALLOWED` nor `TOML_ALLOWED`"""
    listed = {module for module, _ in (*RE_ALLOWED, *TOML_ALLOWED)}
    assert not {module for module in listed if under(module, ("shipmill.present",))}


@pytest.mark.parametrize(
    ("name", "text", "reason"),
    [
        ("commands/a.py", "from shipmill import views\n", "imports shipmill.views (views)"),
        ("commands/a.py", "from shipmill.present import render\n", "imports shipmill.present (present)"),
        ("commands/a.py", "from shipmill import gate\n", "imports shipmill.gate, which no command may"),
        (
            "commands/a.py",
            "def f():\n    from shipmill.cli import main\n",
            "imports shipmill.cli, which no command may",
        ),
        ("commands/a.py", "from shipmill.commands.b import run\n", "taking run"),
        ("commands/a.py", "from shipmill.commands.b import NAME, read\n", "taking NAME"),
        ("commands/a.py", "import shipmill.commands.b\n", "taking the module whole"),
        ("commands/a.py", "from shipmill.commands import b\n", "taking the module b whole"),
        ("commands/a.py", "from shipmill.commands import entry\n", "taking the module entry whole"),
        ("commands/a.py", "from shipmill.commands.entry import execute\n", "taking the runner"),
        ("views/a.py", "from shipmill.commands.b import read\n", "taking read"),
        ("views/a.py", "from shipmill.commands import b\n", "taking more than a result type"),
        ("commands/entry.py", "from shipmill import gate\n", "imports the old module shipmill.gate"),
    ],
)
def test_s169_8_a_command_or_a_view_importing_outside_its_rule_fails(
    tmp_path: Path, name: str, text: str, reason: str
) -> None:
    """S-169-8 (D-224 (1), (4)): a command imports no `views`, `present`, `cli` or `gate`, an
    `ALLOWED` entry or not, and of another command its `read` and result types alone; a view
    imports a command's result types alone"""
    layers = {f"{layer}/__init__.py": "" for layer in LAYERS}
    root = tree(tmp_path, layers | {"commands/b.py": "", "commands/entry.py": ""} | {name: text})
    assert reason in violations(root, (), (), ())[0]
    if "which no command may" in reason:
        allowed = tuple(
            ("shipmill.commands.a", old, names, "") for old in NEVER_IN_COMMANDS for names in ((), ("main",))
        )
        assert any(reason in line for line in violations(root, allowed, (), ()))


def test_s169_8_commands_importing_each_other_in_a_cycle_fail(tmp_path: Path) -> None:
    """S-169-8: a command may read another's result, and no way leads back to it"""
    files = {f"{layer}/__init__.py": "" for layer in LAYERS} | {
        "commands/a.py": "from shipmill.commands import arguments\nfrom shipmill.commands.b import Found, read\n",
        "commands/b.py": "from shipmill.commands.c import Row\n",
        "commands/c.py": "",
        "commands/entry.py": "from shipmill import commands, present\nfrom shipmill.views import View\n",
        "views/a.py": "from shipmill.commands.a import Answer\n",
    }
    assert violations(tree(tmp_path / "straight", files), (), (), ()) == []
    back = files | {"commands/c.py": "def f():\n    from shipmill.commands.a import read\n"}
    found = violations(tree(tmp_path / "round", back), (), (), ())
    assert len(found) == 3 and all("in a cycle" in line for line in found)
    assert "shipmill.commands.a -> shipmill.commands.b -> shipmill.commands.c -> shipmill.commands.a" in found[0]
