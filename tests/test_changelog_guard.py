"""`script changelog-guard` (S-174-2), on real rebases in a scratch repo"""

import re
import subprocess
from pathlib import Path

import pytest

from shipmill.domain.errors import ShipmillError
from shipmill.domain.release.fragments import read
from shipmill.host.fragments import InCheckout
from shipmill.policy import Style

from .moved_commands import Ran, ran

TOP = "# Changelog\n\n## [Unreleased]\n\n"
OLD = "## [0.5.1] - 2026-10-01\n\n### Fixed\n\n- Z\n"
BEFORE = TOP + "### Fixed\n\n- A\n\n" + OLD
# The release moved Unreleased into 0.5.2
RELEASED = TOP + "## [0.5.2] - 2026-10-04\n\n### Fixed\n\n- A\n\n" + OLD
# The PR, cut before the release, adds a Fixed and an Added entry
PR = TOP + "### Added\n\n- C\n  more of C\n\n### Fixed\n\n- A\n- B\n\n" + OLD


def git(cwd: Path, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True).stdout


def guard(cwd: Path, *args: str) -> Ran:
    """The guard's command on cwd's CHANGELOG.md, or the file `union` names in cwd"""
    command, *rest = args
    words = [str(cwd / rest[0])] if command == "union" else [*rest, "--file", str(cwd / "CHANGELOG.md")]
    return ran("script", "changelog-guard", command, *words)


def scratch(tmp_path: Path, base: str) -> Path:
    root = tmp_path / "repo"
    root.mkdir()
    git(root, "init", "-q", "-b", "main")
    git(root, "config", "user.email", "t@example.com")
    git(root, "config", "user.name", "t")
    (root / "CHANGELOG.md").write_text(base)
    git(root, "add", "CHANGELOG.md")
    git(root, "commit", "-q", "-m", "base")
    return root


def commit(root: Path, text: str, message: str) -> None:
    (root / "CHANGELOG.md").write_text(text)
    git(root, "commit", "-q", "-am", message)


def released_with_pr(tmp_path: Path, pr: str) -> Path:
    """main released 0.5.2 after the PR branched; the PR is checked out, not yet rebased"""
    root = scratch(tmp_path, BEFORE)
    git(root, "switch", "-q", "-c", "pr")
    commit(root, pr, "pr")
    git(root, "switch", "-q", "main")
    commit(root, RELEASED, "release 0.5.2")
    git(root, "switch", "-q", "pr")
    return root


def rebase(root: Path) -> bool:
    """True when the rebase stopped on a conflict"""
    return subprocess.run(["git", "rebase", "main"], cwd=root, capture_output=True, check=False).returncode != 0


def section(text: str, heading: str) -> str:
    start = text.index(heading)
    end = text.find("\n## ", start + 1)
    return text[start : end + 1 if end != -1 else len(text)]


def test_union_keeps_a_blank_line_under_a_release_heading_and_move_fixes_the_rest(tmp_path: Path) -> None:
    root = released_with_pr(tmp_path, PR)
    assert rebase(root)  # the #21 shape: the release heading against the new Added block
    assert guard(root, "union", "CHANGELOG.md").code == 0
    text = (root / "CHANGELOG.md").read_text()
    assert "## [0.5.2] - 2026-10-04\n\n### Added\n" in text

    check = guard(root, "check", "--base", "main")
    assert check.code == 1
    assert "added outside Unreleased" in check.out

    move = guard(root, "move", "--base", "main")
    assert move.code == 0, move.err
    assert "Added (1), Fixed (1)" in move.out
    text = (root / "CHANGELOG.md").read_text()
    assert section(text, "## [Unreleased]") == (
        "## [Unreleased]\n\n### Added\n\n- C\n  more of C\n\n### Fixed\n\n- B\n\n"
    )
    assert section(text, "## [0.5.2]") == section(RELEASED, "## [0.5.2]")
    assert text[text.index("## [0.5.2]") :] == RELEASED[RELEASED.index("## [0.5.2]") :]
    assert guard(root, "check", "--base", "main").code == 0


