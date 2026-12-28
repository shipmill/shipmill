"""Spec 170 section 5: one class name per area. It reads every `class` statement at any depth (a
nested class and one under `if TYPE_CHECKING` included) in each module of `domain`, groups them by
area, and fails on a name declared twice in one area, the base counting as one area (D-226 (5)).

The base is `domain/`'s top-level modules and its `__init__.py`; an area is a subpackage of
`domain/`, every module under it its own. Each `class` statement counts once, so a name declared
twice in one module, in two branches or as two nested classes, is declared twice.

`REPEATED` only shrinks: an entry whose name its area declares once, or in other modules than it
lists, fails the test. A name repeated across areas or layers is out of scope (#2735's check)"""

import ast
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from pathlib import Path

import pytest

SRC = Path(__file__).resolve().parent.parent / "src" / "shipmill"

BASE_AREA = "base"
"""The area the top-level modules of `domain/` and its `__init__.py` make together"""

REPEATED: tuple[tuple[str, str, tuple[str, ...], str], ...] = (
    (
        "items",
        "Answer",
        ("graph", "plan_rule"),
        "whether the gate takes an item (`graph`) and a plan's answer (`plan_rule`): two concepts under one"
        " word, read on main when the areas were built (spec 170 section 5)",
    ),
    (
        "items",
        "Said",
        ("command_marks", "plan_rule"),
        "a comment as the hold read takes it (`command_marks`) and a comment of a plan issue (`plan_rule`)"
        " (spec 170 section 5)",
    ),
    (
        "items",
        "DirectionIds",
        ("intake_rows", "item_rules"),
        "the direction's ids read once, as intake reads them for an opportunity (`intake_rows`, with each goal's"
        " state) and as triage reads them for a verdict (`item_rules`): lifted from two old modules since the"
        " spec was read",
    ),
    (
        "items",
        "Hold",
        ("plan_answers", "window"),
        "a hold comment's condition (`plan_answers`, spec 098) and why the land window holds a pull request"
        " (`window`): two concepts under one word, `plan_answers` added since the spec was read",
    ),
    (
        "items",
        "Item",
        ("intake_rows", "item"),
        "an issue or a discussion as intake counts it (`intake_rows`) beside the item's record (`item`):"
        " lifted with intake since the spec was read",
    ),
    (
        "items",
        "Listing",
        ("graph_build", "listing"),
        "a repo's kept listing as the graph builds from it (`graph_build`) and the open items as the query read"
        " them (`listing`): `graph_build` added since the spec was read",
    ),
    (
        "gate",
        "Snapshot",
        ("walk_records", "watch_snapshot"),
        "what a tick reads of `snapshot.json` for its items (`walk_records`) and the rows a session's first watch"
        " prints from it (`watch_snapshot`): the first lifted from `walk.py` by spec 173's slice 9",
    ),
    (
        "gate",
        "Wait",
        ("gate_records", "session_waits"),
        "a subject's wait from ready to its session's start (`gate_records`, spec 136) and a blocked session's or"
        " an item's entry in `waiting.json` or `needs-decision.json` (`session_waits`, spec 003): the second lifted"
        " from `gate.py` by spec 173's slice 9",
    ),
    (
        "gate",
        "Asked",
        ("session_waits", "start"),
        "an item waiting on a decision as one tick recorded it (`session_waits`, spec 005) and the questions limit"
        " reached (`start`, spec 120): the second lifted from the start predicate by spec 173's slice 10",
    ),
    (
        "gate",
        "Candidate",
        ("decision_log", "start"),
        "a decision whose scope a change touches (`decision_log`) and an issue the start predicate is asked about"
        " (`start`, spec 130): the second lifted by spec 173's slice 10",
    ),
    (
        "gate",
        "Hand",
        ("gate_records", "start"),
        "a subject's hand to a session as `handed.json` keeps it (`gate_records`) and what a take reads of it"
        " (`start`, spec 162): the second lifted by spec 173's slice 10",
    ),
    (
        "gate",
        "Installed",
        ("app_coverage", "plugin_install"),
        "an installation of the App on an account (`app_coverage`, spec 007) and an install of the plugin on this"
        " host (`plugin_install`, spec 031): lifted by slices 7 and 6 of spec 175",
    ),
    (
        "gate",
        "Step",
        ("app_coverage", "plugin_clean"),
        "what one account needs so that the App covers its repos (`app_coverage`, spec 007) and what"
        " `plugin-clean` does with one install (`plugin_clean`, spec 039): lifted by slices 7 and 6 of spec 175",
    ),
    (
        "items",
        "Kind",
        ("clause", "kind"),
        "what a start record's hold is (`clause`, spec 130) and what an item is (`kind`): the first came from the"
        " gate area with spec 173's slice 10, which left one copy of a start record's words",
    ),
)
"""`(area, class name, modules, reason)`: the names an area of `domain` may declare more than once,
the modules sorted, one per `class` statement, each module named within its area"""


