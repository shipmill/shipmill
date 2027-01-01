"""D-251 (#3790): the tracked changes an ended session left in the gate's own linked worktree are saved and
the files restored, so they don't stop every tick after it"""

import datetime as dt
import json
import shutil
from collections.abc import Collection
from pathlib import Path
from typing import Any

import pytest

from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.checkout import Detached
from shipmill.host.gate_checkout import GitCheckout
from shipmill.host.git import Git
from shipmill.ops.checkout import refresh
from shipmill.ops.host_checks import gate_check
from shipmill.store.gate_job import with_tick
from tests.test_s169_status import Reads, checkout, shipmill
from tests.test_s169_status import host as status_host
from tests.test_status_picture import GATE, PASSED, VERSION_ROW

NOW = dt.datetime(2026, 10, 4, 12, 0, tzinfo=dt.UTC)
SPEC = "docs/specs/004 post-deploy-check.md"  # a space: paths are read with -z
FILES = {
    SPEC: b"approved\n",
    "gone.txt": b"gone\n",
    "both.txt": b"one\n",
    "blob.bin": b"\x00\xff\x01",
    "run.sh": b"#!\n",
}


def git_at(root: Path) -> Git:
    return Git(root, "t", "t@t")


@pytest.fixture
def gate(tmp_path: Path) -> Git:
    """The gate's linked worktree, detached at origin/main, whose main working tree is `main`"""
    origin, main = tmp_path / "origin.git", tmp_path / "main"
    main.mkdir()
    git = git_at(main)
    git.run("init", "-q", "-b", "main")
    for name, content in FILES.items():
        (main / name).parent.mkdir(parents=True, exist_ok=True)
        (main / name).write_bytes(content)
    git.run("add", "-A")
    git.run("commit", "-q", "-m", "one")
    git.run("clone", "-q", "--bare", str(main), str(origin))
    git.run("remote", "add", "origin", str(origin))
    git.run("fetch", "-q", "origin")
    git.run("worktree", "add", "-q", "--detach", str(tmp_path / "gate"), "origin/main")
    return git_at(tmp_path / "gate")


def tick(git: Git, said: list[str], live: Collection[str] = ()) -> Detached | None:
    return refresh(GitCheckout(git), lambda: NOW, said.append, detach=True, live=lambda: live)


def private(git: Git) -> Path:
    return Path(git.run("rev-parse", "--absolute-git-dir").strip()) / "shipmill-displaced"


def folder(git: Git) -> Path:
    return private(git) / "20261004T120000Z-edits"


def kept_as_it_was(git: Git, said: list[str], why: str, live: Collection[str] = ()) -> None:
    """The tick stops as before D-251, says why, and leaves the change, the index and no copy"""
    before = git.run("status", "--porcelain")
    with pytest.raises(ShipmillError, match="the gate needs a clean checkout"):
        tick(git, said, live)
    assert len(said) == 1 and why in said[0]
    assert git.run("status", "--porcelain") == before
    assert not list(private(git).glob("*"))


def test_3790_an_amended_spec_is_saved_and_the_tick_goes_on(gate: Git) -> None:
    (gate.root / SPEC).write_bytes(b"amended\n")
    (gate.root / "new.md").write_bytes(b"untracked\n")
    said: list[str] = []
    assert tick(gate, said) is None
    named = f'"{SPEC}"'  # as git status quotes a name with a space
    assert said == [f"shipmill: saved the tracked changes left in the gate's checkout ({named}) to {folder(gate)}"]
    assert (folder(gate) / "files" / SPEC).read_bytes() == b"amended\n"
    assert (gate.root / SPEC).read_bytes() == FILES[SPEC]
    assert gate.run("status", "--porcelain") == "?? new.md\n"
    assert tick(gate, said) is None and len(said) == 1  # clean now: nothing more to save


def test_3790_the_patches_give_back_staged_deleted_binary_and_mode_changes(gate: Git) -> None:
    """What the files alone don't hold: the index where it differs, a deletion, a mode"""
    root = gate.root
    (root / "both.txt").write_bytes(b"staged\n")
    (root / "added.txt").write_bytes(b"added\n")
    gate.run("add", "both.txt", "added.txt")
    staged = gate.run("write-tree").strip()
    (root / "both.txt").write_bytes(b"and changed again\n")
    (root / "blob.bin").write_bytes(b"\xff\xfe\x00")
    (root / "gone.txt").unlink()
    (root / "run.sh").chmod(0o755)
    (root / "link").symlink_to("nowhere")
    gate.run("add", "link")
    linked = gate.run("write-tree").strip()
    tick(gate, [])
    assert gate.run("status", "--porcelain") == ""
    assert not (root / "added.txt").exists()
    assert (folder(gate) / "files" / "link").readlink() == Path("nowhere")
    gate.run("apply", "--index", str(folder(gate) / "changes.patch"))
    assert (root / "both.txt").read_bytes() == b"and changed again\n"
    assert (root / "blob.bin").read_bytes() == b"\xff\xfe\x00"
    assert not (root / "gone.txt").exists()
    assert (root / "run.sh").stat().st_mode & 0o100
    gate.run("reset", "-q", "--hard")
    gate.run("apply", "--index", str(folder(gate) / "staged.patch"))
    assert gate.run("write-tree").strip() == linked != staged


