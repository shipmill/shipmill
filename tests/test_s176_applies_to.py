"""Spec 176: a decision that stands applies to code that is there (S-176-8), or a change's check against the
decisions it touches misses it"""

import re
from pathlib import Path

from shipmill.domain.gate.decision_log import LogEntry, parse

ROOT = Path(__file__).resolve().parent.parent
PACKAGE = "src/shipmill/"


def entries() -> list[LogEntry]:
    found, problems = parse((ROOT / "docs" / "decisions.md").read_text(encoding="utf-8"))
    assert problems == []
    return list(found)


def gone(log: list[LogEntry], root: Path) -> list[str]:
    """Each path under the package that a standing decision's line names and root doesn't hold"""
    return [
        f"D-{entry.number}: {path}"
        for entry in log
        if entry.active
        for path in re.findall(rf"{PACKAGE}[\w./*-]*", entry.fields["Applies to"])
        if not (any(root.glob(path)) if "*" in path else (root / path).exists())
    ]


# proves: S-176-8
def test_s176_8_a_standing_decision_names_no_module_that_is_gone(tmp_path: Path) -> None:
    log = entries()
    assert gone(log, ROOT) == []
    assert "D-249: src/shipmill/policy/settings.py" in gone(log, tmp_path)


# proves: S-176-8
def test_s176_8_the_two_decisions_on_deprecated_keys_are_superseded() -> None:
    by = {entry.number: entry.fields.get("Superseded by") for entry in entries()}
    assert (by[63], by[64]) == ("D-249", "D-250")