@dataclass(frozen=True)
class Declared:
    """One `class` statement of a `domain` module: its area, its module within the area, and where"""

    area: str
    module: str
    name: str
    path: Path
    line: int


def area_of(folder: Path, path: Path) -> tuple[str, str]:
    """`("items", "graph")` for `<domain>/items/graph.py`, `("base", "errors")` for
    `<domain>/errors.py` and `("base", "__init__")` for `<domain>/__init__.py`"""
    parts = path.relative_to(folder).with_suffix("").parts
    if len(parts) == 1:
        return BASE_AREA, parts[0]
    return parts[0], ".".join(parts[1:])


def declared(root: Path) -> Iterator[Declared]:
    """Every `class` statement at any depth of each module of `<root>/domain`"""
    folder = root / "domain"
    if not folder.is_dir():
        raise FileNotFoundError(f"no domain folder at {folder}")
    for path in sorted(folder.rglob("*.py")):
        area, module = area_of(folder, path)
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"), str(path))):
            if isinstance(node, ast.ClassDef):
                yield Declared(area, module, node.name, path, node.lineno)


def name_faults(root: Path, repeated: Sequence[tuple[str, str, tuple[str, ...], str]] = REPEATED) -> list[str]:
    """S-170-9: each class name declared twice in one area of `<root>/domain` that `repeated`
    doesn't list, and each entry of `repeated` whose name its area declares once, or not in the
    modules it lists, one line each"""
    by_name: dict[tuple[str, str], list[Declared]] = {}
    for one in declared(root):
        by_name.setdefault((one.area, one.name), []).append(one)
    listed = {(area, name): modules for area, name, modules, _ in repeated}
    found: list[str] = []
    for (area, name), ones in sorted(by_name.items()):
        if len(ones) > 1 and (area, name) not in listed:
            where = ", ".join(f"{one.path.relative_to(root.parent)}:{one.line}" for one in ones)
            found.append(
                f"{area}: class {name} is declared {len(ones)} times in one area ({where}), and REPEATED"
                " doesn't list it"
            )
    for area, name, modules, _ in repeated:
        ones = by_name.get((area, name), [])
        actual = tuple(sorted(one.module for one in ones))
        if len(ones) < 2:
            found.append(f"REPEATED entry ({area}, {name}) names a class {area} declares {len(ones)} time(s)")
        elif tuple(sorted(modules)) != actual:
            found.append(
                f"REPEATED entry ({area}, {name}) lists the modules {modules}, and {area} declares it in {actual}"
            )
    return found


def tree(tmp_path: Path, files: dict[str, str]) -> Path:
    """A `shipmill` source tree under `tmp_path` holding `files` under `domain/`"""
    root = tmp_path / "shipmill"
    for name, text in {"__init__.py": "", **files}.items():
        path = root / "domain" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    return root


def test_s170_9_the_real_domain_declares_each_class_name_once_per_area() -> None:
    """S-170-9: the real `domain` repeats no class name in one area beyond `REPEATED`, and every
    entry of it is used"""
    assert name_faults(SRC) == []


def test_s170_9_repeated_starts_with_answer_and_said_in_items() -> None:
    """S-170-9: `REPEATED` starts with `Answer` and `Said` in `items`, with their modules"""
    assert [(area, name, modules) for area, name, modules, _ in REPEATED[:2]] == [
        ("items", "Answer", ("graph", "plan_rule")),
        ("items", "Said", ("command_marks", "plan_rule")),
    ]


