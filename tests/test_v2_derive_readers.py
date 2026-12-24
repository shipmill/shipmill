"""#3429: `docs/v2-architecture.md` section 2 holds `domain.items.walk.derive` as the one derivation of an
item's state and holder every reader uses (D-191), and `domain.items.source.ItemSource` as the one way a
reader asks for items' facts. While spec 169 moves the readers, two lists name the modules that
don't yet, the way `tests/test_v2_imports.py` holds the import rule:

- `DERIVES_ALONE`: each module under `src/shipmill/` outside `domain/` (and each skill script) that
  uses one of the old derivations, `DERIVATIONS`, rather than `derive`. Inside `domain/` they are
  what `derive` is built from, so a use there is none
- `READS_FORGE_ALONE`: each module outside `forge/`, `store/` and `domain/` that uses the forge's
  item reads, `FORGE_ITEM_READS`, and never names `ItemSource` (or `ItemWrites` or `ItemStore`, each
  an `ItemSource`)

An AST walk finds a use: a name or an attribute that resolves, through the module's imports at any
depth (inside functions and `TYPE_CHECKING` too), their aliases and a plain `x = y` rebinding, to a
listed function or module; and a `from M import n` (or `as other`) of one. A re-export, `from M
import n as n`, is no use: it makes `module.n` a listed name too, so a reader through the old
module's shim is found.

The limit: the walk sees names. It can't tell an item read from any other gh call (`gh_call.run`
with an item query, a `gh issue view`), so `FORGE_ITEM_READS` holds the forge modules that read
items, and any name of one counts, a constant or a type too; a reader that builds its own query is
not found. Nor does it find a module that
derives a state through the triage read's other rules (`TriageRules`, `state.triage`'s run) without
naming one of `DERIVATIONS`.

The lists only shrink: a module found but not listed fails, and an entry no longer found fails. A
pull request that moves a reader drops its entry; each entry names the spec 169 slice or the v2
phase that removes it"""

import ast
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from pathlib import Path

import pytest

from tests.test_v2_imports import dotted, module_name, tree

SRC = Path(__file__).resolve().parent.parent / "src" / "shipmill"
SKILLS = SRC.parent.parent / "skills"

DERIVATIONS = frozenset(
    {
        "shipmill.domain.items.item_rules.classify_open",
        "shipmill.domain.items.item_rules.read_state",
        "shipmill.domain.items.item_rules.held_by",
        "shipmill.state.triage.classify_open",
    }
)
"""The old derivations of an item's state or holder, by full name; `graph_build.held_by`, an edge's
lookup, is another function"""

ITEM_SOURCE = frozenset(
    {
        "shipmill.domain.items.source.ItemSource",
        "shipmill.domain.items.source.ItemWrites",
        "shipmill.ops.item_answer.ItemStore",
    }
)
"""The read path of items' facts (spec 158), and the protocols that extend it"""

FORGE_ITEM_READS = (
    "shipmill.forge.triage_facts",
    "shipmill.forge.triage_reads",
    "shipmill.forge.item_list",
    "shipmill.forge.reads",
)
"""The forge modules that read items from GitHub, any name of them"""

DERIVES_ALONE: tuple[tuple[str, str], ...] = (
    (
        "shipmill.state.triage",
        "its `classify_open` wraps `domain.items.item_rules.classify_open` with the clock for the old triage"
        " read's callers, such as `chains` and the gate; removed by v2 phase 4.6, with the old tree",
    ),
    (
        "shipmill.walk",
        "the walk reads each issue's holder with `held_by` over the triage read's rows, its snapshot's"
        " too; removed by v2 phase 4.3, the gate and its tick, whose pull request deletes `walk.py`",
    ),
)
"""`(module, reason)`: a module that derives an item's state or holder without `derive`"""

