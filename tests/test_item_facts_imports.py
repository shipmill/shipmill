"""#3113: the item cache and the list read take the GitHub-JSON-to-ItemFacts codec from
item_facts, never from the triage read (state/triage.py), a script module whose reads exit;
the triage read keeps each moved name, the same object, for its own callers"""

import ast
import subprocess
import sys
from pathlib import Path

import pytest

from shipmill import item_facts
from shipmill.errors import ReleaseError
from shipmill.state import triage

SRC = Path(__file__).resolve().parents[1] / "src" / "shipmill"

MOVED = (
    "issue_facts",
    "pull_facts",
    "person_facts",
    "complete_thread",
    "item_depends",
    "PULL_DEPENDS",
    "PULL_FACTS",
    "WINDOW_INFO",
    "issue_fields",
    "COMMENTS_CAP",
)


@pytest.mark.parametrize("module", ["shipmill.item_cache", "shipmill.item_list", "shipmill.item_facts"])
def test_3113_the_cache_path_imports_no_triage_read(module: str) -> None:
    """In a fresh interpreter, importing the module leaves shipmill.state.triage unloaded"""
    probe = f"import sys, {module}; print('shipmill.state.triage' in sys.modules)"
    found = subprocess.run([sys.executable, "-c", probe], capture_output=True, text=True, check=True)
    assert found.stdout.strip() == "False", found.stderr


@pytest.mark.parametrize("name", MOVED)
def test_3113_the_triage_read_re_exports_each_moved_name(name: str) -> None:
    assert getattr(triage, name) is getattr(item_facts, name)


def test_3113_the_codec_runs_no_process_and_exits_nothing() -> None:
    """item_facts imports no subprocess or argparse and names no SystemExit or sys"""
    tree = ast.parse((SRC / "item_facts.py").read_text(encoding="utf-8"))
    imported = {
        alias.name.split(".")[0]
        for node in ast.walk(tree)
        if isinstance(node, ast.Import | ast.ImportFrom)
        for alias in (node.names if isinstance(node, ast.Import) else [ast.alias(node.module or "")])
    }
    assert not imported & {"subprocess", "argparse", "sys", "os"}
    names = {node.id for node in ast.walk(tree) if isinstance(node, ast.Name)}
    assert "SystemExit" not in names


def test_3113_a_time_the_codec_refuses_is_a_release_error_and_the_triage_read_still_exits() -> None:
    with pytest.raises(ReleaseError, match="without a timezone"):
        item_facts.timestamp("2026-01-02T03:04:05")
    with pytest.raises(SystemExit) as exited:
        triage.timestamp("2026-01-02T03:04:05")
    assert exited.value.code == 2
    assert triage.timestamp("2026-01-02T03:04:05Z") == item_facts.timestamp("2026-01-02T03:04:05Z")