def test_move_carries_entries_into_a_new_and_an_existing_heading_in_order(tmp_path: Path) -> None:
    # Unreleased already has Fixed and Security; the release section gets an Added entry
    # under a new heading and a Fixed one under its own heading, with no conflict
    base = TOP + "### Fixed\n\n- E\n\n### Security\n\n- S\n\n## [0.5.2] - 2026-10-04\n\n### Fixed\n\n- A\n\n" + OLD
    root = scratch(tmp_path, base)
    misplaced = base.replace("### Fixed\n\n- A\n", "### Added\n\n- C\n\n### Fixed\n\n- A\n- B\n  of B\n")
    (root / "CHANGELOG.md").write_text(misplaced)

    assert guard(root, "move", "--base", "HEAD").code == 0
    text = (root / "CHANGELOG.md").read_text()
    assert section(text, "## [Unreleased]") == (
        "## [Unreleased]\n\n### Added\n\n- C\n\n### Fixed\n\n- E\n- B\n  of B\n\n### Security\n\n- S\n\n"
    )
    assert text == base.replace("## [Unreleased]\n\n", "## [Unreleased]\n\n### Added\n\n- C\n\n", 1).replace(
        "- E\n", "- E\n- B\n  of B\n", 1
    )
    assert guard(root, "check", "--base", "HEAD").code == 0


def test_move_puts_an_unknown_heading_after_the_known_ones(tmp_path: Path) -> None:
    base = TOP + "## [0.5.2] - 2026-10-04\n\n### Fixed\n\n- A\n\n" + OLD
    root = scratch(tmp_path, base)
    (root / "CHANGELOG.md").write_text(base.replace("### Fixed\n\n- A\n", "### Docs\n\n- D\n\n### Fixed\n\n- A\n- B\n"))

    assert guard(root, "move", "--base", "HEAD").code == 0
    text = (root / "CHANGELOG.md").read_text()
    assert section(text, "## [Unreleased]") == "## [Unreleased]\n\n### Fixed\n\n- B\n\n### Docs\n\n- D\n\n"
    assert guard(root, "check", "--base", "HEAD").code == 0


def test_move_without_headings_keeps_moving_one_block(tmp_path: Path) -> None:
    base = "# Changelog\n\n## [Unreleased]\n\n## [1.0.0] - 2026-10-01\n\n- A\n"
    root = scratch(tmp_path, base)
    (root / "CHANGELOG.md").write_text(base + "- B\n- C\n")

    move = guard(root, "move", "--base", "HEAD")
    assert move.code == 0
    assert move.out == "moved 2 line(s) under Unreleased\n"
    assert (root / "CHANGELOG.md").read_text() == (
        "# Changelog\n\n## [Unreleased]\n\n- B\n- C\n\n## [1.0.0] - 2026-10-01\n\n- A\n"
    )
    assert guard(root, "check", "--base", "HEAD").code == 0


def test_move_refuses_a_line_that_continues_a_released_entry(tmp_path: Path) -> None:
    base = TOP + "## [0.5.2] - 2026-10-04\n\n### Fixed\n\n- A\n\n" + OLD
    root = scratch(tmp_path, base)
    (root / "CHANGELOG.md").write_text(base.replace("- A\n", "- A\n  now longer\n", 1))

    move = guard(root, "move", "--base", "HEAD")
    assert move.code == 2
    assert "not whole entries" in move.err


def test_move_refuses_when_a_released_line_was_removed(tmp_path: Path) -> None:
    # With no newline at the end of the base, git reports its last released entry as removed and
    # re-added; moving the "added" copy would take that released entry out of its section
    base = TOP + "## [0.5.2] - 2026-10-04\n\n### Fixed\n\n- A"
    root = scratch(tmp_path, base)
    edited = base + "\n- B\n"
    (root / "CHANGELOG.md").write_text(edited)

    move = guard(root, "move", "--base", "HEAD")
    assert move.code == 2
    assert "removed from a released section" in move.err
    assert (root / "CHANGELOG.md").read_text() == edited


