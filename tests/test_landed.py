"""`script landed` (S-171-22) in a scratch repository: a commit on the ref, a rebased copy, a copy whose
CHANGELOG.md differs, and one that didn't land. #1215: patch ids keep whitespace (D-92), and a git
without `git patch-id --verbatim` matches none"""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from shipmill.commands.script_landed import OLD_GIT, Fate, read

from .moved_commands import Ran, ran, refusal

SCRIPT = Path(__file__).resolve().parents[1] / "skills" / "github-pr-triage" / "scripts" / "landed.py"
ENV = {
    **os.environ,
    "GIT_AUTHOR_NAME": "t",
    "GIT_AUTHOR_EMAIL": "t@example.com",
    "GIT_COMMITTER_NAME": "t",
    "GIT_COMMITTER_EMAIL": "t@example.com",
}
BASE = "x = 1\n"
INDENTED = BASE + "if x:\n    print(1)\n    print(2)\n"
REINDENTED = BASE + "if x:\n    print(1)\nprint(2)\n"


def git(repo: Path, *args: str, stdin: str | None = None) -> str:
    proc = subprocess.run(["git", *args], cwd=repo, env=ENV, capture_output=True, text=True, input=stdin, check=True)
    return proc.stdout


def commit(repo: Path, name: str, text: str, message: str) -> str:
    (repo / name).write_text(text, encoding="utf-8")
    git(repo, "add", "--", name)
    git(repo, "commit", "-q", "-m", message)
    return git(repo, "rev-parse", "HEAD").strip()


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    """main holds a landed commit adding an indented block; topic re-indents it; copy is a
    byte-identical rebased copy of it"""
    git(tmp_path, "init", "-q", "-b", "main")
    commit(tmp_path, "a.py", BASE, "base")
    git(tmp_path, "branch", "topic")
    git(tmp_path, "branch", "copy")
    commit(tmp_path, "a.py", INDENTED, "add the block")
    git(tmp_path, "switch", "-q", "topic")
    commit(tmp_path, "a.py", REINDENTED, "add the block")
    git(tmp_path, "switch", "-q", "copy")
    commit(tmp_path, "b.txt", "other\n", "something else first")
    git(tmp_path, "cherry-pick", "main")
    commit(tmp_path, "CHANGELOG.md", "## Unreleased\n", "changelog only")
    git(tmp_path, "switch", "-q", "main")
    return tmp_path


def landed(repo: Path, *args: str, tty: bool = True) -> Ran:
    """The command on args in repo, its text as a terminal gets it unless tty is False"""
    return ran("script", "landed", "--repo", str(repo), "--onto", "main", *args, tty=tty)


def test_a_reindent_only_commit_did_not_land(repo: Path) -> None:
    stable = [git(repo, "patch-id", "--stable", stdin=git(repo, "show", ref)).split()[0] for ref in ("main", "topic")]
    assert stable[0] == stable[1]  # --stable, as before #1215, hashed them the same
    done = landed(repo, "topic")
    assert done.code == 1 and done.out.endswith(" NOT LANDED: add the block\n")


def test_a_byte_identical_rebased_copy_landed(repo: Path) -> None:
    done = landed(repo, "copy~1")
    main = git(repo, "rev-parse", "main")[:7]
    assert (done.code, done.out.split(" ", 1)[1]) == (0, f"landed as {main}: add the block\n")


def test_s171_22_a_copy_whose_changelog_differs_landed(repo: Path) -> None:
    git(repo, "switch", "-q", "copy")
    (repo / "CHANGELOG.md").write_text("## 1.0.0\n", encoding="utf-8")
    both = commit(repo, "c.txt", "c\n", "a fix")
    git(repo, "add", "CHANGELOG.md")
    git(repo, "commit", "-q", "--amend", "--no-edit")
    both = git(repo, "rev-parse", "HEAD").strip()
    git(repo, "switch", "-q", "main")
    onto = commit(repo, "c.txt", "c\n", "a fix")
    done = landed(repo, "copy")
    assert (done.code, done.out) == (0, f"{both[:7]} landed as {onto[:7]} (CHANGELOG.md differs): a fix\n")


