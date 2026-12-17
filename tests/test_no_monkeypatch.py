"""D-208: a test never patches a dependency; it passes the dependency in. Ruff's TID251 bans the
patching names however they are imported (pyproject.toml); this check also catches the fixture
by its name, typed or not, and a getfixturevalue of it, which no import names. A hand-written
replacement (an attribute assigned, os.environ edited) is review's to catch, as D-208 says"""

import re
from pathlib import Path

TESTS = Path(__file__).resolve().parent
# each banned word spelled apart, so this file names none of them whole
WORDS = ("monkey" + "patch", "Monkey" + "Patch", "mock" + r"\.patch")
BANNED = re.compile("|".join(WORDS))


def offending(text: str) -> list[int]:
    """The 1-based numbers of text's lines that name a banned word"""
    return [n for n, line in enumerate(text.splitlines(), start=1) if BANNED.search(line)]


def test_d208_the_check_finds_each_form() -> None:
    fixture = "monkey" + "patch"
    sample = "\n".join(
        [
            "import pytest",
            f"def test_a({fixture}):",
            f"    {fixture}.setenv('A', '1')",
            f"def test_b({fixture}: pytest.{'Monkey' + 'Patch'}) -> None: ...",
            f"def test_c(request):  request.getfixturevalue('{fixture}')",
            "from unittest import mock",
            f"with {'mock' + '.patch'}('os.sep'): ...",
            "def test_d(tmp_path): ...",
        ]
    )
    assert offending(sample) == [2, 3, 4, 5, 7]


def test_d208_no_test_names_a_banned_word() -> None:
    found = {
        path.relative_to(TESTS).as_posix(): lines
        for path in sorted(TESTS.rglob("*.py"))
        if (lines := offending(path.read_text(encoding="utf-8")))
    }
    assert found == {}, "D-208: pass the dependency in rather than patch it"