def test_3790_a_file_untracked_in_the_index_alone_is_saved_before_it_is_overwritten(gate: Git) -> None:
    gate.run("rm", "-q", "--cached", "both.txt")
    (gate.root / "both.txt").write_bytes(b"mine\n")
    tick(gate, [])
    assert (folder(gate) / "files" / "both.txt").read_bytes() == b"mine\n"
    assert (gate.root / "both.txt").read_bytes() == FILES["both.txt"]


def test_3790_a_checkout_left_on_a_spec_branch_is_detached_and_keeps_its_commits(gate: Git) -> None:
    gate.run("switch", "-q", "-c", "spec/004-v2")
    gate.run("commit", "-q", "--allow-empty", "-m", "wip")
    wip = gate.sha()
    (gate.root / SPEC).write_bytes(b"amended\n")
    gate.run("add", SPEC)
    assert tick(gate, []) == Detached(gate.root, "spec/004-v2")
    assert (folder(gate) / "files" / SPEC).read_bytes() == b"amended\n"
    assert gate.sha("spec/004-v2") == wip
    assert gate.sha() == gate.sha("refs/remotes/origin/main")


def test_3790_a_live_sessions_change_is_never_taken(gate: Git) -> None:
    (gate.root / SPEC).write_bytes(b"amended\n")
    kept_as_it_was(gate, [], "session s-1 is live", live=["s-1"])
    assert (gate.root / SPEC).read_bytes() == b"amended\n"


def test_3790_a_copy_that_cant_be_written_leaves_the_change(gate: Git) -> None:
    (gate.root / SPEC).write_bytes(b"amended\n")
    private(gate).write_text("a file where the folder goes")
    said: list[str] = []
    with pytest.raises(ShipmillError, match="the gate needs a clean checkout"):
        tick(gate, said)
    assert "can't be made" in said[0]
    assert (gate.root / SPEC).read_bytes() == b"amended\n"


def test_3790_a_restore_that_fails_names_the_copy_it_kept(gate: Git) -> None:
    """The copy is written and checked before git restore runs, so a restore that fails says where it is"""
    (gate.root / "gone.txt").unlink()
    gate.root.chmod(0o555)  # git can't write gone.txt back
    said: list[str] = []
    try:
        with pytest.raises(ShipmillError, match="the gate needs a clean checkout"):
            tick(gate, said)
    finally:
        gate.root.chmod(0o755)
    assert "can't be restored" in said[0] and str(folder(gate)) in said[0]
    assert "gone.txt" in (folder(gate) / "changes.patch").read_text()


def test_3790_a_change_the_copy_doesnt_hold_is_never_restored(gate: Git) -> None:
    """The restore takes back only the files the copy holds: an edit git diff doesn't list stays"""
    (gate.root / SPEC).write_bytes(b"amended\n")
    gate.run("update-index", "--assume-unchanged", "gone.txt")
    (gate.root / "gone.txt").write_bytes(b"not in the copy\n")
    tick(gate, [])
    assert (folder(gate) / "files" / SPEC).read_bytes() == b"amended\n"
    assert not (folder(gate) / "files" / "gone.txt").exists()
    assert (gate.root / "gone.txt").read_bytes() == b"not in the copy\n"


def test_3790_a_merge_under_way_stays(gate: Git) -> None:
    gate.run("switch", "-q", "-c", "side")
    for branch, text in (("side", b"a\n"), ("other", b"b\n")):
        gate.run("checkout", "-q", "-B", branch, "origin/main")
        (gate.root / SPEC).write_bytes(text)
        gate.run("commit", "-q", "-a", "-m", branch)
    assert not gate.ok("merge", "side")
    kept_as_it_was(gate, [], "MERGE_HEAD")


def test_3790_an_unmerged_index_stays_and_leaves_no_half_copy(gate: Git) -> None:
    one, two = (gate.run("hash-object", "-w", "--stdin", stdin=text).strip() for text in (b"a", b"b"))
    entries = f"100644 {one} 1\tboth.txt\n100644 {two} 2\tboth.txt\n100644 {one} 3\tboth.txt\n"
    gate.run("rm", "-q", "--cached", "both.txt")
    gate.run("update-index", "--index-info", stdin=entries.encode())
    kept_as_it_was(gate, [], "can't be saved whole")