@pytest.mark.parametrize(
    "files",
    [
        {"items/a.py": "class Holder:\n    pass\n", "items/b.py": "class Holder:\n    pass\n"},
        {"items/a.py": "class Outer:\n    class Config:\n        pass\n", "items/b.py": "class Config:\n    pass\n"},
        {
            "items/a.py": (
                "from typing import TYPE_CHECKING\n"
                "if TYPE_CHECKING:\n    class Holder: ...\nelse:\n    class Holder: ...\n"
            )
        },
        {"errors.py": "class Holder: ...\n", "grammar.py": "class Holder: ...\n"},
        {"__init__.py": "class Holder: ...\n", "errors.py": "class Holder: ...\n"},
    ],
    ids=["two-modules", "nested", "one-module-twice", "base-modules", "base-init"],
)
def test_s170_9_a_name_declared_twice_in_one_area_fails(tmp_path: Path, files: dict[str, str]) -> None:
    """S-170-9: a class name declared twice in one area fails, a nested class and a second
    statement in the same module included, and the base's modules, `__init__.py` with them, are
    one area"""
    found = name_faults(tree(tmp_path, files), ())
    assert len(found) == 1
    assert "is declared 2 times in one area" in found[0]
    assert "REPEATED doesn't list it" in found[0]


def test_s170_9_a_repeated_name_listed_in_repeated_passes(tmp_path: Path) -> None:
    """S-170-9: a name `REPEATED` lists with its area and modules passes"""
    root = tree(tmp_path, {"items/graph.py": "class Answer: ...\n", "items/plan_rule.py": "class Answer: ...\n"})
    entry = ("items", "Answer", ("graph", "plan_rule"), "two concepts")
    assert name_faults(root, (entry,)) == []
    twice = tree(tmp_path / "twice", {"items/a.py": "class Answer: ...\nclass Answer: ...\n"})
    assert name_faults(twice, (("items", "Answer", ("a", "a"), "redeclared"),)) == []


def test_s170_9_a_stale_repeated_entry_fails(tmp_path: Path) -> None:
    """S-170-9: an entry whose name its area declares once, or in other modules than it lists,
    fails"""
    root = tree(tmp_path, {"items/graph.py": "class Answer: ...\n", "items/plan_rule.py": "class Said: ...\n"})
    assert name_faults(root, (("items", "Answer", ("graph", "plan_rule"), "renamed since"),)) == [
        "REPEATED entry (items, Answer) names a class items declares 1 time(s)"
    ]
    assert name_faults(root, (("gate", "Answer", ("a", "b"), "the wrong area"),)) == [
        "REPEATED entry (gate, Answer) names a class gate declares 0 time(s)"
    ]
    moved = tree(tmp_path / "moved", {"items/graph.py": "class Answer: ...\n", "items/walk.py": "class Answer: ...\n"})
    assert name_faults(moved, (("items", "Answer", ("graph", "plan_rule"), "moved since"),)) == [
        "REPEATED entry (items, Answer) lists the modules ('graph', 'plan_rule'), and items declares it in"
        " ('graph', 'walk')"
    ]


def test_s170_9_a_tree_without_domain_fails_rather_than_passing_empty(tmp_path: Path) -> None:
    """S-170-9: a root with no `domain` folder raises, so a moved or misspelled root can't pass
    once `REPEATED` is empty (Q-1)"""
    with pytest.raises(FileNotFoundError, match="domain"):
        name_faults(tmp_path / "shipmill", ())


def test_s170_9_the_same_name_in_two_areas_passes(tmp_path: Path) -> None:
    """S-170-9: a name declared once in each of two areas, or once in the base and once in an area,
    passes"""
    root = tree(
        tmp_path,
        {
            "items/holder.py": "class Holder: ...\n",
            "gate/claim.py": "class Holder: ...\n",
            "errors.py": "class Holder: ...\n",
        },
    )
    assert name_faults(root, ()) == []
