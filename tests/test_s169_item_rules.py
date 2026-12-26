"""Spec 169 slice 4 (S-169-14): the triage rules and the state table are declared in
`domain/items/item_rules.py`, what they read of an item's text in `domain/items/item_text.py`, and the old
modules import each name back. What each rule answers is held by the tests written before the lift,
which reach it by its old name"""

import datetime as dt
import importlib
import inspect
import json
import subprocess
import sys

import pytest

from shipmill import item_facts
from shipmill.domain import grammar
from shipmill.domain.items import item_rules, item_text, triage_states
from shipmill.forge import item_facts as codec

from . import triage_rules
from .test_s169_mark_readers import declared
from .test_triage_state import issue
from .test_v2_imports import ALLOWED, SRC, imports, under

LIFTED = ("item_rules", "item_text", "triage_states")
REPO = ("o", "r")
NOW = dt.datetime(2026, 12, 23, tzinfo=dt.UTC)


def names(path: str) -> set[str]:
    return {one for one in declared(path) if one.isidentifier()}


def test_s169_14_the_rules_and_the_state_table_are_domains() -> None:
    """S-169-14: `domain/items/item_rules.py` declares the rules and `STATES`, and the old module holds
    import lines alone, each name the same object"""
    ours = names("domain/items/item_rules.py")
    assert {"STATES", "StateRow", "TriageRules", "classify_open", "read_state", "pull_row", "held_by"} <= ours
    assert declared("item_rules.py") == set()
    assert {i.target for i in imports(SRC, SRC / "item_rules.py")} == {
        "shipmill.domain.grammar",
        "shipmill.domain.items.item_rules",
        "shipmill.domain.items.item_text",
    }
    old = importlib.import_module("shipmill.item_rules")
    for one in ours:
        assert getattr(old, one) is getattr(item_rules, one), one
    assert old.SEGMENT is grammar.SEGMENT and old.glob_regex is grammar.glob_regex


def test_s169_14_what_the_rules_read_of_a_text_is_domains() -> None:
    """S-169-14: each name of `domain/items/item_text.py` is declared there alone, and `forge.item_facts`
    and `item_facts` give the same object"""
    ours = names("domain/items/item_text.py")
    assert ours and not ours & names("forge/item_facts.py")
    for one in ours - {"extracted"}:  # the item cache's own, read from here alone (spec 173)
        assert getattr(codec, one) is getattr(item_text, one), one
        if hasattr(item_facts, one):
            assert getattr(item_facts, one) is getattr(item_text, one), one


@pytest.mark.parametrize("name", LIFTED)
def test_s169_14_a_lifted_module_needs_no_entry(name: str) -> None:
    """S-169-14: `ALLOWED` has no entry for `domain.items.triage_states`, nor for what this slice lifted or
    `forge.item_facts`, and each module imports nothing of shipmill's outside `domain`"""
    assert not {f"shipmill.domain.items.{name}", "shipmill.forge.item_facts"} & {module for module, *_ in ALLOWED}
    ours = {i.target for i in imports(SRC, SRC / "domain" / "items" / f"{name}.py") if under(i.target, ("shipmill",))}
    assert ours and all(under(target, ("shipmill.domain",)) for target in ours), ours


@pytest.mark.parametrize("name", LIFTED)
def test_s169_14_each_loads_alone(name: str) -> None:
    """S-169-14: the module loads first in a fresh process, with none of the old tree behind it, the
    triage read's script module included"""
    code = (
        f"import json, sys, shipmill.domain.items.{name}; "
        "print(json.dumps(sorted(m for m in sys.modules if m.startswith('shipmill'))))"
    )
    ran = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True)
    loaded = json.loads(ran.stdout)
    assert f"shipmill.domain.items.{name}" in loaded
    assert [module for module in loaded if module != "shipmill" and not under(module, ("shipmill.domain",))] == []


def test_s169_14_the_table_triage_states_reads_is_the_rules() -> None:
    """S-169-14: `triage_states` types the rows of the lifted table, one for one"""
    assert list(triage_states.states()) == [row.name for row in item_rules.STATES]


def test_s169_14_the_rule_takes_its_time_and_the_read_gives_it() -> None:
    """S-169-14, spec 166 section 3: `domain` reads no clock, so `classify_open` requires ``now``;
    the triage read's own takes the clock's when its caller names none"""
    now = inspect.signature(item_rules.classify_open).parameters["now"]
    assert now.default is inspect.Parameter.empty and now.kind is inspect.Parameter.KEYWORD_ONLY
    with pytest.raises(TypeError, match="now"):
        item_rules.classify_open(issue(), "postponed", {}, None, REPO)  # type: ignore[call-arg]
    read = item_rules.classify_open(issue(), "postponed", {}, None, REPO, now=NOW)
    assert read[0] == "NEW" and triage_rules.classify_open(issue(), "Triage", "postponed", {}, None, REPO) == read