def test_check_fails_on_a_headless_bullet_under_unreleased(tmp_path: Path) -> None:
    base = TOP + "## [0.5.2] - 2026-10-04\n\n### Fixed\n\n- A\n"
    root = scratch(tmp_path, base)
    (root / "CHANGELOG.md").write_text(base.replace(TOP, TOP + "- B\n\n"))

    check = guard(root, "check", "--base", "HEAD")
    assert check.code == 1
    assert "bullet with no ### heading under Unreleased, line 5: - B" in check.out


def test_check_fails_on_a_duplicate_heading_under_unreleased(tmp_path: Path) -> None:
    base = TOP + "### Added\n\n- A\n\n## [0.5.2] - 2026-10-04\n\n### Fixed\n\n- Z\n"
    root = scratch(tmp_path, base)
    (root / "CHANGELOG.md").write_text(base.replace("- A\n", "- A\n\n### Added\n\n- B\n"))

    check = guard(root, "check", "--base", "HEAD")
    assert check.code == 1
    assert "duplicate heading under Unreleased, line 9: ### Added (first at line 5)" in check.out


def test_check_without_any_headings_accepts_bullets(tmp_path: Path) -> None:
    base = "# Changelog\n\n## [Unreleased]\n\n## [1.0.0] - 2026-10-01\n\n- A\n"
    root = scratch(tmp_path, base)
    (root / "CHANGELOG.md").write_text(base.replace("## [Unreleased]\n\n", "## [Unreleased]\n\n- B\n\n"))

    assert guard(root, "check", "--base", "HEAD").code == 0


def test_union_of_plain_bullets_adds_no_blank_line(tmp_path: Path) -> None:
    path = tmp_path / "CHANGELOG.md"
    path.write_text("### Fixed\n\n<<<<<<< ours\n- A\n=======\n- B\n>>>>>>> theirs\n")

    assert guard(tmp_path, "union", "CHANGELOG.md").code == 0
    assert path.read_text() == "### Fixed\n\n- A\n- B\n"


REL = "## [0.5.2] - 2026-10-04\n\n"
# The PR, cut before 0.5.2, adds an Added heading and entry above Unreleased's Fixed
SYNC_BEFORE = TOP + "### Fixed\n\n- A\n\n" + OLD
SYNC_PR = TOP + "### Added\n\n- C\n\n### Fixed\n\n- A\n\n" + OLD


def synced_with_pr(tmp_path: Path, *mains: str) -> Path:
    """main moved through `mains` after the PR branched; the PR is checked out, not yet rebased"""
    root = scratch(tmp_path, SYNC_BEFORE)
    git(root, "switch", "-q", "-c", "pr")
    commit(root, SYNC_PR, "pr")
    git(root, "switch", "-q", "main")
    for n, text in enumerate(mains):
        commit(root, text, f"main {n}")
    git(root, "switch", "-q", "pr")
    return root


def released_tail(text: str) -> str:
    return text[text.index("## [0.5.2]") :]


def test_move_puts_a_bullet_whose_heading_union_absorbed_under_that_heading(tmp_path: Path) -> None:
    # The #82 shape: 0.5.2 synced into main, then an Added entry landed in Unreleased. Git moves
    # the shared "### Added" line out of the conflict block, so after union the PR's entry sits
    # right under the release heading, with no heading of its own
    released = TOP + REL + "### Fixed\n\n- A\n\n" + OLD
    main = TOP + "### Added\n\n- X\n\n" + REL + "### Fixed\n\n- A\n\n" + OLD
    root = synced_with_pr(tmp_path, released, main)
    assert rebase(root)
    assert guard(root, "union", "CHANGELOG.md").code == 0
    assert "## [0.5.2] - 2026-10-04\n\n- C\n\n### Fixed\n" in (root / "CHANGELOG.md").read_text()

    move = guard(root, "move", "--base", "main")
    assert move.code == 0, move.err
    assert "Added (1)" in move.out
    text = (root / "CHANGELOG.md").read_text()
    assert section(text, "## [Unreleased]") == "## [Unreleased]\n\n### Added\n\n- X\n- C\n\n"
    assert released_tail(text) == released_tail(main)
    assert guard(root, "check", "--base", "main").code == 0