READS_FORGE_ALONE: tuple[tuple[str, str], ...] = (
    (
        "shipmill.commands.state_triage",
        "the triage read, moved from `state/triage.py` by spec 169 slice 8 with its reads as they were: one"
        " read of the whole backlog that writes the item cache and patches the gate's snapshot; removed by"
        " v2 phase 4.3, the gate and its tick",
    ),
    (
        "shipmill.cli",
        "the old CLI reads an item with `item_list`'s `GraphQL` for its commands; removed by v2 phase 4.6,"
        " with the old CLI",
    ),
    (
        "shipmill.gate",
        "the gate lists the open items with `item_list.read` (spec 123); removed by v2 phase 4.3, the gate"
        " and its tick, whose pull request deletes `gate.py`",
    ),
    (
        "shipmill.pool",
        "a pool review reads the open items with `item_list`'s `read`, `GraphQL`, `repository` and"
        " `whole`; removed by v2 phase 4.5, which moves `pool`",
    ),
    (
        "shipmill.state.triage",
        "the old names of the triage read's facts and reads, which `chains`, `pr_gate`, the watch and the old"
        " CLI take from here; removed by v2 phase 4.6, with the old tree",
    ),
    (
        "shipmill.state.watch",
        "the watch reads a thread with `gh_thread_read` and takes `VETO_WINDOW`, both `forge.triage_reads`'"
        " through `state/triage.py`; removed by spec 169 slices 17 to 19, the last of which, `state watch`,"
        " deletes `state/watch.py`",
    ),
)
"""`(module, reason)`: a module outside `forge` and `store` that reads items through the forge with
no `ItemSource`"""


@dataclass(frozen=True)
class Use:
    """One use of a listed name in a module: the full name it resolves to and its line"""

    name: str
    line: int


@dataclass(frozen=True)
class Module:
    """A module the walk reads: its dotted name, its path from the repo and its tree"""

    name: str
    rel: str
    node: ast.Module


def modules(root: Path, skills: Path | None) -> Iterator[Module]:
    """Every module under the `shipmill` source `root`, then every skill script under `skills`,
    named `skills.<path>`"""
    for path in sorted(root.rglob("*.py")):
        yield Module(module_name(root, path), str(path.relative_to(root.parent)), parse(path))
    if skills is not None and skills.is_dir():
        for path in sorted(skills.rglob("*.py")):
            parts = path.relative_to(skills.parent).with_suffix("").parts
            yield Module(".".join(parts), str(path.relative_to(skills.parent)), parse(path))


def parse(path: Path) -> ast.Module:
    return ast.parse(path.read_text(encoding="utf-8"), str(path))


def source_of(module: Module, node: ast.ImportFrom) -> str:
    """The dotted module a `from` import reads, a relative one resolved against the module's
    package"""
    base = node.module or ""
    if not node.level:
        return base
    package = module.name if module.rel.endswith("__init__.py") else module.name.rpartition(".")[0]
    anchor = package.split(".")
    if node.level > len(anchor):
        raise ValueError(f"{module.rel}:{node.lineno}: a relative import climbs past its package")
    anchor = anchor[: len(anchor) - (node.level - 1)]
    return ".".join([*anchor, base]) if base else ".".join(anchor)


def matches(name: str, names: frozenset[str], prefixes: Sequence[str]) -> bool:
    """Whether the full `name` is one of `names` or a module of `prefixes`, or under one"""
    return name in names or any(name == prefix or name.startswith(f"{prefix}.") for prefix in prefixes)


def reexports(found: Sequence[Module], names: frozenset[str], prefixes: Sequence[str]) -> frozenset[str]:
    """`names` grown by each re-export, `from M import n as n` at a module's top level, of a listed
    name, until none adds one"""
    grown = set(names)
    while True:
        added = {
            f"{module.name}.{alias.name}"
            for module in found
            for node in module.node.body
            if isinstance(node, ast.ImportFrom)
            for alias in node.names
            if alias.asname == alias.name
            and matches(f"{source_of(module, node)}.{alias.name}", frozenset(grown), prefixes)
        } - grown
        if not added:
            return frozenset(grown)
        grown |= added


