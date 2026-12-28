"""Spec 169 section 7 (S-169-8): each moved command's case list, `docs/v2-cases/<command>.md`, names
for each old test and each old fix the v2 test that holds it, or why it is struck"""

import ast
import re
from collections.abc import Iterator
from pathlib import Path

import pytest

from shipmill import commands

ROOT = Path(__file__).resolve().parent.parent
CASES = ROOT / "docs" / "v2-cases"
SECTIONS = ("Cases", "Lost fixes")

TEST = re.compile(r"`(tests/[\w/]+\.py)::(\w+(?:::\w+)?)(?:\[[^`]*\])?`")
LINE = re.compile(r"`(src/[\w/]+\.py|skills/[\w/.-]+)`\S*\s+\S")
STRUCK = re.compile(r"struck: *\S")


def sections(text: str) -> dict[str, list[str]]:
    """Each `##` heading's lines, the empty ones left out"""
    found: dict[str, list[str]] = {}
    held: list[str] = []
    for line in text.splitlines():
        if line.startswith("## "):
            held = found.setdefault(line.removeprefix("## ").strip(), [])
        elif line.strip():
            held.append(line.strip())
    return found


def declared_in(path: Path) -> set[str]:
    """Each test a file declares, a class's as `Class::test`"""
    tree = ast.parse(path.read_text(encoding="utf-8"))

    def named(body: list[ast.stmt], under: str) -> Iterator[str]:
        for node in body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name.startswith("test"):
                yield f"{under}{node.name}"
            elif isinstance(node, ast.ClassDef):
                yield from named(node.body, f"{node.name}::")

    return set(named(tree.body, ""))


def broken(text: str, root: Path) -> list[str]:
    """Every break of a case list: a section missing, or empty with no reason; a row that names no
    test, line or reason; a named test or file that doesn't exist; a struck case with no reason"""
    found = []
    parts = sections(text)
    for section in SECTIONS:
        lines = parts.get(section, [])
        if len(lines) == 1 and re.match(r"None: *\S", lines[0]):
            continue
        rows = [line for line in lines if line.startswith("|")][2:]  # past the header and its rule
        if not rows:
            found.append(f"{section}: no row, and no `None: <reason>`")
        for row in rows:
            cells = [cell.strip() for cell in re.split(r"(?<!\\)\|", row.strip("|"))]
            if len(cells) != 2 or not cells[0]:
                found.append(f"{section}: a row holds a name and what holds it: {row}")
                continue
            name, held = cells
            if held.startswith("struck"):
                if not STRUCK.match(held):
                    found.append(f"{section}: {name} is struck with no reason")
                continue
            named = TEST.findall(held)
            line = LINE.match(held) if section == "Lost fixes" else None
            if not named and line is None:
                found.append(f"{section}: {name} names no test and no reason: {held!r}")
            if line is not None and not (root / line[1]).is_file():
                found.append(f"{section}: {name} names {line[1]}, which doesn't exist")
            for path, test in named:
                if not (root / path).is_file() or test not in declared_in(root / path):
                    found.append(f"{section}: {name} names {path}::{test}, which doesn't exist")
    return found


def untested(text: str, root: Path) -> list[str]:
    """Every break of a page of a shared reader's changed cases: no row, a row whose last column
    names no test, or a test named anywhere on the page that doesn't exist"""
    lines = [line.strip() for line in text.splitlines()]
    rows = [
        line
        for before, line in zip(["", *lines], lines, strict=False)
        if line.startswith("|") and before.startswith("|") and not line.startswith("|--")
    ]
    found = [] if rows else ["no row"]
    found += [f"a row names no test: {row}" for row in rows if not TEST.search(row.strip("|").rpartition("|")[2])]
    for path, test in TEST.findall(text):
        if not (root / path).is_file() or test not in declared_in(root / path):
            found.append(f"{path}::{test} doesn't exist")
    return found


PAGES = sorted(path for path in CASES.glob("*.md") if path.stem != "README")
NO_LIST = {
    *("ruleset", "script_release__ready"),
    *(f"script_changelog__guard_{form}" for form in ("check", "move", "union")),
    *("downstream_start", "downstream_collect"),
    *("notes", "sync"),
    *("settle__minutes", "plan", "milestones", "propose", "close__proposal", "close__milestone"),
    "operate",
    *("prepare", "land", "cleanup"),
    *("state_setup", "plugin__clean"),
    *(f"script_decisions_{form}" for form in ("add", "check", "find")),
    *(f"script_specs_{form}" for form in ("check", "contradictions", "coverage", "criteria", "find", "new")),
    *("script_specs_same__approval", "script_specs_split"),
    *("script_failed__tests", "script_suite__lock", "script_test__proof"),
    *(f"product_{form}" for form in ("add", "check", "drop", "edit", "goal", "held", "measure", "met", "retire")),
    "product_serves",
    *(f"review_{form}" for form in ("add__rule", "check", "protect", "retire", "set__cap", "show")),
    *("upgrade", "merge__checks"),
    *("app__login", "app__logout", "app__token"),
    *("init", "app__create", "app__install", "launchd", "doctor"),
}
"""The commands of phases 4.4 and 4.5, which keep no list of old cases (specs 174 section 4 and 175 section 2)"""


