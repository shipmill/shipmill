"""Git on the gate's checkout: `domain.gate.host.Checkout`, and the local landing branch against
origin's (S-011-16). A branch reaches git only inside a refspec or a full ref, never as an argument
git could read as an option (#889)"""

import datetime as dt
import shutil
from collections.abc import Sequence
from pathlib import Path

from shipmill.domain.gate.checkout import Main
from shipmill.domain.gate.worktrees import Worktree
from shipmill.host.git import REMOTE, Git
from shipmill.host.worktrees import HEADS, listed


def tracking(branch: str) -> str:
    return f"refs/remotes/{REMOTE}/{branch}"


def read_main(git: Git, branch: str) -> Main:
    """After a fetch of origin's branch, so it is GitHub's"""
    remote = git.run("rev-parse", "--verify", "-q", f"{tracking(branch)}^{{commit}}").strip()
    if not git.ok("rev-parse", "--verify", "-q", f"{HEADS}{branch}"):
        return Main(branch, None, remote, 0, 0, False)
    local = git.sha(f"{HEADS}{branch}")
    ahead, behind = git.run("rev-list", "--left-right", "--count", f"{local}...{remote}").split()
    on = git.ok("symbolic-ref", "-q", "HEAD") and git.run("symbolic-ref", "-q", "HEAD").strip() == f"{HEADS}{branch}"
    return Main(branch, local, remote, int(ahead), int(behind), on)


class GitCheckout:
    """`domain.gate.host.Checkout` over the tick's one git, which fetches a branch at most once"""

    def __init__(self, git: Git) -> None:
        self._git = git

    @property
    def root(self) -> Path:
        return self._git.root

    def landing_branch(self) -> str:
        return self._git.landing_branch()

    def track(self, branch: str) -> None:
        self._git.track(branch)

    def linked(self) -> bool:
        """A linked worktree's git dir is not the common one"""
        out = self._git.run("rev-parse", "--path-format=absolute", "--git-dir", "--git-common-dir").split("\n")
        return Path(out[0]).resolve() != Path(out[1]).resolve()

    def changed(self) -> list[str]:
        return [line[3:] for line in self._git.run("status", "--porcelain", "--untracked-files=no").splitlines()]

    def on(self) -> str | None:
        branch = self._git.run("rev-parse", "--abbrev-ref", "HEAD").strip()
        return None if branch == "HEAD" else branch

    def added(self, branch: str) -> set[str]:
        diff = ("diff", "--name-only", "-z", "--no-renames", "--diff-filter=A", "HEAD", tracking(branch))
        return {path for path in self._git.run(*diff).split("\0") if path}

    def untracked(self) -> set[str]:
        # a nested repository is listed as its directory, with a trailing slash
        out = self._git.run("ls-files", "--others", "--exclude-standard", "-z")
        return {path.rstrip("/") for path in out.split("\0") if path}

    def displace(self, files: Sequence[str], now: dt.datetime) -> Path:
        """Under the worktree's private git dir, never the working tree, keeping their paths; the
        directories they leave empty go"""
        folder = Path(self._git.run("rev-parse", "--absolute-git-dir").strip()) / "shipmill-displaced"
        folder /= now.astimezone(dt.UTC).strftime("%Y%m%dT%H%M%SZ")
        folder.mkdir(parents=True)  # an existing folder fails: nothing is moved over another tick's files
        root = self.root.resolve()
        for name in files:
            source = root / name
            (folder / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.move(source, folder / name)
            parent = source.parent
            while parent != root and not any(parent.iterdir()):
                parent.rmdir()
                parent = parent.parent
        return folder

    def detach(self, branch: str) -> None:
        self._git.run("checkout", "-q", "--detach", tracking(branch))

    def main(self, branch: str) -> Main:
        return read_main(self._git, branch)

    def worktrees(self) -> list[Worktree]:
        return listed(self._git)

    def clean(self, path: Path) -> bool:
        return not Git(path).run("status", "--porcelain").strip()

    def move(self, main: Main) -> None:
        # only from the local sha read_main saw, so a branch that moved since stays
        self._git.run("update-ref", "-m", "shipmill catch-up", f"{HEADS}{main.branch}", main.remote, str(main.local))

    def forward(self, path: Path, branch: str) -> None:
        Git(path).run("merge", "-q", "--ff-only", tracking(branch))
