"""The checkout a spec's pull request is made from or read in, and its origin. It runs git and `specs.py`,
never GitHub. The commit is built in a scratch index from origin's base, so the working tree, the index and
the current branch stay as they were"""

import os
import stat
import subprocess
import sys
import tempfile
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from pathlib import Path, PurePosixPath

from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.spec_file import SpecHead, SpecPath
from shipmill.domain.gate.spec_text import SPEC_PATH
from shipmill.domain.grammar import GOAL_ID
from shipmill.domain.items.pull_plan import QUALITY_BAR
from shipmill.host.git import REMOTE, Git
from shipmill.scripts import specs as _specs


def specs_command(*words: str) -> list[str]:
    """A `specs.py` command in a child, whose folder is the repo's root and whose output is its own; -P
    keeps that folder off sys.path, so a repo's own `argparse.py` or `shipmill/` shadows nothing"""
    return [sys.executable, "-P", "-m", _specs.__name__, *words]


class SpecTree:
    """The checkout at top"""

    def __init__(self, top: Path) -> None:
        self._top = top
        self._git = Git(top)

    # -- the working tree --------------------------------------------------------------------------

    def plain(self, path: PurePosixPath) -> bool:
        """A regular file reached through no symlink, neither the file nor a folder on its way, so nothing
        outside the repo can reach the commit"""
        found = self._top / path
        return found.is_file() and found.resolve() == self._top.resolve().joinpath(*path.parts)

    def problems(self) -> str | None:
        """What `specs.py check` says of the specs, as CI runs it; None when they pass"""
        done = self._specs("check")
        return None if done.returncode == 0 else _said(done)

    def head(self, path: PurePosixPath) -> SpecHead:
        """The spec's first lines, as specs.py parses them"""
        parsed, problems = _specs.parse(self._top / path)
        if parsed is None or problems:
            raise ShipmillError("\n".join(problems))
        serves = (parsed.serves or "").strip()
        goals = () if serves in ("", QUALITY_BAR) else tuple(name.strip() for name in serves.split(","))
        odd = [name for name in goals if GOAL_ID.fullmatch(name) is None]
        if odd:
            raise ShipmillError(
                f"{path}'s serves: line names {', '.join(map(repr, odd))}; it names goal ids (G-n) or "
                f"'{QUALITY_BAR}' alone"
            )
        return SpecHead(parsed.title, parsed.status, goals)

    def contradictions(self, base: str, spec: PurePosixPath) -> tuple[str, ...]:
        """What the spec names that origin's base or the decisions log lacks, a line each, less what the
        base's own copy of the spec names too (spec 099); raises when it can't be read"""
        self._fetch(base)
        done = self._specs("contradictions", "--new-only", "--base", f"{REMOTE}/{base}", spec.as_posix())
        if done.returncode == 0:
            return ()
        findings = tuple(line for line in done.stdout.splitlines() if line.strip())
        if done.returncode == 1 and findings:  # a crash exits 1 too, with no finding printed
            return findings
        raise ShipmillError(f"specs.py contradictions can't read {spec}:\n{_said(done)}")

    def _specs(self, *words: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            specs_command(*words), cwd=self._top, capture_output=True, text=True, encoding="utf-8", check=False
        )

    # -- origin ------------------------------------------------------------------------------------

    def default_branch(self) -> str:
        return self._git.default_branch()

    def _fetch(self, branch: str) -> str:
        """Fetch origin's branch into its tracking ref; the ref"""
        tracking = f"refs/remotes/{REMOTE}/{branch}"
        self._git.run("fetch", "-q", REMOTE, f"+refs/heads/{branch}:{tracking}")
        return tracking

    def stale(self, base: str, paths: Sequence[PurePosixPath]) -> tuple[PurePosixPath, ...]:
        """The paths that changed on origin's base since the working tree's commit left it: publishing the
        tree's copy would undo that change"""
        tracking = self._fetch(base)
        since = self._git.run("merge-base", "HEAD", tracking).strip()
        return tuple(path for path in paths if self._git.differs(since, tracking, path.as_posix()))

    def commit(self, base: str, paths: Sequence[PurePosixPath], message: str) -> str:
        """One commit on origin's base that holds the working tree's paths, in this checkout alone; its SHA"""
        tracking = self._fetch(base)
        with tempfile.TemporaryDirectory() as folder:
            scratch = Git(self._top)
            scratch.env = {"GIT_INDEX_FILE": str(Path(folder) / "index")}
            scratch.run("read-tree", tracking)
            for path in paths:
                mode = "100755" if os.stat(self._top / path).st_mode & stat.S_IXUSR else "100644"
                blob = self._git.run("hash-object", "-w", "--", path.as_posix()).strip()
                scratch.run("update-index", "--add", "--cacheinfo", f"{mode},{blob},{path.as_posix()}")
            tree = scratch.run("write-tree").strip()
        if tree == self._git.run("rev-parse", f"{tracking}^{{tree}}").strip():
            listed = ", ".join(path.as_posix() for path in paths)
            raise ShipmillError(f"{listed} read the same on {REMOTE}/{base}: the pull request would change nothing")
        return self._git.run("commit-tree", tree, "-p", tracking, "-m", message).strip()

    def pushed(self, branch: str, commit: str, base: str, paths: Sequence[PurePosixPath]) -> bool | None:
        """Whether origin's branch is what an earlier run pushed for this commit: one commit on the base with
        its message that changes nothing but the paths, each as the commit has it. None without the branch"""
        if self._git.remote_branch(branch) is None:
            return None
        tip, git = self._fetch(branch), self._git
        parents = git.run("rev-list", "--parents", "-n", "1", tip).split()[1:]
        if len(parents) != 1 or not git.ok("merge-base", "--is-ancestor", parents[0], f"{REMOTE}/{base}"):
            return False
        names = [path.as_posix() for path in paths]
        moved = git.run("diff", "--name-only", "--no-renames", "-z", parents[0], tip).split("\0")
        same = git.run("log", "-1", "--format=%B", tip) == git.run("log", "-1", "--format=%B", commit)
        return same and set(moved) - {""} <= set(names) and git.ok("diff", "--quiet", tip, commit, "--", *names)

    def push(self, refspec: str) -> None:
        failed = self._git.push(refspec)
        if failed:
            raise ShipmillError(f"git push of {refspec.rpartition('/')[2]} to {REMOTE} failed: {failed}")

    # -- a pull request's head ---------------------------------------------------------------------

    @contextmanager
    def at_pull(self, number: int, head: str, base: str) -> Iterator[tuple[SpecTree, tuple[SpecPath, ...]]]:
        """A checkout of the pull request's head, gone after, and the specs it adds to origin's base"""
        git, onto = self._git, self._fetch(base)
        git.run("fetch", "-q", REMOTE, f"refs/pull/{number}/head")
        if not git.ok("cat-file", "-e", f"{head}^{{commit}}"):
            raise ShipmillError(f"#{number}'s head {head[:7]} isn't what {REMOTE} serves for it", "run it again")
        if not git.ok("merge-base", onto, head):
            said = f"git finds no common commit of #{number}'s head and {REMOTE}/{base}"
            raise ShipmillError(said, "in a shallow clone, run `git fetch --unshallow` first")
        added = git.run("diff", "--name-only", "--diff-filter=A", "-M", f"{onto}...{head}", "--", "docs/specs/")
        specs = tuple(SpecPath.parse(path) for path in added.splitlines() if SPEC_PATH.fullmatch(path))
        with tempfile.TemporaryDirectory() as folder:
            tree = Path(folder).resolve() / "head"
            git.run("-c", "core.hooksPath=/dev/null", "worktree", "add", "-q", "--detach", str(tree), head)
            try:
                yield SpecTree(tree), specs
            finally:
                git.run("worktree", "remove", "--force", str(tree))


def _said(done: subprocess.CompletedProcess[str]) -> str:
    return "\n".join(part.strip() for part in (done.stdout, done.stderr) if part.strip())
