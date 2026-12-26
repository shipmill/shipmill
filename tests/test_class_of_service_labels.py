"""Spec 070: the class-of-service labels say what a person chose, product intake's accept
step names them, and the spec gate's split never puts one on a build issue"""

import re
from pathlib import Path

from shipmill.domain.items.label_registry import look

ROOT = Path(__file__).resolve().parents[1]
OPPORTUNITY = ROOT / "skills" / "product-intake" / "references" / "opportunity.md"
SPEC_GATE = ROOT / "skills" / "github-issue-triage" / "references" / "spec-gate.md"
CLASSES = ("expedite", "fixed-date")


def flat(text: str) -> str:
    return re.sub(r"\s+", " ", text)


def test_s070_14_the_class_labels_describe_the_choice_not_unbuilt_behaviour() -> None:
    """S-070-14: setup never rewrites a label that is there, so a description must hold before the release
    behaviour of spec 070 is built"""
    found = {name: look(name) for name in CLASSES}
    assert {name: color for name, (color, _) in found.items()} == {"expedite": "b60205", "fixed-date": "fbca04"}
    assert all(description.startswith("Class of service: ") for _, description in found.values())


def test_s070_15_the_opportunity_comment_names_the_classes_beside_planned() -> None:
    text = OPPORTUNITY.read_text(encoding="utf-8")
    section = text.split("## Intake's triage line on the opportunity", 1)[1].split("\n## ", 1)[0]
    blocks = re.findall(r"```markdown\n(.*?)```", section, re.S)
    assert len(blocks) == 2
    for block in blocks:  # the accept question, with and without a goal served
        accept = block.index("`shipmill opportunity accept")
        assert all(block.index(f"`{label}`") > accept for label in CLASSES), block
    served = flat(blocks[0])
    assert "accept it, then add `expedite`, or `fixed-date` with a due date on the milestone it is in" in served
    prose = flat(section)
    assert "only a label a person adds counts, so never add `expedite` or `fixed-date` yourself" in prose
    assert "never copy one onto a build issue" in prose


def test_s070_15_the_spec_gate_files_build_issues_with_no_class_label() -> None:
    split = SPEC_GATE.read_text(encoding="utf-8").split("### Split it into build issues", 1)[1].split("\n### ", 1)[0]
    step = flat(split.split("2. **File them in order.**", 1)[1].split("\n3. ", 1)[0])
    assert "File a build issue with no class label, `expedite` or `fixed-date`, even when the feature issue" in step
    assert "never copy it onto them" in step
    specs = (ROOT / "skills" / "github-issue-triage" / "scripts" / "specs.py").read_text(encoding="utf-8")
    assert not any(label in specs for label in CLASSES)  # split prints no label for a build issue