def uses(module: Module, names: frozenset[str], prefixes: Sequence[str]) -> Iterator[Use]:
    """Each use of a listed name in the module: a non-re-export `from` import of one, and a name or
    attribute the module's bindings resolve to one (one table for the whole module, which errs
    strict)"""
    nodes = list(ast.walk(module.node))
    bound: dict[str, str] = {}
    for node in nodes:
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.asname:
                    bound[alias.asname] = alias.name
                else:
                    top = alias.name.partition(".")[0]
                    bound[top] = top
                if matches(alias.name, names, prefixes):
                    yield Use(alias.name, node.lineno)
        elif isinstance(node, ast.ImportFrom):
            source = source_of(module, node)
            for alias in node.names:
                full = f"{source}.{alias.name}"
                bound[alias.asname or alias.name] = full
                if alias.asname != alias.name and matches(full, names, prefixes):
                    yield Use(full, node.lineno)
    for node in nodes:
        if (
            isinstance(node, ast.Assign)
            and len(node.targets) == 1
            and isinstance(node.targets[0], ast.Name)
            and isinstance(node.value, ast.Name)
            and node.value.id in bound
        ):
            bound[node.targets[0].id] = bound[node.value.id]
    for node in nodes:
        if (isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load)) or isinstance(node, ast.Attribute):
            chain = dotted(node)
            if chain and chain[0] in bound:
                full = ".".join((bound[chain[0]], *chain[1:]))
                if matches(full, names, prefixes):
                    yield Use(full, node.lineno)


def under(name: str, packages: Sequence[str]) -> bool:
    return any(name == package or name.startswith(f"{package}.") for package in packages)


def violations(
    root: Path,
    skills: Path | None = None,
    derives_alone: Sequence[tuple[str, str]] = DERIVES_ALONE,
    reads_forge_alone: Sequence[tuple[str, str]] = READS_FORGE_ALONE,
) -> list[str]:
    """Every module under `root` (and `skills`) that derives alone or reads the forge alone with no
    entry, and every entry that no longer does, one line each"""
    found = list(modules(root, skills))
    derivations = reexports(found, DERIVATIONS, ())
    reads = reexports(found, frozenset(), FORGE_ITEM_READS)
    sources = reexports(found, ITEM_SOURCE, ())
    lines: list[str] = []
    deriving: set[str] = set()
    reading: set[str] = set()
    listed_derives = {module for module, _ in derives_alone}
    listed_reads = {module for module, _ in reads_forge_alone}
    for module in found:
        if under(module.name, ("shipmill.domain",)):
            continue
        derived = sorted(set(uses(module, derivations, ())), key=lambda use: (use.line, use.name))
        if derived:
            deriving.add(module.name)
            if module.name not in listed_derives:
                lines += [
                    f"{module.rel}:{use.line}: {module.name} derives with {use.name}, not derive,"
                    " and DERIVES_ALONE doesn't name it"
                    for use in derived
                ]
        if under(module.name, ("shipmill.forge", "shipmill.store")):
            continue
        read = sorted(set(uses(module, reads, FORGE_ITEM_READS)), key=lambda use: (use.line, use.name))
        if read and not any(uses(module, sources, ())):
            reading.add(module.name)
            if module.name not in listed_reads:
                lines += [
                    f"{module.rel}:{use.line}: {module.name} reads items through {use.name} with no"
                    " ItemSource, and READS_FORGE_ALONE doesn't name it"
                    for use in read
                ]
    lines += [f"DERIVES_ALONE entry {module} derives nothing alone" for module in sorted(listed_derives - deriving)]
    lines += [
        f"READS_FORGE_ALONE entry {module} reads no item through the forge alone"
        for module in sorted(listed_reads - reading)
    ]
    return lines


def test_the_readers_that_derive_or_read_alone_are_listed() -> None:
    """The real tree: every module that derives without `derive`, or reads the forge's items with no
    `ItemSource`, is listed, and every entry still does"""
    assert violations(SRC, SKILLS) == []


