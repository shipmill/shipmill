"""A change's commits read by git, and its test command run on a commit's tree (spec 076), each run in a
detached worktree under the system's temp folder that is gone after, so the checkout is never switched"""

import os
import shutil
import signal
import subprocess
import tempfile
from collections.abc import Sequence
from pathlib import Path

from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.proof import Change, ProofRun
from shipmill.host.git import Git

TESTS_WORD = "{tests}"
TAIL = 40  # the output lines kept of a run
EMPTY_TREE = "4b825dc642cb6eb9a060e54bf8d69288fbee4904"


class ProofRuns:
    """The history of the checkout at root, and command run on its commits, each run bounded by timeout seconds"""

    def __init__(self, root: Path, command: Sequence[str], timeout: int) -> None:
        self._root = root
        self._git = Git(root)
        self._command = tuple(command)
        self._timeout = timeout

    # -- the change ----------------------------------------------------------------------------------

    def commit(self, ref: str, flag: str) -> str:
        """The commit a flag's ref names"""
        if ref.startswith("-") or not self._git.ok("rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}"):
            raise ShipmillError(
                f"{flag} {ref} is not a commit; pass a ref that names one, such as origin/main, after a git fetch"
            )
        return self._git.sha(ref)

    def commits(self, base: str, head: str) -> tuple[str, tuple[str, ...]]:
        """The merge base of two commits, and the first-parent commits from it to head, oldest first"""
        merge_base = self._git.run("merge-base", base, head).strip()
        listed = self._git.run("rev-list", "--reverse", "--first-parent", f"{merge_base}..{head}")
        return merge_base, tuple(listed.split())

    def changed(self, commit: str) -> tuple[Change, ...]:
        return self.between(self._parent(commit), commit)

    def between(self, old: str, new: str) -> tuple[Change, ...]:
        words = self._git.run("diff", "--name-status", "-z", "-M", old, new, "--").split("\0")
        found: list[Change] = []
        at = 0
        while at < len(words) and words[at]:
            renamed = words[at][0] in "RC"
            found.append(Change(words[at][0], words[at + 1], words[at + 1 + renamed]))
            at += 2 + renamed
        return tuple(found)

    def removed(self, commit: str, path: str) -> int | None:
        counted = self._git.run("diff", "--numstat", "--no-renames", self._parent(commit), commit, "--", path).strip()
        if not counted:
            return 0
        gone = counted.splitlines()[0].split("\t")[1]
        return None if gone == "-" else int(gone)

    def _parent(self, commit: str) -> str:
        first = f"{commit}^1"
        return self._git.sha(first) if self._git.ok("rev-parse", "--verify", "--quiet", first) else EMPTY_TREE

    # -- a run ---------------------------------------------------------------------------------------

    def run(self, commit: str, tests: Sequence[str]) -> ProofRun:
        words = [each for word in self._command for each in (tests if word == TESTS_WORD else (word,))]
        if not words:
            raise ShipmillError(
                "the command after -- is only {tests} and there is no test file to put there; name the test runner"
            )
        holder = Path(tempfile.mkdtemp(prefix="test_proof-"))
        tree = holder / "tree"
        try:
            self._git.run("worktree", "add", "--quiet", "--detach", str(tree), commit)
            return self._ran(words, tree, commit)
        finally:
            removed = self._git.ok("worktree", "remove", "--force", str(tree))
            shutil.rmtree(holder, ignore_errors=True)
            if not removed:  # a tree the command broke: its record goes once the folder has
                self._git.ok("worktree", "prune")

    def _ran(self, words: Sequence[str], tree: Path, commit: str) -> ProofRun:
        """The words run without a shell in the tree"""
        try:
            started = subprocess.Popen(
                words,
                cwd=tree,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                start_new_session=True,
            )
        except OSError as error:
            raise ShipmillError(f"{words[0]} could not start: {error}; pass a command on PATH after --") from None
        try:
            out, _ = started.communicate(timeout=self._timeout)
        except subprocess.TimeoutExpired:
            if hasattr(os, "killpg"):
                os.killpg(started.pid, signal.SIGKILL)
            else:
                started.kill()
            started.wait()  # not communicate(): a child that left the group may hold the output open
            if started.stdout is not None:
                started.stdout.close()
            raise ShipmillError(
                f"{' '.join(words)} ran past --timeout {self._timeout}s on {commit[:7]}; raise --timeout or narrow "
                "the command to the touched tests"
            ) from None
        return ProofRun(started.returncode, tuple(out.decode("utf-8", errors="replace").splitlines()[-TAIL:]))
