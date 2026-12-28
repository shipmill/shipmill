"""Spec 176: what v2's removal deletes stays gone"""

from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LISTS = ("v2-cases", "test_v2_cases")
"""The old tests' case lists and the test that checked them"""


def test_s176_1_the_case_lists_are_gone_and_nothing_names_them() -> None:
    """S-176-1. A recording of GitHub's answers in `tests/fixtures/` keeps what an issue or a pull request said then"""
    assert not (ROOT / "docs" / "v2-cases").exists()
    assert not (ROOT / "tests" / "test_v2_cases.py").exists()
    # Not tests/fixtures: a recording of GitHub's answers keeps what an issue or a pull request said then
    read = [
        path
        for folder in ("src", "tests", "skills")
        for path in (ROOT / folder).rglob("*")
        if path.suffix in {".py", ".md", ".toml", ".json", ".sh"}
        and path != Path(__file__).resolve()
        and ROOT / "tests" / "fixtures" not in path.parents
    ]
    assert len(read) > 1000
    named = [str(p.relative_to(ROOT)) for p in read if any(n in p.read_text(encoding="utf-8") for n in LISTS)]
    assert named == []
