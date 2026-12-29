"""Spec 176, slice 2: no flat module only imports names back, each importer names the module that declares the
name, and no text of the product names a module that doesn't exist"""

import ast
import re
from collections.abc import Iterator
from pathlib import Path

import pytest

from shipmill.forge import budget

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "src" / "shipmill"
V2 = {"commands", "domain", "forge", "host", "ops", "policy", "present", "reconcile", "store", "views"}
MODULES = {
    ".".join(("shipmill", *p.relative_to(SRC).with_suffix("").parts)).removesuffix(".__init__"): p
    for p in SRC.rglob("*.py")
}
FLAT = {m: p for m, p in MODULES.items() if m not in ("shipmill", "shipmill.__main__") and m.split(".")[1] not in V2}
PLACES = ("src", "skills", "hooks", ".github", "hatch_build.py", "pyproject.toml")  # S-176-3's
DOTTED = re.compile(r"(?<![\w./@-])shipmill((?:\.[A-Za-z_]\w*)+)")
PATH = re.compile(r"(?<![\w.-])(?:src/)?shipmill/((?:\w+/)*\w+\.py)\b")
FILES = {"toml", "yml", "json", "gate"}  # shipmill.toml and the like, and launchd's label


def back(node: ast.stmt) -> bool:
    """A statement that declares nothing: an import, a docstring, `__all__`, or another name for an imported one"""
    if isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name):
        return node.targets[0].id == "__all__" or isinstance(node.value, ast.Name | ast.Attribute)
    return isinstance(node, ast.Import | ast.ImportFrom | ast.Expr)


def only_imports(source: str) -> bool:
    body = ast.parse(source).body
    return any(isinstance(n, ast.Import | ast.ImportFrom) for n in body) and all(back(n) for n in body)


def imported(source: str) -> set[str]:
    """The names a module's top level binds by an import"""
    nodes = [n for n in ast.parse(source).body if isinstance(n, ast.Import | ast.ImportFrom)]
    return {a.asname or a.name for n in nodes for a in n.names}


def test_s176_2_no_flat_module_only_imports_names_back() -> None:
    assert [m for m, path in FLAT.items() if only_imports(path.read_text(encoding="utf-8"))] == []
    assert only_imports('"""Doc"""\nfrom shipmill.domain import Hub as Hub\nOld = Hub\n__all__ = ["Hub"]\n')
    assert not only_imports("from shipmill.domain import Hub\n\n\ndef own() -> None: ...\n")


def borrowed(tree: ast.Module) -> Iterator[str]:
    """Each name an importer takes from a flat module that itself only imports it"""
    local: dict[str, str] = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module is not None and not node.level:
            local |= {a.asname or a.name: m for a in node.names if (m := f"{node.module}.{a.name}") in FLAT}
            if node.module in FLAT:
                yield from (f"{node.module}.{a.name}" for a in node.names if a.name in BACK[node.module])
        elif isinstance(node, ast.Import):
            local |= {a.asname: a.name for a in node.names if a.asname is not None and a.name in FLAT}
    for node in ast.walk(tree):
        if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) and node.value.id in local:
            module = local[node.value.id]
            if node.attr in BACK[module]:
                yield f"{module}.{node.attr}"


BACK = {m: imported(path.read_text(encoding="utf-8")) for m, path in FLAT.items()}


def test_s176_2_every_importer_names_the_module_that_declares_the_name() -> None:
    found = {
        str(path.relative_to(ROOT)): names
        for root in ("src", "tests", "skills", "hooks")
        for path in sorted((ROOT / root).rglob("*.py"))
        if (names := sorted(set(borrowed(ast.parse(path.read_text(encoding="utf-8"))))))
    }
    assert found == {}


def missing(text: str) -> list[str]:
    """Each module a text names, dotted or by its path, that doesn't exist"""
    found = [m[0] for m in PATH.finditer(text) if not (SRC / m[1]).is_file()]
    for match in DOTTED.finditer(text):
        module, parts = "shipmill", match[1].split(".")[1:]
        if parts[0] in FILES:
            continue
        for part in (p for p in parts if not p.startswith("__")):
            if f"{module}.{part}" in MODULES:
                module = f"{module}.{part}"
                continue
            package = MODULES[module]
            if package.name == "__init__.py" and not re.search(rf"\b{part}\b", package.read_text(encoding="utf-8")):
                found.append(match[0])
            break
    return found


def test_s176_3_no_text_names_a_module_that_does_not_exist() -> None:
    found = []
    for place in PLACES:
        base = ROOT / place
        for path in sorted(base.rglob("*")) if base.is_dir() else [base]:
            if path.is_file() and "__pycache__" not in path.parts:
                found += [f"{path.relative_to(ROOT)}: {name}" for name in missing(path.read_text(encoding="utf-8"))]
    assert found == []


@pytest.mark.parametrize(
    ("text", "names"),
    [
        ('[python, "-m", "shipmill.github_wait", "run"]', ["shipmill.github_wait"]),
        ("reads src/shipmill/no_such.py", ["src/shipmill/no_such.py"]),
        ("`shipmill.domain.no_such.thing`", ["shipmill.domain.no_such.thing"]),
        ("`shipmill.forge.budget.main`, shipmill.cli_command and .github/shipmill.toml", []),
    ],
)
def test_s176_3_a_missing_module_is_seen_dotted_and_as_a_path(text: str, names: list[str]) -> None:
    assert missing(text) == names


def test_s176_3_the_wait_for_githubs_limit_starts_v2s_module() -> None:
    text = budget.shim_text(Path("/py"), Path("/gh"), budget.Bucket("host"), budget.Priority.SESSION)
    [module] = DOTTED.findall(text)
    assert MODULES[f"shipmill{module}"] == SRC / "forge" / "budget.py"
