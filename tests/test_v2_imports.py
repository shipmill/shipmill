"""Spec 166 section 3: the import test. It reads the imports of every module of the v2 packages,
`views.py` included, with an AST walk (type-only imports under `TYPE_CHECKING` and imports
inside functions included), and holds the layer rules of `docs/v2-architecture.md` section 2.

A top-level name is a v2 layer only once it is a package (`views` is the one v2 module):
`present.py` is a flat module of the old tree until its code moves into the package of its name
(4.0's eleventh pull request), so until then a v2 module that imports it imports an old module;
`policy` became a package in the sixth.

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
"""The v2 layers; `views` is a module, the others are packages"""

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
        "shipmill.forge.reads",
        "shipmill.model",
        ("DirectionTree",),
        "the direction's tree, which the direction read returns (S-161-28); the direction is a domain"
        " concept of part two. Removed by 4.0's fourth pull request, domain concepts part two",
    ),
    (
        "shipmill.store.codec",
        "shipmill.model",
        ("GoalFacts",),
        "a goal of the direction, which the goals table's codec keeps (spec 161 section 8); goal is a"
        " domain concept of part two. Removed by 4.0's fourth pull request, domain concepts part two",
    ),
    (
        "shipmill.store.cache",
        "shipmill.model",
        ("GoalFacts", "KeptDirection"),
        "a goal and the kept direction, which the cache keeps and serves (spec 161 section 8); the"
        " direction is a domain concept of part two. Removed by 4.0's fourth pull request, domain concepts part two",
    ),
    *(
        (
            f"shipmill.policy.{module}",
            "shipmill.lanes",
            ("Lane",),
            "a release lane, which the lanes, the gates, the environments and a refused key name; lane is a"
            " domain concept of part two. Removed by 4.0's fourth pull request, domain concepts part two",
        )
        for module in ("environments", "refused_key", "release", "settings")
    ),
    *(
        (
            f"shipmill.policy.{module}",
            "shipmill.version",
            (name,),
            "a version and its part, which `requires` and [bump] read; version is a domain concept of part"
            " two. Removed by 4.0's fourth pull request, domain concepts part two",
        )
        for module, name in (("requires", "Version"), ("release", "Part"), ("settings", "Part"))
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
)
"""`(v2 module, old module, names, reason)`: an old flat module a v2 module still imports, each
named with the phase that removes it (spec 166 section 3)"""

RE_ALLOWED: tuple[tuple[str, str], ...] = (
    ("shipmill.domain.codec", "the marker codec: keys' value shapes and the visible lines' templates (M-3)"),
    ("shipmill.domain.grammar", "refs, ids, logins, SHAs, times, dates, owner/name (M-2, R-7)"),
    ("shipmill.domain.claim", "the claim ref's commit message, a git object and not GitHub text (C-8)"),
    ("shipmill.store.files", "the cache's file name, its folder's path, `mount`'s lines (S-9)"),
    (
        "shipmill.forge.gh_output",
        "gh's and GitHub's text: a rate limit, a transient failure, a status line, and the words of a gh"
        " call the budget and the kinds read, an endpoint and a bucket's name (F-9)",
    ),
    *(
        (
            f"shipmill.policy.{module}",
            f"a value of the config file's own grammar: {kind} (R-1)",
        )
        for module, kind in (
            ("agents", "a role's name, a team"),
            ("autonomy", "an environment's name"),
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
    "views": frozenset({"domain", "ops", "views"}),
    "present": frozenset({"present", "views"}),
    "commands": frozenset(LAYERS),
}
"""The v2 layers each layer may import (spec 166 section 3). `views` imports result types
(`ops`, and the graph's `domain` types) and declares `View`; `present` imports only its own
`Result` and `views.View`, which `PRESENT_NAMES` holds; `commands` has no rule of its own in 4.0"""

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
    """Every module of the v2 layers under `root`: each layer that is a package, and `views.py`"""
    for layer in LAYERS:
        package = root / layer
        if (package / "__init__.py").is_file():
            yield from sorted(package.rglob("*.py"))
        elif layer == "views" and (root / "views.py").is_file():
            yield root / "views.py"


def is_v2(root: Path, top: str) -> bool:
    """Whether `shipmill.<top>` is a v2 layer under `root`: a layer name that is a package, or
    `views`"""
    if top not in LAYERS:
        return False
    if top == "views":
        return (root / "views.py").is_file()
    return (root / top / "__init__.py").is_file()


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
    """`domain` for `shipmill.domain.errors`, `views` for `shipmill.views`"""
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
            if is_v2(root, top):
                if top not in MAY_IMPORT[layer]:
                    found.append(f"{where}: {layer} module {imp.module} imports {imp.target} ({top})")
                elif layer == "present" and top == "views" and not (imp.names and set(imp.names) <= PRESENT_NAMES):
                    found.append(f"{where}: present module {imp.module} imports {imp.target} beyond views.View")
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
    """S-166-1, the part of build 1 (#3267): the packages `domain`, `ops`, `forge`, `store` and
    `commands` and the module `views.py`; `policy` and `present` become packages when their code
    moves (#3272, #3277), since a package would shadow the flat module of its name"""
    for package in ("domain", "ops", "forge", "store", "commands"):
        assert (SRC / package / "__init__.py").is_file(), package
    assert (SRC / "views.py").is_file()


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
        ("views.py", "from shipmill.forge import call\n", "views module shipmill.views imports shipmill.forge"),
        ("views.py", "from shipmill.store import Kept\n", "views module shipmill.views imports shipmill.store"),
        ("views.py", "from shipmill.policy import Settings\n", "views module shipmill.views imports shipmill.policy"),
        ("views.py", "from shipmill.present import Result\n", "views module shipmill.views imports shipmill.present"),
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
            "views.py": "",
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
            "views.py": "from shipmill.ops import Result\n",
            "present/__init__.py": "from shipmill.views import View\nfrom shipmill.present.result import Result\n",
            "present/result.py": "",
            "commands/__init__.py": "from shipmill import ops, forge, store, present\n",
        },
    )
    assert violations(root, (), (), ()) == []


def test_s166_5_an_old_module_is_imported_only_through_allowed(tmp_path: Path) -> None:
    """S-166-5: an old flat module (`cli` included) imported with no `ALLOWED` entry fails; an
    entry naming the import and its names passes; an entry no import uses fails"""
    files = {
        "forge/facts.py": "from shipmill.readings import app_of\n",
        "commands/__init__.py": "import shipmill.cli\n",
    }
    root = tree(tmp_path, files)
    entry = ("shipmill.forge.facts", "shipmill.readings", ("app_of",), "moves with readings, 4.1")
    cli = ("shipmill.commands", "shipmill.cli", (), "test")
    assert len(violations(root, (), (), ())) == 2
    assert violations(root, (entry,), (), ()) == [
        "shipmill/commands/__init__.py:1: shipmill.commands imports the old module shipmill.cli,"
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
