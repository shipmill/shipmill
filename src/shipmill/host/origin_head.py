"""A checkout's files as its origin/HEAD commit has them (#1876): neither the checkout's own HEAD nor
its working tree matters, since a shared main copy lags a fetch another worktree made. A link is never
followed: its text is its target's path, so it is refused as a file outside the repo"""

import datetime as dt
import os
import subprocess
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from shipmill.domain.errors import ShipmillError
from shipmill.domain.grammar import FULL_OID
from shipmill.domain.measures.measured import timestamp
from shipmill.policy.direction import OutsideRepo

type Git = Callable[[Path, Sequence[str]], subprocess.CompletedProcess[str]]
"""Runs git with these arguments in a checkout"""

LINK = "120000"


def run_git(checkout: Path, args: Sequence[str]) -> subprocess.CompletedProcess[str]:
    """LC_ALL=C: a message a caller reads is git's own, never a translation"""
    cmd = ["git", "-C", str(checkout), *args]
    env = {**os.environ, "LC_ALL": "C"}
    return subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", check=False, env=env)


def state_folder(checkout: Path, git: Git = run_git) -> Path | None:
    """`<git common dir>/shipmill`; None for a missing folder or one outside git, where nothing is
    kept. Any other failure of git is refused"""
    if not checkout.is_dir():
        return None
    proc = git(checkout, ["rev-parse", "--path-format=absolute", "--git-common-dir"])
    if proc.returncode == 0:
        return Path(proc.stdout.strip()) / "shipmill"
    if "not a git repository" in proc.stderr:
        return None
    raise ShipmillError(f"git rev-parse in {checkout}: {proc.stderr.strip()}")


def kept_folder(checkout: Path, git: Git = run_git) -> Path | None:
    """The same folder for a command that goes on without it, such as one that writes the item cache after its
    own GitHub write: None whenever git can't name it, a broken checkout included"""
    proc = git(checkout, ["rev-parse", "--path-format=absolute", "--git-common-dir"])
    found = proc.stdout.strip()
    return Path(found) / "shipmill" if proc.returncode == 0 and found else None


@dataclass(frozen=True, slots=True)
class OriginHead:
    """The commit origin/HEAD names, and each of its files under the paths asked for, with its mode"""

    checkout: Path
    commit: str
    files: Mapping[str, str]
    git: Git = run_git

    def where(self, path: str) -> str:
        """A file as a message names it"""
        return f"{self.checkout}: origin/HEAD:{path}"

    def text(self, path: str) -> str | None:
        """The file's text; None when the commit has none"""
        mode = self.files.get(path)
        if mode is None:
            return None
        if mode == LINK:
            raise OutsideRepo(f"{self.where(path)} is a link, whose text is never read")
        proc = self.git(self.checkout, ["show", f"{self.commit}:{path}"])
        if proc.returncode != 0:
            raise ShipmillError(f"git show {self.commit}:{path} in {self.checkout}: {proc.stderr.strip()}")
        return proc.stdout

    def folder(self, path: str) -> dict[str, str]:
        """The text of each `.md` file right in the folder, by its name; a link is no file of it"""
        found = {}
        for name, mode in self.files.items():
            parent, _, file = name.rpartition("/")
            if parent == path and file.endswith(".md") and mode != LINK:
                found[file] = self.text(name) or ""
        return found

    def first_listed(self, line: str, paths: Sequence[str]) -> dt.datetime | None:
        """When a line matching the pattern first entered the paths' history at the commit"""
        asked = ["log", "--reverse", "--format=%cI", "-G", line, self.commit, "--", *paths]
        proc = self.git(self.checkout, asked)
        if proc.returncode != 0:
            raise ShipmillError(f"git log in {self.checkout}: {proc.stderr.strip()}")
        lines = proc.stdout.split()
        return timestamp(lines[0]) if lines else None


def origin_head(checkout: Path, paths: Sequence[str], git: Git = run_git) -> OriginHead:
    """The checkout's origin/HEAD with its files under paths, refused when it names no commit"""
    commit, why = _head(checkout, git)
    if commit is None:
        raise ShipmillError(
            f"{checkout}: {why}",
            f"run `git -C {checkout} fetch origin` and `git -C {checkout} remote set-head origin --auto`,"
            " then run the command again",
        )
    return _files(checkout, commit, paths, git)


def fetched_head(checkout: Path, paths: Sequence[str], git: Git = run_git) -> OriginHead | None:
    """origin_head for a caller that reads the working tree without one: None when origin/HEAD names no
    commit, as outside git or in a clone that never set it"""
    commit, _ = _head(checkout, git)
    return None if commit is None else _files(checkout, commit, paths, git)


def _head(checkout: Path, git: Git) -> tuple[str | None, str]:
    """The commit origin/HEAD names, else None and why"""
    proc = git(checkout, ["rev-parse", "--verify", "--quiet", "origin/HEAD^{commit}"])
    commit = proc.stdout.strip()
    if proc.returncode != 0 or not FULL_OID.fullmatch(commit):
        return None, proc.stderr.strip() or "origin/HEAD names no commit"
    return commit, ""


def _files(checkout: Path, commit: str, paths: Sequence[str], git: Git) -> OriginHead:
    listed = git(checkout, ["ls-tree", "-r", "-z", "--full-tree", commit, "--", *paths])
    if listed.returncode != 0:
        raise ShipmillError(f"git ls-tree in {checkout}: {listed.stderr.strip()}")
    files = {}
    for entry in listed.stdout.split("\0"):
        said, _, name = entry.partition("\t")
        if name:
            files[name] = said.split(" ", 1)[0]
    return OriginHead(checkout, commit, files, git)