def test_move_after_a_release_sync_creates_the_heading_in_an_empty_unreleased(tmp_path: Path) -> None:
    # Unreleased is empty after the sync and the release has Added and Fixed: the entry
    # goes under a new Added heading in Unreleased
    main = TOP + "### Added\n\n- W\n\n### Fixed\n\n- A\n\n" + OLD
    released = TOP + REL + "### Added\n\n- W\n\n### Fixed\n\n- A\n\n" + OLD
    root = synced_with_pr(tmp_path, main, released)
    assert rebase(root)
    assert guard(root, "union", "CHANGELOG.md").code == 0

    move = guard(root, "move", "--base", "main")
    assert move.code == 0, move.err
    text = (root / "CHANGELOG.md").read_text()
    assert section(text, "## [Unreleased]") == "## [Unreleased]\n\n### Added\n\n- C\n\n"
    assert released_tail(text) == released_tail(released)
    assert guard(root, "check", "--base", "main").code == 0


def test_move_creates_an_absorbed_heading_missing_from_unreleased_in_order(tmp_path: Path) -> None:
    # The absorbed shape one release down: the entry sits right under 0.5.1, and the nearest
    # heading above it is 0.5.2's Added, which Unreleased does not have yet
    base = TOP + "### Fixed\n\n- E\n\n" + REL + "### Added\n\n- W\n\n" + OLD
    root = scratch(tmp_path, base)
    (root / "CHANGELOG.md").write_text(base.replace(OLD, OLD.replace("01\n\n", "01\n\n- C\n\n", 1)))

    move = guard(root, "move", "--base", "HEAD")
    assert move.code == 0, move.err
    assert (root / "CHANGELOG.md").read_text() == base.replace(TOP, TOP + "### Added\n\n- C\n\n", 1)
    assert guard(root, "check", "--base", "HEAD").code == 0


def test_move_refuses_an_entry_with_no_heading_anywhere_above(tmp_path: Path) -> None:
    base = TOP + REL + "### Fixed\n\n- A\n\n" + OLD
    root = scratch(tmp_path, base)
    misplaced = base.replace(REL, REL + "- C\n\n", 1)
    (root / "CHANGELOG.md").write_text(misplaced)

    move = guard(root, "move", "--base", "HEAD")
    assert move.code == 2
    assert "no ### heading above them" in move.err
    assert (root / "CHANGELOG.md").read_text() == misplaced


# Changelog fragments (spec 013): with [changelog] fragments set, a PR's entry goes in a new
# fragment, so check fails a line added under Unreleased and a fragment that fails to read

