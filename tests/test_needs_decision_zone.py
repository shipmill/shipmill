"""#1922, D-130: every needs-decision template in the skills carries a zone line naming a known
zone id; `shipmill decision ask` refuses a question without one (spec 150, tests in
test_s150_ask_decide.py)"""

import re
from pathlib import Path

from shipmill.decide import ReleaseZone, Zone

# Every needs-decision template in the skills carries its zone line


MARKER = "<!-- shipmill:needs-decision -->"
SKILLS = Path(__file__).resolve().parents[1] / "skills"
MARKER_LINE = re.compile(r"<!-- shipmill[:-].*-->")
ZONE_LINE = re.compile(r"<!-- shipmill:zone (\S+)(?: .*)? -->")
PLACEHOLDER = re.compile(r"<[a-z-]+>|\{[a-z-]+\}")  # such as <id> or {zone}
KNOWN = {zone.value for zone in Zone} | {zone.value for zone in ReleaseZone}


def _templates() -> list[tuple[str, int, list[str]]]:
    """Each template block in the skills whose first line is the needs-decision marker: its file
    under skills/, its line, and its marker lines at the top"""
    found = []
    for path in sorted(SKILLS.rglob("*.md")):
        lines = path.read_text(encoding="utf-8").split("\n")
        for at, line in enumerate(lines):
            if line.strip() != MARKER:
                continue
            top = [MARKER]
            rest = [part.strip() for part in lines[at + 1 :]]
            while rest and MARKER_LINE.fullmatch(rest[0]) is not None:
                top.append(rest.pop(0))
            found.append((path.relative_to(SKILLS).as_posix(), at + 1, top))
    return found


def test_1922_the_skills_hold_needs_decision_templates() -> None:
    assert len(_templates()) >= 10


def test_1922_every_needs_decision_template_in_the_skills_carries_its_zone_line() -> None:
    missing = []
    for name, line, top in _templates():
        zones = [found.group(1) for found in map(ZONE_LINE.fullmatch, top[1:]) if found is not None]
        if not any(zone in KNOWN or PLACEHOLDER.fullmatch(zone) is not None for zone in zones):
            missing.append(f"{name}:{line}: {top}")
    assert missing == []