def test_3790_a_change_git_diff_doesnt_list_stays_and_leaves_no_empty_copy(gate: Git) -> None:
    """git status shows an intent-to-add entry whose file is gone, git diff doesn't: no copy is made each tick"""
    (gate.root / "new.txt").write_bytes(b"new\n")
    gate.run("add", "-N", "new.txt")
    (gate.root / "new.txt").unlink()
    kept_as_it_was(gate, [], "git diff lists none of them")


def test_3790_a_folder_in_a_files_place_stays(gate: Git) -> None:
    (gate.root / "both.txt").unlink()
    (gate.root / "both.txt").mkdir()
    (gate.root / "both.txt" / "note").write_bytes(b"mine\n")
    kept_as_it_was(gate, [], "in each other's place")
    assert (gate.root / "both.txt" / "note").read_bytes() == b"mine\n"


def test_3790_a_persons_main_working_tree_is_never_touched(gate: Git, tmp_path: Path) -> None:
    main = git_at(tmp_path / "main")
    (main.root / SPEC).write_bytes(b"mine\n")
    said: list[str] = []
    with pytest.raises(ShipmillError, match="the gate needs a clean checkout"):
        tick(main, said)
    assert said == [] and (main.root / SPEC).read_bytes() == b"mine\n"


def test_3790_launchd_which_no_tick_runs_still_refuses(gate: Git) -> None:
    (gate.root / SPEC).write_bytes(b"amended\n")
    with pytest.raises(ShipmillError, match="the gate needs a clean checkout"):
        refresh(GitCheckout(gate), lambda: NOW, print)
    assert (gate.root / SPEC).read_bytes() == b"amended\n"


def test_3790_edits_and_untracked_files_in_the_way_are_kept_apart_on_one_tick(gate: Git, tmp_path: Path) -> None:
    main = git_at(tmp_path / "main")
    (main.root / "landed.txt").write_bytes(b"landed\n")
    main.run("add", "-A")
    main.run("commit", "-q", "-m", "two")
    main.run("push", "-q", "origin", "main")
    (gate.root / SPEC).write_bytes(b"amended\n")
    (gate.root / "landed.txt").write_bytes(b"mine\n")
    said: list[str] = []
    tick(gate, said)
    assert (folder(gate) / "files" / SPEC).read_bytes() == b"amended\n"
    assert (private(gate) / "20261004T120000Z" / "landed.txt").read_bytes() == b"mine\n"
    assert (gate.root / "landed.txt").read_bytes() == b"landed\n" and len(said) == 2


def test_3790_the_gate_check_names_each_copy_until_it_is_deleted(gate: Git) -> None:
    state = gate.common_dir() / "shipmill"
    assert with_tick(GATE, state).saved_edits == ()
    (gate.root / SPEC).write_bytes(b"amended\n")
    tick(gate, [])
    read = with_tick(GATE, state)
    assert [path.resolve() for path in read.saved_edits] == [folder(gate).resolve()]
    check = gate_check(read, "acme/web", NOW, "shipmill")
    assert check.ok
    assert any("saved edits" in line and "read it, then delete" in line for line in check.lines())


def test_3790_status_names_each_copy_in_its_text_and_json_and_never_what_it_holds(tmp_path: Path) -> None:
    """D-251: `shipmill status` names each saved copy, as `shipmill factory` does, its path alone, with no delete
    command an agent could run, until a person deletes it"""
    root = checkout(tmp_path / "repo")
    copy = root / ".git" / "worktrees" / "gate" / "shipmill-displaced" / "20261004T120000Z-edits"
    (copy / "files").mkdir(parents=True)
    (copy / "files" / "secret.txt").write_bytes(b"what the session wrote\n")
    named = str(copy.resolve())
    what = f"edits the gate set aside: {named}: read it, then delete the folder"

    def status(*flags: str) -> tuple[str, dict[str, Any]]:
        ran = shipmill(status_host(tmp_path, Reads((PASSED, VERSION_ROW))), "--repo", str(root), "status", *flags)
        return ran.out, ran.answer if "--json" in flags else {}

    text, _ = status("--text")
    assert f"    notice: {what}" in text.splitlines()
    out, answer = status("--json")
    assert {"kind": "saved_edits", "what": what, "fix": None, "refs": [], "retry_at": None} in answer["machinery"][
        "notices"
    ]
    for shown in (text, out):
        assert "what the session wrote" not in shown and "rm " not in shown and "secret.txt" not in shown

    shutil.rmtree(copy)  # a person read it
    text, _ = status("--text")
    _, answer = status("--json")
    assert "set aside" not in text and named not in json.dumps(answer)
