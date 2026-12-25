"""#1922, D-130: every needs-decision template in the skills carries its needs-decision marker
naming a known zone id under its visible line (spec 160); `shipmill decision ask` refuses a
question without one (spec 150, tests in test_s150_ask_decide.py)"""

import re
from pathlib import Path

from shipmill.policy.decide import ReleaseZone, Zone

# Every needs-decision template in the skills names its zone in its marker


SKILLS = Path(__file__).resolve().parents[1] / "skills"
MARKER = re.compile(r"<!-- shipmill:needs-decision(?: \S+)* -->")
ZONE_KEY = re.compile(r" zone=(\S+)")
VISIBLE = re.compile(r"Asks @\S+ to decide\b.*\.")  # the marker's visible line, right above it
PLACEHOLDER = re.compile(r"<[a-z-]+>|\{[a-z-]+\}")  # such as <id> or {zone}
KNOWN = {zone.value for zone in Zone} | {zone.value for zone in ReleaseZone}


def _templates() -> list[tuple[str, int, str, str]]:
    """Each template block in the skills holding a needs-decision marker on a line of its own: its
    file under skills/, its line, the marker, and the line above it"""
    found = []
    for path in sorted(SKILLS.rglob("*.md")):
        lines = path.read_text(encoding="utf-8").split("\n")
        for at, line in enumerate(lines):
            if MARKER.fullmatch(line.strip()) is not None:
                found.append((path.relative_to(SKILLS).as_posix(), at + 1, line.strip(), lines[at - 1].strip()))
    return found


def test_1922_the_skills_hold_needs_decision_templates() -> None:
    assert len(_templates()) >= 10


def test_1922_every_needs_decision_template_in_the_skills_carries_its_zone() -> None:
    missing = []
    for name, line, marker, above in _templates():
        zone = ZONE_KEY.search(marker)
        known = zone is not None and (zone.group(1) in KNOWN or PLACEHOLDER.fullmatch(zone.group(1)) is not None)
        if not known or VISIBLE.fullmatch(above) is None:
            missing.append(f"{name}:{line}: {above} / {marker}")
    assert missing == []


def test_1922_no_skill_writes_a_legacy_needs_decision_line() -> None:
    legacy = re.compile(r"<!-- shipmill:(?:needs-decision|zone|head|direction-recheck) -->|<!-- shipmill:zone ")
    found = [
        f"{path.relative_to(SKILLS).as_posix()}:{n}"
        for path in sorted(SKILLS.rglob("*.md"))
        for n, line in enumerate(path.read_text(encoding="utf-8").split("\n"), 1)
        if legacy.search(line)
    ]
    assert found == []