FOLDER = "changelog.d"
FRAGMENTS_README = "# Changelog fragments\n\nOne file per pull request.\n"
CONFIG = """\
name = "demo"
mode = "off"

[changelog]
style = "keep-a-changelog"  # as the CHANGELOG
fragments = 'changelog.d'

[bump]
from = "headings"
minor = ["Added", "Changed"]
"""
GOOD = "### Added\n\n- Feature (#12)\n  more of it\n\n### Fixed\n\n- A fix (#12)\n"
# the fragments shipmill's reader refuses (tests/test_fragments.py, S-013-3), with its words
BAD = [
    ("1-empty.md", "\n\n", "changelog.d/1-empty.md: an empty fragment"),
    ("2-prose.md", "### Added\n\n- Feature A (#2)\n\nSome prose\n", "changelog.d/2-prose.md:5: text outside"),
    ("3-bare.md", "- Feature A (#3)\n", "changelog.d/3-bare.md:1: an entry has no '### ' category heading"),
    ("4-version.md", "## [Unreleased]\n\n### Added\n\n- A (#4)\n", "changelog.d/4-version.md:1: a '## ' heading"),
    ("sub/5-nested.md", "### Added\n\n- A (#5)\n", "changelog.d/sub/5-nested.md: a fragment sits right in"),
    ("6-text.txt", "### Added\n\n- A (#6)\n", "changelog.d/6-text.txt: not a fragment"),
    ("7-heading-only.md", "### Added\n", "changelog.d/7-heading-only.md: the fragment holds no entry"),
    ("8-indented.md", "### Added\n\n  stray\n", "changelog.d/8-indented.md:3: text outside a '- ' entry"),
]


def with_fragments(tmp_path: Path, config: str = CONFIG) -> Path:
    """A repo whose config sets [changelog] fragments, on a PR branch named after its issue"""
    root = scratch(tmp_path, BEFORE)
    (root / ".github").mkdir()
    (root / ".github" / "shipmill.toml").write_text(config)
    (root / FOLDER).mkdir()
    (root / FOLDER / "README.md").write_text(FRAGMENTS_README)
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", "Use changelog fragments")
    git(root, "switch", "-q", "-c", "fix/12-a-fix")
    return root


def add(root: Path, name: str, text: str) -> None:
    path = root / FOLDER / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", f"Add {name}")


def test_s013_14_a_line_added_under_unreleased_fails_naming_the_fragment(tmp_path: Path) -> None:
    root = with_fragments(tmp_path)
    commit(root, BEFORE.replace("- A\n", "- A\n- B (#12)\n"), "entry under Unreleased")
    done = guard(root, "check", "--base", "main")
    assert done.code == 1, done.out + done.err
    assert "added under Unreleased, line 8: - B (#12)" in done.out
    assert "move the entry into a new fragment, changelog.d/12-a-fix.md," in done.out


def test_s013_14_rewording_an_unreleased_entry_in_place_fails(tmp_path: Path) -> None:
    # #304: an edit is a removed line plus an added one, and the added one fails
    root = with_fragments(tmp_path)
    commit(root, BEFORE.replace("- A\n", "- A, reworded\n"), "reword an Unreleased entry")
    done = guard(root, "check", "--base", "main")
    assert done.code == 1, done.out + done.err
    assert "added under Unreleased, line 7: - A, reworded" in done.out


def test_s013_14_moving_an_unreleased_entry_into_a_fragment_passes(tmp_path: Path) -> None:
    # #304: the skills tell a reviewer to fix stale Unreleased wording this way
    root = with_fragments(tmp_path)
    commit(root, BEFORE.replace("### Fixed\n\n- A\n\n", ""), "move A out of Unreleased")
    add(root, "12-a-fix.md", "### Fixed\n\n- A, reworded\n")
    done = guard(root, "check", "--base", "main")
    assert done.code == 0, done.out + done.err
    assert "ok: no entry added under Unreleased; 1 fragment(s) added or changed in changelog.d" in done.out


def test_s013_14_a_well_formed_fragment_passes(tmp_path: Path) -> None:
    root = with_fragments(tmp_path)
    add(root, "12-a-fix.md", GOOD)
    (root / FOLDER / "13-untracked.md").write_text("### Fixed\n\n- Another (#13)\n")
    done = guard(root, "check", "--base", "main")
    assert done.code == 0, done.out + done.err
    assert "2 fragment(s) added or changed in changelog.d, each reads" in done.out