def test_s171_22_script_landed_prints_one_object_and_exits_1_when_a_commit_did_not_land(repo: Path) -> None:
    done = landed(repo, "main", "copy~1", "topic", "copy", tty=False)
    found = json.loads(done.out)
    assert (done.code, found["ok"], found["command"], found["landed"]) == (1, True, "script landed", False)
    fates = [(one["commit"], one["fate"], one["copy"]) for one in found["commits"]]
    sha = {ref: git(repo, "rev-parse", ref).strip() for ref in ("main", "copy~1", "topic", "copy")}
    assert fates == [
        (sha["main"], Fate.ON_REF, None),
        (sha["copy~1"], Fate.COPIED, sha["main"]),
        (sha["topic"], Fate.NOT_LANDED, None),
        (sha["copy"], Fate.CHANGELOG_ALONE, None),
    ]
    whole = landed(repo, "main", "copy~1", tty=False)
    assert (whole.code, json.loads(whole.out)["landed"]) == (0, True)


def test_s171_22_a_git_failure_and_a_bad_depth_exit_2_never_1(
    repo: Path, tmp_path_factory: pytest.TempPathFactory
) -> None:
    where = ("--repo", str(repo))
    assert "nope" in refusal("script", "landed", *where, "--onto", "nope", "main")
    assert "gone" in refusal("script", "landed", *where, "--onto", "main", "gone")
    assert "--depth must be positive" in refusal("script", "landed", *where, "--onto", "main", "main", "--depth", "0")
    bare = str(tmp_path_factory.mktemp("bare"))
    assert "is not a git checkout" in refusal("script", "landed", "--repo", bare, "--onto", "main", "main")


def test_s171_22_a_subfolder_reads_the_whole_checkout(repo: Path) -> None:
    """The patch id without CHANGELOG.md is of the whole commit, not of the folder the command ran in"""
    (repo / "docs").mkdir()
    done = landed(repo / "docs", "topic")
    assert done.code == 1 and "NOT LANDED" in done.out


def test_s171_22_the_skills_script_runs_the_command(repo: Path) -> None:
    for ref, code in (("main", 0), ("topic", 1)):
        done = subprocess.run(
            [sys.executable, str(SCRIPT), "--onto", "main", ref], cwd=repo, env=ENV, capture_output=True, text=True
        )
        assert (done.returncode, json.loads(done.stdout)["landed"]) == (code, code == 0), done.stderr


def test_s171_22_depth_bounds_the_commits_of_the_ref_searched(repo: Path) -> None:
    commit(repo, "later.txt", "later\n", "later")
    assert landed(repo, "copy~1", "--depth", "1").code == 1
    assert landed(repo, "copy~1", "--depth", "2").code == 0


def test_a_patch_that_is_not_utf_8_is_read(repo: Path) -> None:
    git(repo, "switch", "-q", "topic")
    (repo / "latin.txt").write_bytes(b"caf\xe9\n")
    git(repo, "add", "latin.txt")
    git(repo, "commit", "-q", "-m", "latin")
    git(repo, "switch", "-q", "main")
    git(repo, "cherry-pick", "topic")
    commit(repo, "later.txt", "later\n", "later")
    assert landed(repo, "topic").code == 0


def test_on_old_git_no_commit_lands_by_patch_id(repo: Path) -> None:
    found = read(repo, ["copy~1"], "main", verbatim=False)
    assert ([one.fate for one in found.commits], found.landed) == ([Fate.NOT_LANDED], False)
    assert found.notes == (OLD_GIT,)


def test_on_old_git_ancestry_still_lands(repo: Path) -> None:
    found = read(repo, ["main~1", "main"], "main", verbatim=False)
    assert found.landed and {one.fate for one in found.commits} == {Fate.ON_REF}


def test_on_old_git_a_changelog_only_commit_is_compared_by_hand(repo: Path) -> None:
    found = read(repo, ["copy"], "main", verbatim=False)
    assert ([one.fate for one in found.commits], found.landed) == ([Fate.CHANGELOG_ALONE], False)
