"""Spec 166's two concepts no build of phase 4.0 moved (#3336): the label registry (section 1's
table), its patterns in `domain.grammar` (section 3's `RE_ALLOWED` table), and the land window's one
rule, the last thing `model.py` declared (section 4). Each old module imports each name back"""

import ast
import re
import subprocess
import sys

import pytest

from shipmill import label_registry, model
from shipmill.domain import grammar
from shipmill.domain.items import label, window
from shipmill.domain.items import label_registry as domain_label_registry

from .test_v2_imports import SRC, imports, under


def declares(path: str) -> list[str]:
    """What the module declares: every top-level statement but its docstring, its imports and its
    `__main__` guard"""
    body = ast.parse((SRC / path).read_text(encoding="utf-8")).body
    return [
        ast.unparse(node)
        for node in body[1:]
        if not isinstance(node, ast.ImportFrom)
        and not (isinstance(node, ast.If) and ast.unparse(node.test) == "__name__ == '__main__'")
    ]


@pytest.mark.parametrize("path", ["label_registry.py", "model.py"])
def test_s166_1_the_old_module_declares_nothing_of_its_own(path: str) -> None:
    """S-166-1, spec 166 sections 1 and 4: the old module holds only the lines that import its
    names back from `domain/`"""
    assert declares(path) == []
    targets = {imp.target for imp in imports(SRC, SRC / path)} - {"shipmill.label_docs"}
    assert targets and all(under(target, ("shipmill.domain",)) for target in targets), targets


def test_s166_1_the_registry_is_the_domains_and_imported_back() -> None:
    """S-166-1: every public name `domain.items.label_registry` declares is the old module's, as the same
    object, and so are the label names `domain.items.label` holds"""
    tree = ast.parse((SRC / "domain" / "items" / "label_registry.py").read_text(encoding="utf-8"))
    names = {n.name for n in tree.body if isinstance(n, ast.ClassDef | ast.FunctionDef)}
    names |= {t.id for n in tree.body if isinstance(n, ast.Assign) for t in n.targets if isinstance(t, ast.Name)}
    names = {name for name in names if not name.startswith("_")}
    assert {"REGISTRY", "Label", "Registry", "look", "POSTPONED"} <= names
    for name in names:
        assert getattr(label_registry, name) is getattr(domain_label_registry, name), name
    for name in ("HOLD", "BLOCKER", "INCIDENT", "QUEUED", "NEEDS_DECISION", "HUMAN", "ROLE", "TEXT_WAIT", "LabelName"):
        assert getattr(label_registry, name) is getattr(label, name), name


@pytest.mark.parametrize(
    ("pattern", "text", "other"),
    [
        (grammar.LABEL_COLOR, "b60205", "#B60205"),
        (grammar.CONFIG_SECTION, "land.window", "land."),
        (grammar.CONFIG_KEY, "queued_label", "Queued"),
        (grammar.SPEC_NUMBER, "128", "28"),
        (grammar.LABEL_PLACEHOLDER, "{name}", "name"),
    ],
)
def test_s166_9_the_registrys_patterns_are_the_grammars(pattern: object, text: str, other: str) -> None:
    """S-166-9: the registry's label grammars are `domain.grammar`'s, and the registry imports no
    `re`"""
    assert isinstance(pattern, re.Pattern)
    assert pattern.fullmatch(text) and not pattern.fullmatch(other)
    assert not [i for i in imports(SRC, SRC / "domain" / "items" / "label_registry.py") if under(i.target, ("re",))]


@pytest.mark.parametrize("name", ["WindowNow", "Hold", "QueuedLine", "queued"])
def test_s166_1_the_land_windows_rule_is_the_domains(name: str) -> None:
    """S-166-1, spec 166 section 4 (S-159-17): the window's one rule is declared in `domain.items.window`,
    and `model` imports it back as the same object"""
    assert getattr(model, name) is getattr(window, name)
    assert getattr(window, name).__module__ == "shipmill.domain.items.window"


def test_s166_1_the_docs_command_still_runs_through_the_old_module() -> None:
    """S-128-9: `python -m shipmill.label_registry docs` keeps its entry point after the lift"""
    ran = subprocess.run(
        [sys.executable, "-m", "shipmill.label_registry", "docs", "--help"], capture_output=True, text=True, check=False
    )
    assert ran.returncode == 0 and "python -m shipmill.label_registry" in ran.stdout, ran.stderr