def test_each_entry_names_its_reason_and_what_removes_it() -> None:
    """An entry is listed once and its reason names the slice or phase that removes it"""
    for entries in (DERIVES_ALONE, READS_FORGE_ALONE):
        names = [module for module, _ in entries]
        assert len(names) == len(set(names))
        for module, reason in entries:
            assert "slice" in reason or "phase" in reason, module


@pytest.mark.parametrize(
    "text",
    [
        "from shipmill.domain.items import item_rules\nX = item_rules.classify_open()\n",
        "from shipmill.domain.items.item_rules import classify_open as x\nX = x()\n",
        "from shipmill.domain.items.item_rules import read_state\n",
        "import shipmill.domain.items.item_rules\nX = shipmill.domain.items.item_rules.held_by({}, None)\n",
        "import shipmill.domain.items.item_rules as r\nX = r.held_by\n",
        "def f():\n    from shipmill.domain.items.item_rules import held_by as h\n    return h({}, None)\n",
        "from typing import TYPE_CHECKING\nif TYPE_CHECKING:\n    from shipmill.domain.items import item_rules\n"
        "def f() -> None:\n    item_rules.read_state()\n",
        "from shipmill.state import triage\ndef f():\n    script = triage\n    return script.classify_open()\n",
        "from shipmill.item_rules import held_by as held_by\nX = held_by({}, None)\n",
        "from shipmill import item_rules\nX = item_rules.held_by({}, None)\n",
        "from ..domain.items import item_rules\nX = item_rules.classify_open()\n",
    ],
)
def test_a_module_deriving_with_an_old_derivation_is_found(tmp_path: Path, text: str) -> None:
    """Each import form of the old derivations, through a re-export, a function's import, a
    `TYPE_CHECKING` block or a local rebinding, is found; an entry naming the module passes it"""
    root = tree(
        tmp_path,
        {
            "domain/items/item_rules.py": "def classify_open(): ...\ndef read_state(): ...\ndef held_by(r, s): ...\n",
            "item_rules.py": "from shipmill.domain.items.item_rules import held_by as held_by\n",
            "state/triage.py": "",
            "gate/reader.py": text,
        },
    )
    found = violations(root, None, (), ())
    assert found and all("shipmill.gate.reader derives with" in line for line in found), found
    assert found[0].startswith("shipmill/gate/reader.py:")
    assert violations(root, None, (("shipmill.gate.reader", "test"),), ()) == []


@pytest.mark.parametrize(
    "text",
    [
        "from shipmill.item_graph import held_by\nX = held_by([], 1, 'a', 2)\n",
        "from shipmill.domain.items import walk\nX = walk.derive()\n",
        "from shipmill.item_rules import held_by as held_by\n",
        "held_by = {}\nX = held_by.get(1)\n",
        "from shipmill.domain.items.item_rules import STATES\n",
    ],
)
def test_derive_another_held_by_and_a_bare_reexport_are_no_derivation(tmp_path: Path, text: str) -> None:
    """`derive`, `item_graph.held_by`, a local of the same name and a re-export used nowhere in its
    module derive nothing"""
    root = tree(
        tmp_path,
        {
            "domain/items/item_rules.py": "def held_by(r, s): ...\nSTATES = ()\n",
            "domain/items/walk.py": "def derive(): ...\n",
            "item_graph.py": "def held_by(e, n, c, o): ...\n",
            "gate/reader.py": text,
        },
    )
    assert violations(root, None, (), ()) == []


def test_domain_itself_derives_from_the_old_rules(tmp_path: Path) -> None:
    """`domain` builds `derive` from the old derivations: a use there is none"""
    root = tree(
        tmp_path,
        {
            "domain/items/item_rules.py": "def held_by(r, s): ...\n",
            "domain/items/walk.py": "from shipmill.domain.items.item_rules import held_by\nX = held_by({}, None)\n",
        },
    )
    assert violations(root, None, (), ()) == []


