"""Git on the gate's checkout: `domain.gate.host.Checkout`, and the local landing branch against
origin's (S-011-16). A branch reaches git only inside a refspec or a full ref, never as an argument
git could read as an option (#889)"""

import datetime as dt
import shutil
from collections.abc import Sequence
from pathlib import Path

from shipmill.domain.errors import ShipmillError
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


def check_origin(git: Git, repo: str) -> None:
    """The gate's checkout is repo's, by its origin"""
    owner, _, name = repo.partition("/")
    if not owner or not name or "/" in name:
        raise ShipmillError(f"repo must be owner/name, got {repo!r}")
    origin = git.run("remote", "get-url", "origin").strip()
    at = origin.lower().removesuffix("/").removesuffix(".git")
    if not at.endswith((f"/{repo.lower()}", f":{repo.lower()}")):
        raise ShipmillError(f"{git.root}'s origin is {origin}, not {repo}", f"run the gate in a checkout of {repo}")


def shared_landing(git: Git, current: bool) -> str | None:
    """D-158: the landing branch whose origin/<branch> the tick has current, which the walk's
    watch_state.py runs then fetch no more (--fetched): the refresh fetched it, or the pre-check
    found the default branch current (current), when the landing branch is read here, with no
    fetch; None otherwise, and watch_state.py fetches as before"""
    if current and git.landing_tracked() is None:
        git.landing_branch()
    return git.landing_tracked()


def origin_head(git: Git) -> str:
    """The checkout's origin/HEAD, the branch the pre-check reads before the first change check;
    origin's default branch as `git ls-remote` names it when the checkout set none"""
    if git.ok("symbolic-ref", "--quiet", "refs/remotes/origin/HEAD"):
        return git.run("symbolic-ref", "--short", "refs/remotes/origin/HEAD").strip().removeprefix("origin/")
    return git.default_branch()


def clear_drafts(root: Path) -> None:
    """S-005-22 (#2221): empty the checkout's tmp/, where headless sessions leave the comment
    drafts they can't rm, before a headless launch, which comes only once no session of the
    gate runs. A tmp/ that is a symlink or missing is left alone; a symlink inside it goes
    without its target, and rmtree never follows one; a folder holding a .git, a session's
    worktree, stays for the prune (D-127). An entry that can't be removed fails the tick
    with its path, recorded as any failed tick is (S-048-9)"""
    folder = root / "tmp"
    if folder.is_symlink() or not folder.is_dir():
        return
    for entry in folder.iterdir():
        try:
            if entry.is_symlink() or not entry.is_dir():
                entry.unlink()
            elif not (entry / ".git").exists(follow_symlinks=False):
                shutil.rmtree(entry)
        except OSError as exc:
            raise ShipmillError(
                f"{entry} can't be removed before a headless launch ({exc}); no session starts",
                f"remove {entry} by hand, or make it writable",
            ) from exc
