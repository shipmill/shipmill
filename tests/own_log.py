"""This repo's own decisions log, read as one text whichever form it has"""

from pathlib import Path

from shipmill.host.decision_file import DecisionFile

ROOT = Path(__file__).resolve().parents[1]


def text() -> str:
    """Every entry, by number, a blank line between two"""
    found = DecisionFile.found(ROOT)
    assert found is not None
    return "\n".join(found.log().files.values())
