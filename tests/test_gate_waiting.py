"""Spec 003: the gate records how long a session waits on you and stops it at
max_wait_minutes; D-161 (#2487) removed its desktop notification"""

import re
import tomllib
from pathlib import Path


def agents_block(doc: str) -> dict[str, object]:
    block = doc.split("[agents]\n", 1)[1].split("```", 1)[0]
    keys: dict[str, object] = tomllib.loads(f"[agents]\n{block}")["agents"]
    return keys


def test_s003_16_the_docs_document_the_wait_key_and_the_record() -> None:
    root = Path(__file__).resolve().parents[1]
    skill = (root / "skills" / "shipmill-setup" / "SKILL.md").read_text(encoding="utf-8")
    gate_section = skill.split("\n## The gate\n", 1)[1].split("\n## ", 1)[0]
    modes = (root / "docs" / "design" / "agent-modes.md").read_text(encoding="utf-8")
    install = (root / "docs" / "install.md").read_text(encoding="utf-8")
    for doc in (gate_section, modes, install):
        keys = agents_block(doc)
        assert keys["max_wait_minutes"] == 15
        assert "notify" not in keys and "remind_hours" not in keys  # D-161
    hand_over = gate_section.split("**Hand over.**", 1)[1]
    assert "max_wait_minutes" in hand_over and "remind_hours" not in hand_over
    assert "waiting.json" in modes
    for shown in ("no question", "no time it blocked", "no issue"):
        assert shown in modes
    watch = (root / "skills" / "github-ship-watch" / "SKILL.md").read_text(encoding="utf-8")
    gate_py = (root / "src" / "shipmill" / "reconcile" / "tick.py").read_text(encoding="utf-8")
    for text in (skill, modes, watch, gate_py):
        cited = set(re.findall(r"\bD-\d+\b", text))
        assert "D-11" not in cited and "D-13" not in cited and "D-15" in cited


def test_2487_setup_writes_none_of_the_three_wait_keys_into_a_headless_section() -> None:
    """The setup skill's [agents] block marks max_wait_minutes interactive only, and its
    instructions leave all three keys out of a headless section"""
    root = Path(__file__).resolve().parents[1]
    skill = (root / "skills" / "shipmill-setup" / "SKILL.md").read_text(encoding="utf-8")
    gate_section = skill.split("\n## The gate\n", 1)[1].split("\n## ", 1)[0]
    block = gate_section.split("[agents]\n", 1)[1].split("```", 1)[0]
    wait_line = next(line for line in block.splitlines() if line.strip().startswith("max_wait_minutes"))
    assert "interactive only" in wait_line
    prose = " ".join(gate_section.split())
    assert "A headless section writes none of `max_wait_minutes`, `notify`, and `remind_hours`" in prose, (
        "setup must say a headless [agents] section gets none of the three keys"
    )
