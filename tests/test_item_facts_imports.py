"""#3113: the item cache and the list read take the GitHub-JSON-to-ItemFacts codec from
item_facts, never from the triage read (commands/state_triage.py), a script module whose reads exit"""

import subprocess
import sys
from pathlib import Path

import pytest

from shipmill.domain.errors import ShipmillError
from shipmill.domain.items import item_text

SRC = Path(__file__).resolve().parents[1] / "src" / "shipmill"


@pytest.mark.parametrize("module", ["shipmill.store.cache", "shipmill.forge.item_list", "shipmill.forge.item_facts"])
def test_3113_the_cache_path_imports_no_triage_read(module: str) -> None:
    """In a fresh interpreter, importing the module leaves shipmill.commands.state_triage unloaded"""
    probe = f"import sys, {module}; print('shipmill.commands.state_triage' in sys.modules)"
    found = subprocess.run([sys.executable, "-c", probe], capture_output=True, text=True, check=True)
    assert found.stdout.strip() == "False", found.stderr


def test_3113_a_time_the_codec_refuses_is_a_release_error() -> None:
    with pytest.raises(ShipmillError, match="without a timezone"):
        item_text.timestamp("2026-01-02T03:04:05")
    assert item_text.timestamp("2026-01-02T03:04:05Z").tzinfo is not None