@pytest.mark.parametrize(("name", "text", "error"), BAD)
def test_s013_14_a_fragment_that_fails_to_read_fails_as_shipmill_reads_it(
    tmp_path: Path, name: str, text: str, error: str
) -> None:
    root = with_fragments(tmp_path)
    add(root, name, text)
    done = guard(root, "check", "--base", "main")
    assert done.code == 1, done.out + done.err
    assert error in done.out
    # shipmill's reader refuses the same file in the same words
    with pytest.raises(ShipmillError, match=f"^{re.escape(error)}"):
        read(InCheckout(root), FOLDER, Style.KEEP_A_CHANGELOG)


def test_s013_14_dash_style_fragments_read_as_shipmill_reads_them(tmp_path: Path) -> None:
    root = with_fragments(tmp_path, CONFIG.replace('"keep-a-changelog"', '"dash"'))
    add(root, "12-good.md", "### A titled entry (#12)\n\nIts body.\n")
    assert guard(root, "check", "--base", "main").code == 0
    add(root, "13-bad.md", "Prose first\n\n### A titled entry (#13)\n")
    done = guard(root, "check", "--base", "main")
    error = "changelog.d/13-bad.md:1: text outside a '### ' entry: 'Prose first'"
    assert done.code == 1 and error in done.out
    with pytest.raises(ShipmillError, match=f"^{re.escape(error)}"):
        read(InCheckout(root), FOLDER, Style.DASH)


def test_s013_14_without_fragments_a_line_under_unreleased_still_passes(tmp_path: Path) -> None:
    root = with_fragments(tmp_path, CONFIG.replace("fragments = 'changelog.d'\n", ""))
    commit(root, BEFORE.replace("- A\n", "- A\n- B (#12)\n"), "entry under Unreleased")
    (root / FOLDER / "1-empty.md").write_text("\n")  # not read: the config sets no fragments
    done = guard(root, "check", "--base", "main")
    assert done.code == 0, done.out + done.err
    assert done.out.startswith("ok: 1 added line(s), all under Unreleased")


def test_s013_14_a_missing_folder_or_a_bad_setting_is_bad_input(tmp_path: Path) -> None:
    root = with_fragments(tmp_path)
    git(root, "rm", "-q", "-r", FOLDER)
    done = guard(root, "check", "--base", "main")
    assert done.code == 2 and "[changelog] fragments names changelog.d, which is not a folder" in done.err
    (root / ".github" / "shipmill.toml").write_text(CONFIG.replace("'changelog.d'", "'../out'"))
    done = guard(root, "check", "--base", "main")
    assert done.code == 2 and "fragments is a folder relative to the repo root" in done.err


def test_s013_15_two_branches_that_each_add_a_fragment_merge_with_no_conflict(tmp_path: Path) -> None:
    root = with_fragments(tmp_path)
    git(root, "switch", "-q", "-c", "a", "main")
    add(root, "20-one.md", "### Added\n\n- One (#20)\n")
    git(root, "switch", "-q", "-c", "b", "main")
    add(root, "21-two.md", "### Added\n\n- Two (#21)\n")
    git(root, "merge", "-q", "--no-edit", "a")  # b takes a
    git(root, "switch", "-q", "a")
    git(root, "merge", "-q", "--no-edit", "b")  # and a takes b back
    assert sorted(p.name for p in (root / FOLDER).iterdir()) == ["20-one.md", "21-two.md", "README.md"]
    # the same two entries written under Unreleased conflict: what fragments avoid
    git(root, "switch", "-q", "-c", "c", "main")
    commit(root, BEFORE.replace("- A\n", "- A\n- One (#20)\n"), "one")
    git(root, "switch", "-q", "-c", "d", "main")
    commit(root, BEFORE.replace("- A\n", "- A\n- Two (#21)\n"), "two")
    merged = subprocess.run(["git", "merge", "--no-edit", "c"], cwd=root, capture_output=True, text=True, check=False)
    assert merged.returncode != 0 and "CONFLICT" in merged.stdout


