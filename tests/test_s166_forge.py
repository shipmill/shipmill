"""Spec 166 section 8, build 8 (#3274): `forge/` holds GitHub's reads, `GitHubReads` and
`GitHubDirection` (`forge.reads`), the list read (`forge.item_list`) and the facts' extraction
(`forge.item_facts`), lifted from `item_cache.py`, `item_list.py` and `item_facts.py`; the
listing's types are `domain.items.listing`'s, which `store` reads too. Each old module imports the
moved names back"""

import ast
import inspect
from pathlib import Path

from shipmill import item_cache, item_facts, item_list, label_registry
from shipmill.domain.items import label, listing
from shipmill.forge import item_facts as forge_facts
from shipmill.forge import item_list as forge_list
from shipmill.forge import reads

from .test_s158_triage_facts import BOT, REPO, issue, said
from .test_v2_imports import SRC, imports, under


def declared(path: Path) -> set[str]:
    """The functions and classes a module declares at its top level"""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    return {n.name for n in tree.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))}


def test_s166_24_the_github_reads_are_in_forge() -> None:
    """S-166-24 (S-1): `GitHubReads` and `GitHubDirection` are declared in `forge.reads`, and
    `item_cache` imports each back as the same object, declaring neither"""
    for name in ("GitHubReads", "GitHubDirection"):
        found = getattr(reads, name)
        assert found.__module__ == "shipmill.forge.reads", name
        assert getattr(item_cache, name) is found, name
    for name in ("REPOSITORY", "BATCH", "DIRECTION_TREE", "DIRECTION_TEXT", "words"):
        assert getattr(item_cache, name) is getattr(reads, name), name
    assert not declared(SRC / "item_cache.py") & {"GitHubReads", "GitHubDirection", "words"}


def test_s166_24_item_list_and_item_facts_are_in_forge() -> None:
    """S-166-24 (S-1): the list read and the facts' extraction are the modules `forge.item_list`
    and `forge.item_facts`; the old modules declare no function or class but the two signatures
    the old tree's callers pass `marker` to, and import every name back as the same object"""
    assert (SRC / "forge" / "item_list.py").is_file() and (SRC / "forge" / "item_facts.py").is_file()
    assert declared(SRC / "item_list.py") == set()
    assert declared(SRC / "item_facts.py") == {"issue_facts", "pull_facts"}
    for name in ("read", "with_lines", "branch_head", "listed", "GraphQL", "PAGE", "DEFAULT_HEAD", "TEXT_WAIT"):
        assert getattr(item_list, name) is getattr(forge_list, name), name
    for name in ("complete_thread", "item_depends", "issue_fields", "text_marks", "own_text", "PULL_FACTS"):
        assert getattr(item_facts, name) is getattr(forge_facts, name), name


def test_s166_24_the_listing_is_the_domains() -> None:
    """S-166-24, S-166-22: the listing's types are `domain.items.listing`'s, which the list read makes
    and `store` keeps without either importing the other; the old module imports them back"""
    for name in ("Listing", "Listed", "Blocker", "Source"):
        assert getattr(item_list, name) is getattr(listing, name) is getattr(forge_list, name), name
        assert getattr(listing, name).__module__ == "shipmill.domain.items.listing", name
    stored = {
        imp.target
        for path in sorted((SRC / "store").rglob("*.py"))
        for imp in imports(SRC, path)
        if under(imp.target, ("shipmill.domain.items.listing", "shipmill.item_list", "shipmill.forge"))
    }
    assert stored == {"shipmill.domain.items.listing"}


def test_s166_24_the_label_names_the_listing_reads_are_the_domains() -> None:
    """The `needs-decision`, `human` and `role:` names are `domain.items.label`'s, and the registry's
    are the same objects"""
    for name in ("NEEDS_DECISION", "HUMAN", "ROLE", "TEXT_WAIT"):
        assert getattr(label_registry, name) is getattr(label, name), name
    assert (label.NEEDS_DECISION, label.HUMAN, label.ROLE) == ("needs-decision", "human", "role:")


def test_s166_23_the_forge_extraction_takes_no_marker() -> None:
    """S-166-23 (S-8): `forge.item_facts`' `issue_facts` and `pull_facts` take no `marker`; the
    old module's, which the old tree's callers pass it to positionally, read the same facts"""
    for name in ("issue_facts", "pull_facts"):
        assert "marker" not in inspect.signature(getattr(forge_facts, name)).parameters, name
        assert list(inspect.signature(getattr(item_facts, name)).parameters)[2] == "marker", name
    node = issue(said("Looks right"))
    assert item_facts.issue_facts(dict(node), REPO, "Triage:", BOT) == forge_facts.issue_facts(dict(node), REPO, BOT)


def test_s166_24_the_forge_extraction_runs_no_process() -> None:
    """#3113 for the lifted module: `forge.item_facts` imports no subprocess, argparse, sys or os
    and names no SystemExit, and `item_list` keeps pool's prose patterns out of `forge`"""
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
    assert item_list.REFERENCE.search("see acme/widget#12") is not None
