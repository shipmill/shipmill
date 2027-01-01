"""#3962: `script changelog-guard check` reports a test file a pull request adds or changes that names a
changelog fragment in the tree, since the stable release folds the fragments before its CI runs"""

from pathlib import Path

import pytest

from shipmill.domain.release.changelog_guard import is_test_file

from .test_changelog_guard import GOOD, add, git, guard, with_fragments

WHY = "the stable release folds the fragments into the changelog before its CI runs"


def write(root: Path, path: str, text: str) -> None:
    file = root / path
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(text)
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", f"Add {path}")


def test_a_test_naming_a_fragment_in_the_tree_is_reported(tmp_path: Path) -> None:
    root = with_fragments(tmp_path)
    add(root, "12-a-fix.md", GOOD)
    write(root, "tests/test_reads.py", 'TEXT = (ROOT / "changelog.d/12-a-fix.md").read_text()\n')
    done = guard(root, "check", "--base", "main")
    assert done.code == 1, done.out + done.err
    line = next(line for line in done.out.splitlines() if line.startswith("tests/test_reads.py:"))
    assert "changelog.d/12-a-fix.md" in line and WHY in line


def test_a_fragment_on_the_base_named_by_an_untracked_test_is_reported(tmp_path: Path) -> None:
    root = with_fragments(tmp_path)
    git(root, "switch", "-q", "main")
    add(root, "11-old.md", GOOD)
    git(root, "switch", "-q", "-c", "fix/13-later")
    (root / "src").mkdir()
    (root / "src" / "reader.test.ts").write_text('const text = read("./changelog.d/11-old.md")\n')
    done = guard(root, "check", "--base", "main")
    assert done.code == 1, done.out + done.err
    assert "src/reader.test.ts: names changelog.d/11-old.md" in done.out


@pytest.mark.parametrize(
    "text",
    [
        # the incident's form (cloudfall-dev/cloudfall#900): the path built from parts
        'TEXT = (ROOT / "changelog.d" / "12-a-fix.md").read_text(encoding="utf-8")\n',
        "TEXT = (ROOT / 'changelog.d' / '12-a-fix.md').read_text()\n",
        # a real fragment's name under a fixture's folder still names it: the check can't tell the roots apart
        'FRAGMENT = tmp_path / "changelog.d" / "12-a-fix.md"\n',
        'FOLDER = ROOT / "changelog.d"\nNAME = "12-a-fix.md"\nTEXT = (FOLDER / NAME).read_text()\n',
    ],
)
def test_a_test_building_a_fragments_path_from_parts_is_reported(tmp_path: Path, text: str) -> None:
    root = with_fragments(tmp_path)
    add(root, "12-a-fix.md", GOOD)
    write(root, "tests/test_reads.py", text)
    done = guard(root, "check", "--base", "main")
    assert done.code == 1, done.out + done.err
    assert f"tests/test_reads.py: names changelog.d/12-a-fix.md, a changelog fragment; {WHY}" in done.out


@pytest.mark.parametrize(
    "text",
    [
        'FRAGMENT = tmp_path / "changelog.d" / "77-a-fixture.md"\n',
        'FOLDER = tmp_path / "changelog.d"\n',
        'NAME = "12-a-fix.md"\n',
        'FRAGMENT = f"{tmp_path}/changelog.d/12-a-fix.md"\n',
        'FRAGMENT = "repo/changelog.d/12-a-fix.md"\n',
        'README = "changelog.d/README.md"\n',
        'MISSING = "changelog.d/99-not-there.md"\n',
        'LONGER = "changelog.d/12-a-fix.md.bak"\n',
    ],
)
def test_a_fixture_path_readme_or_missing_fragment_is_not_reported(tmp_path: Path, text: str) -> None:
    root = with_fragments(tmp_path)
    add(root, "12-a-fix.md", GOOD)
    write(root, "tests/test_reads.py", text)
    done = guard(root, "check", "--base", "main")
    assert done.code == 0, done.out + done.err


def test_a_file_that_is_no_test_or_that_the_pr_left_alone_is_not_reported(tmp_path: Path) -> None:
    root = with_fragments(tmp_path)
    git(root, "switch", "-q", "main")
    add(root, "11-old.md", GOOD)
    write(root, "tests/test_old.py", 'PATH = "changelog.d/11-old.md"\n')
    git(root, "switch", "-q", "-c", "fix/13-later")
    write(root, "docs/notes.md", "See changelog.d/11-old.md\n")
    done = guard(root, "check", "--base", "main")
    assert done.code == 0, done.out + done.err


def test_an_untracked_nested_repository_is_no_file_to_read(tmp_path: Path) -> None:
    # Review of #3970: git lists an untracked nested repository as `nested/`, a folder, not a file
    root = with_fragments(tmp_path)
    add(root, "12-a-fix.md", GOOD)
    git(root, "init", "-q", str(root / "nested"))
    (root / "nested" / "a.txt").write_text("x\n")
    done = guard(root, "check", "--base", "main")
    assert done.code == 0, done.out + done.err


@pytest.mark.parametrize(
    ("path", "test"),
    [
        ("tests/test_x.py", True),
        ("pkg/test_x.py", True),
        ("pkg/x_test.go", True),
        ("web/__tests__/x.js", True),
        ("web/x.spec.ts", True),
        ("web/x.test.tsx", True),
        ("spec/x_spec.rb", True),
        ("src/test/java/XTest.java", True),
        ("tests/fixtures/data.json", False),
        ("tests/conftest.py", False),
        ("src/shipmill/x.py", False),
        ("docs/specs/013-fragments.md", False),
        ("CHANGELOG.md", False),
        ("contest/x.py", False),
    ],
)
def test_what_counts_as_a_test_file(path: str, test: bool) -> None:
    assert is_test_file(path) is test
