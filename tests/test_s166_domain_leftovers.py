"""Spec 166's two concepts no build of phase 4.0 moved (#3336): the label registry (section 1's
table), its patterns in `domain.grammar` (section 3's `RE_ALLOWED` table), and the land window's one
rule, the last thing `model.py` declared (section 4). Each old module imports each name back"""

import ast
import re

import pytest

from shipmill.domain import grammar
from shipmill.domain.items import window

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
    """S-166-1, spec 166 section 4 (S-159-17): the window's one rule is declared in `domain.items.window`"""
    assert getattr(window, name).__module__ == "shipmill.domain.items.window"
