"""#3088: an approval stays valid while the spec reads the same at both heads and main landed part
of the answered change"""

from pathlib import Path

from tests.test_specs import ROOT, SPEC_PATH, commit, git, repo, same, spec

BEFORE = spec("001", behaviour="Adds `src/tool/run.py`.")
ANSWERED = spec("001", behaviour="Adds `src/tool/run.py`.\n\nAdds `--dry-run`.\n\nAdds `--quiet`.")
PART = spec("001", behaviour="Adds `src/tool/run.py`.\n\nAdds `--dry-run`.")


def answered_on_main(tmp_path: Path) -> tuple[Path, str]:
    """main holds the spec as BEFORE; a spec branch changes it to ANSWERED: the answered head"""
    root = repo(tmp_path / "repo")
    (root / "docs" / "specs" / "TEMPLATE.md").write_text((ROOT / "docs" / "specs" / "TEMPLATE.md").read_text())
    git(root, "init", "-q", "-b", "main")
    commit(root, {SPEC_PATH: BEFORE})
    git(root, "switch", "-q", "-c", "spec")
    return root, commit(root, {SPEC_PATH: ANSWERED})


def rebuilt_on_main(root: Path, main_text: str) -> None:
    """main takes main_text from another pull request, and the spec branch is rebuilt on it with
    the answered text"""
    git(root, "switch", "-q", "main")
    commit(root, {SPEC_PATH: main_text})
    git(root, "switch", "-q", "-c", "rebuilt")
    commit(root, {SPEC_PATH: ANSWERED})


def test_3088_the_same_text_after_main_landed_part_of_the_change_lands_on_the_answer(tmp_path: Path) -> None:
    root, answered = answered_on_main(tmp_path)
    rebuilt_on_main(root, PART)
    out = same(root, answered)
    assert (out.returncode, out.stderr) == (0, "")
    assert "main landed the rest" in out.stdout


def test_3088_the_same_text_dropping_a_line_main_added_asks_again(tmp_path: Path) -> None:
    root, answered = answered_on_main(tmp_path)
    rebuilt_on_main(root, PART.replace("Adds `--dry-run`.", "Adds `--dry-run`.\n\nAdds `--json`."))
    out = same(root, answered)
    assert out.returncode == 1
    assert "Adds `--json`." in out.stdout


def test_3088_a_changed_text_after_main_landed_part_still_asks(tmp_path: Path) -> None:
    root, answered = answered_on_main(tmp_path)
    rebuilt_on_main(root, PART)
    commit(root, {SPEC_PATH: ANSWERED.replace("Adds `--quiet`.", "Adds `--silent`.")})
    assert same(root, answered).returncode == 1


def test_3088_a_head_undoing_a_line_main_moved_asks_again(tmp_path: Path) -> None:
    # the answered change adds `- Undo` to Behaviour; main moves it there from Out of scope, so the
    # head rebuilt on main with the answered text adds it back under Out of scope: no part of it
    base = spec("001", behaviour="Adds `src/tool/run.py`.").replace("- Undo\n", "- Undo\n- Redo\n")
    answered_text = base.replace("Adds `src/tool/run.py`.", "Adds `src/tool/run.py`.\n\n- Undo")
    moved = answered_text.replace("- Undo\n- Redo\n", "- Redo\n")
    root = repo(tmp_path / "repo")
    (root / "docs" / "specs" / "TEMPLATE.md").write_text((ROOT / "docs" / "specs" / "TEMPLATE.md").read_text())
    git(root, "init", "-q", "-b", "main")
    commit(root, {SPEC_PATH: base})
    git(root, "switch", "-q", "-c", "spec")
    answered = commit(root, {SPEC_PATH: answered_text})
    git(root, "switch", "-q", "main")
    commit(root, {SPEC_PATH: moved})
    git(root, "switch", "-q", "-c", "rebuilt")
    commit(root, {SPEC_PATH: answered_text})
    out = same(root, answered)
    assert out.returncode == 1
    assert "## Out of scope" in out.stdout