# D-78: an entry marked Breaking must sit under a heading [bump] major lists (#971)
MAJOR_CONFIG = CONFIG.replace(
    '[bump]\nfrom = "headings"\nminor = ["Added", "Changed"]\n',
    '[bump]\nfrom = "headings"\nmajor = [\n    "Breaking",  # a contract change\n]\nminor = ["Added", "Changed"]\n'
    "patch = ['Fixed']\n",
)
MAJOR_LIST = 'major = [\n    "Breaking",  # a contract change\n]\n'
MOVE_IT = "a Breaking entry under ### Changed; [bump] major lists ### Breaking: move it under ### Breaking"


@pytest.mark.parametrize("marker", ["**Breaking:**", "**Breaking**", "**Breaking**:", "Breaking:", "BREAKING:"])
def test_s013_14_d78_a_breaking_entry_under_a_minor_heading_fails_naming_the_major_one(
    tmp_path: Path, marker: str
) -> None:
    root = with_fragments(tmp_path, MAJOR_CONFIG)
    add(root, "12-a-fix.md", f"### Fixed\n\n- A fix (#12)\n\n### Changed\n\n- {marker} drop the old flag (#12)\n")
    done = guard(root, "check", "--base", "main")
    assert done.code == 1, done.out + done.err
    assert f"changelog.d/12-a-fix.md:7: {MOVE_IT}" in done.out


def test_d78_a_breaking_entry_under_the_major_heading_passes(tmp_path: Path) -> None:
    root = with_fragments(tmp_path, MAJOR_CONFIG)
    add(root, "12-a-fix.md", "### Breaking\n\n- **Breaking:** drop the old flag (#12)\n")
    done = guard(root, "check", "--base", "main")
    assert done.code == 0, done.out + done.err


@pytest.mark.parametrize(
    "config",
    [
        CONFIG,  # [bump] with no major
        MAJOR_CONFIG.replace(MAJOR_LIST, ""),
        MAJOR_CONFIG.replace(MAJOR_LIST, "major = []\n"),
        MAJOR_CONFIG.replace('"keep-a-changelog"', '"dash"').replace("fragments = 'changelog.d'\n", ""),
        MAJOR_CONFIG.split("[bump]")[0],  # no [bump]
    ],
)
def test_d78_without_a_major_list_a_breaking_entry_is_left_as_it_is(tmp_path: Path, config: str) -> None:
    root = with_fragments(tmp_path, config)
    if "fragments" in config:
        add(root, "12-a-fix.md", "### Changed\n\n- **Breaking:** drop the old flag (#12)\n")
    else:
        commit(root, BEFORE.replace("- A\n", "- A\n\n### Changed\n\n- Breaking: drop the old flag (#12)\n"), "entry")
    done = guard(root, "check", "--base", "main")
    assert done.code == 0, done.out + done.err


def test_d78_the_marker_counts_only_at_the_start_of_the_entry(tmp_path: Path) -> None:
    root = with_fragments(tmp_path, MAJOR_CONFIG)
    text = "### Changed\n\n- Drop the old flag; **Breaking:** for scripts (#12)\n  Breaking: in the body too\n"
    add(root, "12-a-fix.md", text)
    done = guard(root, "check", "--base", "main")
    assert done.code == 0, done.out + done.err


def test_d78_a_breaking_entry_under_unreleased_in_a_hand_written_changelog_fails(tmp_path: Path) -> None:
    root = with_fragments(tmp_path, MAJOR_CONFIG.replace("fragments = 'changelog.d'\n", ""))
    entry = "- **Breaking** drop the old flag (#12)\n"
    commit(root, BEFORE.replace("- A\n", f"- A\n\n### Changed\n\n{entry}"), "entry under Unreleased")
    done = guard(root, "check", "--base", "main")
    assert done.code == 1, done.out + done.err
    assert f"CHANGELOG.md:11: {MOVE_IT}" in done.out
    commit(root, BEFORE.replace("- A\n", f"- A\n\n### Breaking\n\n{entry}"), "under its major heading")
    done = guard(root, "check", "--base", "main")
    assert done.code == 0, done.out + done.err
