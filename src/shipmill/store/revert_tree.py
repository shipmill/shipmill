"""The commits a revert is made of. It runs git and never GitHub, and builds them from git's objects alone, so
the working tree, the index and the current branch stay as they were"""

import subprocess
from collections.abc import Sequence
from dataclasses import dataclass

from shipmill.domain.errors import ShipmillError
from shipmill.gitrepo import REMOTE
from shipmill.store.pull_branch import PullBranch


@dataclass(frozen=True, slots=True)
class Reverts:
    """The last revert's commit and the files the reverts change; or, in `conflict`, the first merge commit
    whose revert doesn't apply and the files it conflicts in"""

    commit: str
    files: tuple[str, ...]
    conflict: tuple[str, tuple[str, ...]] | None = None


class RevertTree(PullBranch):
    """The checkout at top"""

    def fetched(self) -> tuple[str, str]:
        """origin's default branch and its tip, fetched now"""
        base = self.default_branch()
        self._git.run("fetch", "-q", REMOTE, f"+refs/heads/{base}:refs/remotes/{REMOTE}/{base}")
        return base, self._git.sha(f"refs/remotes/{REMOTE}/{base}")

    def reverts(self, head: str, merges: Sequence[str]) -> Reverts:
        """One revert commit per merge commit on head, in the order given, each as `git revert` makes it, with
        `-m 1` for a merge of two parents"""
        current = head
        for merge in merges:
            parents = self._git.run("rev-list", "--parents", "-n", "1", merge).split()[1:]
            if len(parents) not in (1, 2):
                raise ShipmillError(f"{merge[:7]} has {len(parents)} parents, and git reverts one or two")
            tree, conflicting = self._undone(current, merge, parents[0])
            if conflicting:
                return Reverts(current, (), (merge, conflicting))
            subject = self._git.run("log", "-1", "--format=%s", merge).strip()
            reverses = f", reversing\nchanges made to {parents[0]}" if len(parents) == 2 else ""
            message = f'Revert "{subject}"\n\nThis reverts commit {merge}{reverses}.'
            current = self._git.run("commit-tree", tree, "-p", current, "-m", message).strip()
        files = self._git.run("diff", "--name-only", "-z", head, current).split("\0")
        return Reverts(current, tuple(name for name in files if name))

    def _undone(self, current: str, merge: str, parent: str) -> tuple[str, tuple[str, ...]]:
        """The tree of current without what merge changed over parent, and the files that conflict"""
        asked = ["merge-tree", "--write-tree", "--name-only", "--no-messages", "-z", f"--merge-base={merge}"]
        done = subprocess.run(
            ["git", "-C", str(self._top), *asked, current, parent], capture_output=True, text=True, check=False
        )
        tree, *names = done.stdout.split("\0")
        if done.returncode not in (0, 1) or not tree:
            raise ShipmillError(f"git merge-tree for the revert of {merge[:7]} failed: {done.stderr.strip()}")
        return tree, tuple(sorted({name for name in names if name})) if done.returncode else ()

    def pushed(self, branch: str, head: str, commit: str) -> bool | None:
        """Whether origin's branch holds the same reverts of head as commit, as an earlier run left it: the
        same trees and messages, whoever made them and when. None without the branch"""
        tip = self._git.remote_branch(branch)
        if tip is None:
            return None
        self._git.run("fetch", "-q", REMOTE, f"refs/heads/{branch}")
        return self._said(head, tip) == self._said(head, commit)

    def _said(self, head: str, tip: str) -> str:
        return self._git.run("log", "--format=%T %B", f"{head}..{tip}")

    def push(self, refspec: str) -> None:
        failed = self._git.push(refspec)
        if failed:
            ref = refspec.rpartition(":")[2]
            raise ShipmillError(f"git push of {ref} to {REMOTE} failed: {failed}", "run it again")
