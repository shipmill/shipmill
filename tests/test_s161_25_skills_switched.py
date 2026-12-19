"""Spec 161 section 5 (S-161-25): the skills and docs/flow.md name no dropped command
(`status --item`, `queue`, `status --summary`); they read `items show N` and its fields instead,
and github-ship-watch's description names `shipmill status` and `items show N`"""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SKILLS = ROOT / "skills"
FLOW = ROOT / "docs" / "flow.md"
SHIP_WATCH = SKILLS / "github-ship-watch" / "SKILL.md"

# `shipmill queue`, `uvx shipmill==0.340.0 queue`, `shipmill==<version> queue`; never `fleet.py queue`
DROPPED = re.compile(r"status --item|status --summary|\bshipmill(?:==\S+)? queue\b")


def texts() -> list[Path]:
    paths = [p for p in sorted(SKILLS.rglob("*")) if p.is_file() and "__pycache__" not in p.parts]
    return [p for p in paths if p.suffix in (".md", ".py", ".json", ".toml", ".sh", ".txt", ".yml", ".yaml")]


def named(path: Path) -> list[str]:
    lines = path.read_text(encoding="utf-8").splitlines()
    return [f"{path.relative_to(ROOT)}:{n}" for n, line in enumerate(lines, 1) if DROPPED.search(line)]


# proves: S-161-25
def test_s161_25_the_pattern_catches_each_dropped_form_and_spares_the_fleet_queue() -> None:
    for line in (
        "run `shipmill status --item N --json`",
        "`status --item` names it",
        "`shipmill status --summary`",
        "`shipmill queue`",
        "`uvx shipmill==0.340.0 queue`",
        "`uvx shipmill==<version> queue`",
    ):
        assert DROPPED.search(line), line
    for line in ("`fleet.py queue --fleet <file>`", "the maintainer's queue", "`shipmill items show N`"):
        assert DROPPED.search(line) is None, line


# proves: S-161-25
def test_s161_25_no_skill_file_names_a_dropped_command() -> None:
    files = texts()
    assert SHIP_WATCH in files
    assert [hit for path in files for hit in named(path)] == []


# proves: S-161-25
def test_s161_25_no_line_of_flow_names_a_dropped_command() -> None:
    assert named(FLOW) == []
    flow = " ".join(FLOW.read_text(encoding="utf-8").split())
    assert "`shipmill items show G-3`" in flow


# proves: S-161-25
def test_s161_25_the_switched_lines_name_items_show_and_the_field_they_read() -> None:
    triage = SKILLS / "github-issue-triage"
    for path in (triage / "SKILL.md", triage / "references" / "spec-gate.md"):
        text = " ".join(path.read_text(encoding="utf-8").split())
        assert (
            "`shipmill items show N --fresh --json` and starts a build only when its `start.holds` is empty" in text
        ), path
    comments = " ".join((triage / "references" / "comments.md").read_text(encoding="utf-8").split())
    assert "Still open, as `shipmill items show {n}` reads its `conditions` now:" in comments
    assert "which `shipmill items show N` shows as its `step`" in comments


# proves: S-161-25
def test_s161_25_ship_watch_description_names_shipmill_status_and_items_show() -> None:
    front = SHIP_WATCH.read_text(encoding="utf-8").split("---\n", 2)[1]
    (line,) = [x for x in front.splitlines() if x.startswith("description: ")]
    assert "`shipmill status`" in line
    assert "`shipmill items show N`" in line
    assert "--summary" not in line and "--item" not in line