def test_s169_8_each_moved_command_has_a_case_list() -> None:
    """S-169-8, spec 169 section 7: one list per moved command, named as its module; a page with a
    hyphen in its name, which no module has, is a shared reader's. `gate`'s list comes before its
    command moved (S-173-3)"""
    assert {path.stem for path in PAGES if "-" not in path.stem} == {*commands.MOVED.values()} - NO_LIST


# proves: S-173-3, S-173-21
@pytest.mark.parametrize("path", PAGES, ids=lambda path: path.stem)
def test_s169_8_each_case_names_a_test_that_exists_or_a_reason(path: Path) -> None:
    """S-169-8: the lists on disk break no rule. `gate.md`'s hold the whole-tick cases and the fixes of the old gate
    (S-173-3, S-173-21, S-173-37)"""
    check = untested if "-" in path.stem else broken
    assert check(path.read_text(encoding="utf-8"), ROOT) == []


@pytest.mark.parametrize(
    ("rows", "reason"),
    [
        ("| a | `tests/test_new.py::test_a` |", None),
        ("| a | `tests/test_new.py::test_gone` |", "test_gone doesn't exist"),
        ("| `tests/test_new.py::test_a` | prose |", "names no test"),
        ("", "no row"),
    ],
)
def test_s169_8_a_shared_readers_page_names_a_test_in_each_row(tmp_path: Path, rows: str, reason: str | None) -> None:
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_new.py").write_text("def test_a(): ...\n", encoding="utf-8")
    found = untested(f"# Readers\n\n| Text | Test |\n|---|---|\n{rows}\n", tmp_path)
    if reason is None:
        assert found == []
    else:
        assert len(found) == 1 and reason in found[0]


LIST = """# `x`

## Cases

| Old test | Held by |
|---|---|
| `tests/old.py::test_a` | {case} |

## Lost fixes

| Fix | Held by |
|---|---|
| #12, a \\| b | {fix} |
"""
GOOD = "`tests/test_new.py::test_a`"


@pytest.mark.parametrize(
    ("case", "fix", "reason"),
    [
        (GOOD, GOOD, None),
        ("`tests/test_new.py::test_a[one]`, `tests/test_new.py::TestB::test_c`", GOOD, None),
        ("struck: v2 reads no label", "struck: no such label", None),
        (GOOD, "`src/a.py` `read` skips it", None),
        ("`tests/test_new.py::test_gone`", GOOD, "test_gone, which doesn't exist"),
        ("`tests/test_new.py::test_c`", GOOD, "test_c, which doesn't exist"),
        (f"{GOOD}, `tests/test_none.py::test_a`", GOOD, "tests/test_none.py::test_a, which doesn't exist"),
        ("struck", GOOD, "struck with no reason"),
        ("struck:", GOOD, "struck with no reason"),
        (GOOD, "struck: ", "struck with no reason"),
        ("", GOOD, "names no test and no reason"),
        ("covered elsewhere", GOOD, "names no test and no reason"),
        ("`src/a.py` `read` skips it", GOOD, "names no test and no reason"),
        (GOOD, "`src/gone.py` `read` skips it", "src/gone.py, which doesn't exist"),
    ],
)
def test_s169_8_a_missing_test_or_a_reasonless_strike_fails(
    tmp_path: Path, case: str, fix: str, reason: str | None
) -> None:
    """S-169-8: a case naming a test that doesn't exist fails, and so does a struck one with no
    reason, in either table"""
    (tmp_path / "tests").mkdir()
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "a.py").touch()
    (tmp_path / "tests" / "test_new.py").write_text(
        "def test_a(): ...\nclass TestB:\n    def test_c(self): ...\n", encoding="utf-8"
    )
    found = broken(LIST.format(case=case, fix=fix), tmp_path)
    if reason is None:
        assert found == []
    else:
        assert len(found) == 1 and reason in found[0]


@pytest.mark.parametrize("text", ["# `x`\n", "## Cases\n\nNone:\n\n## Lost fixes\n\nNone\n"])
def test_s169_8_an_empty_section_gives_its_reason(tmp_path: Path, text: str) -> None:
    assert [line.partition(":")[0] for line in broken(text, tmp_path)] == ["Cases", "Lost fixes"]
