"""Spec 166's two criteria about its record rather than its code: D-220 in the decisions log
(S-166-33), and each build pull request's body stating its lines (S-166-34), checked when the
last build (#3277) verified the whole spec"""

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DECISIONS = ROOT / "docs" / "decisions.md"
BUILD_LINES = Path(__file__).resolve().parent / "fixtures" / "s166_34_build_lines.json"

BUILDS = {
    1: 3279,
    2: 3282,
    3: 3286,
    4: 3329,
    5: 3297,
    6: 3301,
    7: 3288,
    8: 3290,
    9: 3296,
    10: 3300,
}
"""Each 4.0 build before the last, by its row of section 12, and the merged pull request that
built it; the last (#3277) states its lines in its own body"""


def decision(number: int) -> str:
    """The text of `D-<number>`'s entry in the decisions log"""
    text = DECISIONS.read_text(encoding="utf-8")
    start = text.index(f"\n## D-{number}:")
    end = text.find("\n## D-", start + 1)
    return text[start : end if end != -1 else len(text)]


def test_s166_33_decisions_holds_d_220_naming_what_section_13_rewords() -> None:
    """S-166-33: D-220 supersedes D-63 for `policy/`, rewords D-64, D-124, D-188, D-62, D-197,
    D-192, D-193, D-213 and D-214, and names spec 166"""
    entry = decision(220)
    assert "Supersedes D-63 for `policy/`" in entry
    for named in ("D-64", "D-124", "D-188", "D-62", "D-197", "D-192", "D-193", "D-213", "D-214"):
        assert re.search(rf"Rewords [^.]*\b{named}\b", entry), named
    assert "docs/specs/166-v2-core.md" in entry


def counted(text: str, word: str) -> bool:
    """Whether text states a count of lines for word (`Moved: 1,397`, `825 deleted`)"""
    number = r"(?:about )?\**\d[\d,]*\**"
    return bool(re.search(rf"\b{word}:? {number}|{number} {word}\b", text, re.IGNORECASE))


def test_s166_34_each_build_pull_request_states_its_lines_deleted_added_moved_and_new() -> None:
    """S-166-34: the "Lines (S-166-34)" part of each merged build pull request's body, captured
    from GitHub when the last build verified the spec, states the lines it deleted and added,
    moved and new"""
    captured = json.loads(BUILD_LINES.read_text(encoding="utf-8"))
    assert set(captured) == {str(number) for number in BUILDS.values()}
    for number, text in captured.items():
        for word in ("deleted", "added", "moved", "new"):
            assert counted(text, word), (number, word)
    assert not counted("Moved lines: several", "moved") and counted("- Moved: 0. Nothing", "moved")
