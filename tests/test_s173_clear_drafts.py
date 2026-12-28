"""S-005-22: `host.gate_checkout.clear_drafts` empties the checkout's `tmp/` before a headless launch, and deletes
nothing outside it. When the tick calls it is `tests/test_s173_tick_launching.py`'s"""

from pathlib import Path

import pytest

from shipmill.domain.errors import ShipmillError
from shipmill.host.gate_checkout import clear_drafts


def test_s005_22_drafts_go_and_a_sessions_worktree_stays(tmp_path: Path) -> None:
    folder = tmp_path / "tmp"
    for name in ("sub/deeper", "wt", "clone/.git"):
        (folder / name).mkdir(parents=True)
    (folder / "comment.md").write_text("draft\n", encoding="utf-8")
    (folder / "sub" / "deeper" / "body.md").write_text("draft\n", encoding="utf-8")
    (folder / "wt" / ".git").write_text("gitdir: gone\n", encoding="utf-8")  # a worktree's .git is a file
    (folder / "wt" / "work.py").write_text("x = 1\n", encoding="utf-8")
    (tmp_path / "beside.md").write_text("keep\n", encoding="utf-8")
    clear_drafts(tmp_path)
    assert sorted(p.name for p in folder.iterdir()) == ["clone", "wt"]  # the prune's (D-127)
    assert (folder / "wt" / "work.py").read_text(encoding="utf-8") == "x = 1\n"
    assert (folder / "clone" / ".git").is_dir() and (tmp_path / "beside.md").is_file()


def test_s005_22_a_folder_whose_git_link_leads_nowhere_stays(tmp_path: Path) -> None:
    (tmp_path / "tmp" / "wt").mkdir(parents=True)
    (tmp_path / "tmp" / "wt" / ".git").symlink_to(tmp_path / "gone")
    clear_drafts(tmp_path)
    assert (tmp_path / "tmp" / "wt" / ".git").is_symlink()


def test_s005_22_a_symlink_in_tmp_goes_and_its_target_stays(tmp_path: Path) -> None:
    outside, folder = tmp_path / "outside", tmp_path / "tmp"
    (outside / "keep").mkdir(parents=True)
    (outside / "keep" / "file.md").write_text("keep\n", encoding="utf-8")
    (outside / "one.md").write_text("keep\n", encoding="utf-8")
    (folder / "sub").mkdir(parents=True)
    (folder / "to-folder").symlink_to(outside / "keep", target_is_directory=True)
    (folder / "to-file").symlink_to(outside / "one.md")
    (folder / "to-nothing").symlink_to(outside / "gone")
    (folder / "sub" / "deeper").symlink_to(outside, target_is_directory=True)
    clear_drafts(tmp_path)
    assert list(folder.iterdir()) == []
    assert (outside / "keep" / "file.md").read_text(encoding="utf-8") == "keep\n"
    assert (outside / "one.md").read_text(encoding="utf-8") == "keep\n"


def test_s005_22_a_symlinked_tmp_is_left_alone(tmp_path: Path) -> None:
    outside, root = tmp_path / "outside", tmp_path / "checkout"
    outside.mkdir()
    root.mkdir()
    (outside / "file.md").write_text("keep\n", encoding="utf-8")
    (root / "tmp").symlink_to(outside, target_is_directory=True)
    clear_drafts(root)
    assert (root / "tmp").is_symlink()
    assert (outside / "file.md").read_text(encoding="utf-8") == "keep\n"


def test_s005_22_a_checkout_without_tmp_gets_none(tmp_path: Path) -> None:
    clear_drafts(tmp_path)
    assert list(tmp_path.iterdir()) == []


def test_s005_22_an_entry_that_cant_go_is_refused_with_its_path_as_the_fix(tmp_path: Path) -> None:
    locked = tmp_path / "tmp" / "locked"
    locked.mkdir(parents=True)
    (locked / "draft.md").write_text("draft\n", encoding="utf-8")
    locked.chmod(0o500)  # its file can't be removed
    try:
        with pytest.raises(ShipmillError, match="can't be removed before a headless launch") as raised:
            clear_drafts(tmp_path)
    finally:
        locked.chmod(0o700)
    assert str(locked) in (raised.value.fix or "")
    assert (locked / "draft.md").is_file()
