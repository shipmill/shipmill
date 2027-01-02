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


# proves: S-161-25, S-162-21
def test_s162_21_the_switched_lines_name_items_show_and_the_graphs_places() -> None:
    triage = SKILLS / "github-issue-triage"
    for path in (triage / "SKILL.md", triage / "references" / "spec-gate.md"):
        text = " ".join(path.read_text(encoding="utf-8").split())
        assert (  # spec 161 section 10 (D-217): the take is read live at `claim N --build`
            "the root's `take` is `yes` with the action `build`; otherwise it exits 1 and writes no claim, each entry"
            " of the take's `because`" in text
        ), path
    comments = " ".join((triage / "references" / "comments.md").read_text(encoding="utf-8").split())
    assert "Still open, as shipmill read them when it wrote this comment:" in comments  # D-217: `progress --holds`
    assert "which `shipmill items show N` shows as its `detail.step`" in comments
    assert "the `src` of a blocking edge into the root" in comments
    rubric = " ".join((triage / "references" / "triage-rubric.md").read_text(encoding="utf-8").split())
    assert "the `dst` of the root's blocking edges and its direct members over `part_of`" in rubric
    landing = " ".join((SKILLS / "github-pr-triage" / "references" / "landing.md").read_text("utf-8").split())
    assert "its `detail.verdict` is the stored" in landing
    # S-162-21 as #4046 amends it (S-162-33): a conflicting pull request's hand is the gate's listing's
    hand = "the gate's listing (`shipmill gate <owner/name> --dry-run --walk`) and `shipmill status` name that hand"
    assert hand in landing


# a field spec 162 dropped from `items show`, or a field it moved into `detail`, read at the top; #4046
# (S-162-21 amended): a node's own `conditions` is section 9's, so a line may name it
OLD_FIELD = re.compile(
    r"start\.holds|model\.ItemAnswer|`(?:children|blocks|chain|plans|projects|start|verdict|walk|session|until)`"
)
DOCS = [ROOT / "docs" / name for name in ("flow.md", "foundation.md", "gate-walk.md", "domain-inventory.md")]


def old_fields(path: Path) -> list[str]:
    """Each sentence of path that names `items show` and reads a field spec 162 dropped"""
    text = path.read_text(encoding="utf-8")
    found = []
    for n, line in enumerate(text.splitlines(), 1):
        for sentence in re.split(r"(?<=[.;:])\s", line):
            if "items show" in sentence and OLD_FIELD.search(sentence):
                found.append(f"{path.relative_to(ROOT)}:{n}: {sentence[:120]}")
    return found


# proves: S-162-21
def test_s162_21_no_skill_or_doc_reads_a_field_items_show_dropped() -> None:
    assert old_fields(SKILLS / "github-issue-triage" / "SKILL.md") == []
    found = [hit for path in [*texts(), *DOCS] for hit in old_fields(path)]
    assert found == []
    assert OLD_FIELD.search("`shipmill items show N` reads its `children`")
    assert not OLD_FIELD.search("`shipmill items show N` reads a node's `conditions`")  # section 9's own
    assert OLD_FIELD.search("its `start.holds` is empty") and not OLD_FIELD.search("`detail.walk`")
    assert not OLD_FIELD.search("a note's `children K/N closed`")


# proves: S-161-25
def test_s161_25_ship_watch_description_names_shipmill_status_and_items_show() -> None:
    front = SHIP_WATCH.read_text(encoding="utf-8").split("---\n", 2)[1]
    (line,) = [x for x in front.splitlines() if x.startswith("description: ")]
    assert "`shipmill status`" in line
    assert "`shipmill items show N`" in line
    assert "--summary" not in line and "--item" not in line