def test_a_skill_script_calling_an_old_derivation_is_found(tmp_path: Path) -> None:
    """A skill script is a shim (D-185): it is found only when it uses an old derivation itself"""
    root = tree(tmp_path, {"domain/items/item_rules.py": "def held_by(r, s): ...\n"})
    skills = tmp_path / "skills"
    (skills / "watch" / "scripts").mkdir(parents=True)
    (skills / "watch" / "scripts" / "shim.py").write_text("from shipmill import cli\n", encoding="utf-8")
    assert violations(root, skills, (), ()) == []
    (skills / "watch" / "scripts" / "held.py").write_text(
        "from shipmill.domain.items.item_rules import held_by\n", encoding="utf-8"
    )
    assert violations(root, skills, (), ()) == [
        "skills/watch/scripts/held.py:1: skills.watch.scripts.held derives with"
        " shipmill.domain.items.item_rules.held_by, not derive, and DERIVES_ALONE doesn't name it"
    ]


def test_a_stale_entry_fails(tmp_path: Path) -> None:
    """An entry whose module no longer derives alone, or reads the forge alone, fails"""
    root = tree(tmp_path, {"walk.py": "", "status.py": ""})
    assert violations(root, None, (("shipmill.walk", "4.3"),), (("shipmill.status", "slice 20"),)) == [
        "DERIVES_ALONE entry shipmill.walk derives nothing alone",
        "READS_FORGE_ALONE entry shipmill.status reads no item through the forge alone",
    ]


@pytest.mark.parametrize(
    "text",
    [
        "from shipmill.forge import triage_facts\nX = triage_facts.ReadItems\n",
        "from shipmill.forge.triage_facts import ReadItems as R\n",
        "def f():\n    import shipmill.forge.reads\n",
        "from shipmill.item_cache import GitHubReads as GitHubReads\nX = GitHubReads()\n",
        "from shipmill import item_cache\nX = item_cache.GitHubReads()\n",
    ],
)
def test_a_module_reading_the_forge_without_itemsource_is_found(tmp_path: Path, text: str) -> None:
    """A module that uses the forge's item reads, directly or through an old module's re-export,
    and names no `ItemSource`, is found; once it names one, through `model`'s re-export too, it
    passes"""
    files = {
        "domain/items/source.py": "class ItemSource: ...\n",
        "model.py": "from shipmill.domain.items.source import ItemSource as ItemSource\n",
        "forge/triage_facts.py": "class ReadItems: ...\n",
        "forge/reads.py": "class GitHubReads: ...\n",
        "item_cache.py": "from shipmill.forge.reads import GitHubReads as GitHubReads\n",
    }
    root = tree(tmp_path, files | {"status.py": text})
    found = violations(root, None, (), ())
    assert found and all("shipmill.status reads items through" in line for line in found), found
    assert violations(root, None, (), (("shipmill.status", "slice 20"),)) == []
    typed = tree(
        tmp_path / "typed",
        files | {"status.py": f"from shipmill import model\ndef f(s: model.ItemSource) -> None: ...\n{text}"},
    )
    assert violations(typed, None, (), ()) == []
    found = violations(typed, None, (), (("shipmill.status", "slice 20"),))
    assert found == ["READS_FORGE_ALONE entry shipmill.status reads no item through the forge alone"]


def test_forge_and_store_read_the_forge_themselves(tmp_path: Path) -> None:
    """`forge` and `store` are where the reads are made and kept, and an old module's bare
    re-export reads nothing"""
    root = tree(
        tmp_path,
        {
            "forge/triage_facts.py": "class ReadItems: ...\n",
            "forge/other.py": "from shipmill.forge.triage_facts import ReadItems\n",
            "store/cache.py": "from shipmill.forge import triage_facts\n",
            "item_cache.py": "from shipmill.forge.triage_facts import ReadItems as ReadItems\n",
        },
    )
    assert violations(root, None, (), ()) == []
