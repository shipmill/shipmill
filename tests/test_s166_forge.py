"""Spec 166 section 8, build 8 (#3274): `forge/` holds GitHub's reads, `GitHubReads` and
`GitHubDirection` (`forge.reads`), the list read (`forge.item_list`) and the facts' extraction
(`forge.item_facts`), lifted from `item_cache.py`, `item_list.py` and `item_facts.py`; the
listing's types are `domain.items.listing`'s, which `store` reads too"""

import ast
import inspect

from shipmill.domain.items import label, listing, pool_text
from shipmill.forge import item_facts as forge_facts
from shipmill.forge import item_list as forge_list
from shipmill.forge import reads

from .test_v2_imports import SRC, imports, under


def test_s166_24_the_github_reads_are_in_forge() -> None:
    """S-166-24 (S-1): `GitHubReads` and `GitHubDirection` are declared in `forge.reads`"""
    for name in ("GitHubReads", "GitHubDirection"):
        found = getattr(reads, name)
        assert found.__module__ == "shipmill.forge.reads", name


def test_s166_24_item_list_and_item_facts_are_in_forge() -> None:
    """S-166-24 (S-1): the list read and the facts' extraction are the modules `forge.item_list`
    and `forge.item_facts`"""
    assert (SRC / "forge" / "item_list.py").is_file() and (SRC / "forge" / "item_facts.py").is_file()


def test_s166_24_the_listing_is_the_domains() -> None:
    """S-166-24, S-166-22: the listing's types are `domain.items.listing`'s, which the list read makes
    and `store` keeps without either importing the other"""
    for name in ("Listing", "Listed", "Blocker", "Source"):
        assert getattr(listing, name) is getattr(forge_list, name), name
        assert getattr(listing, name).__module__ == "shipmill.domain.items.listing", name
    stored = {
        imp.target
        for path in sorted((SRC / "store").rglob("*.py"))
        for imp in imports(SRC, path)
        if under(imp.target, ("shipmill.domain.items.listing", "shipmill.forge"))
    }
    assert stored == {"shipmill.domain.items.listing"}


def test_s166_24_the_label_names_the_listing_reads_are_the_domains() -> None:
    """The `needs-decision`, `human` and `role:` names are `domain.items.label`'s"""
    assert (label.NEEDS_DECISION, label.HUMAN, label.ROLE) == ("needs-decision", "human", "role:")


def test_s166_23_the_forge_extraction_takes_no_marker() -> None:
    """S-166-23 (S-8): `forge.item_facts`' `issue_facts` and `pull_facts` take no `marker`"""
    for name in ("issue_facts", "pull_facts"):
        assert "marker" not in inspect.signature(getattr(forge_facts, name)).parameters, name


def test_s166_24_the_forge_extraction_runs_no_process() -> None:
    """#3113 for the lifted module: `forge.item_facts` imports no subprocess, argparse, sys or os
    and names no SystemExit, and pool's prose patterns stay out of `forge`"""
    tree = ast.parse((SRC / "forge" / "item_facts.py").read_text(encoding="utf-8"))
    imported = {
        alias.name.split(".")[0]
        for node in ast.walk(tree)
        if isinstance(node, ast.Import | ast.ImportFrom)
        for alias in (node.names if isinstance(node, ast.Import) else [ast.alias(node.module or "")])
    }
    assert not imported & {"subprocess", "argparse", "sys", "os"}
    assert "SystemExit" not in {node.id for node in ast.walk(tree) if isinstance(node, ast.Name)}
    assert not hasattr(forge_list, "REFERENCE") and not hasattr(forge_list, "FENCE")
    assert pool_text.REFERENCE.search("see acme/widget#12") is not None
