"""Git on the gate's checkout: `domain.gate.host.Checkout`, and the local landing branch against
origin's (S-011-16). A branch reaches git only inside a refspec or a full ref, never as an argument
git could read as an option (#889)"""

import datetime as dt
import os
import shutil
import tempfile
from collections.abc import Sequence
from pathlib import Path

from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.checkout import DISPLACED, EDITS, Main
from shipmill.domain.gate.worktrees import Worktree
from shipmill.host.git import REMOTE, Git
from shipmill.host.worktrees import HEADS, listed

# in a worktree's private git dir while git waits for a merge, a pick, or a rebase to go on
UNDER_WAY = ("MERGE_HEAD", "CHERRY_PICK_HEAD", "REVERT_HEAD", "rebase-merge", "rebase-apply")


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
        folder = self._displaced(now)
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

    def _displaced(self, now: dt.datetime) -> Path:
        private = Path(self._git.run("rev-parse", "--absolute-git-dir").strip())
        return private / DISPLACED / now.astimezone(dt.UTC).strftime("%Y%m%dT%H%M%SZ")

    def set_aside(self, now: dt.datetime) -> Path:
        """`files/` holds each changed file as it is, changes.patch all of it against HEAD, deletions and modes
        included, and staged.patch the index where it is neither HEAD's nor the files'"""
        if not (names := self._apart()):  # such as an intent-to-add entry whose file is gone: no empty copy a tick
            raise ShipmillError("git status shows changes, but git diff lists none of them")
        folder = self._displaced(now)
        folder = folder.with_name(folder.name + EDITS)
        try:
            folder.mkdir(parents=True)
        except OSError as exc:  # another tick's folder too: nothing is saved over it
            raise ShipmillError(f"{folder} can't be made: {exc}") from exc
        try:
            self._save(names, folder)
        except (OSError, ShipmillError) as exc:  # nothing was restored yet, so the checkout still has it all
            shutil.rmtree(folder)
            raise ShipmillError(f"they can't be saved whole: {exc}") from exc
        # only the paths the copy holds, each literally: one git diff doesn't list stays as it is
        restore = ("--literal-pathspecs", "restore", "--source=HEAD", "--staged", "--worktree")
        try:
            self._git.run(
                *restore, "--pathspec-from-file=-", "--pathspec-file-nul", stdin=b"\0".join(map(os.fsencode, names))
            )
        except ShipmillError as exc:  # the copy is whole, and a person reads it before anything is lost
            raise ShipmillError(f"the files can't be restored; the copy is in {folder}: {exc}") from exc
        if left := self.changed():
            raise ShipmillError(f"{left[0]} still differs from HEAD once restored; the copy is in {folder}")
        return folder

    def _apart(self) -> list[str]:
        """The paths whose file or index entry isn't HEAD's. It refuses what a copy and a restore can't carry:
        a merge or rebase under way, a submodule, and a folder and a file in each other's place"""
        private = Path(self._git.run("rev-parse", "--absolute-git-dir").strip())
        if under_way := [name for name in UNDER_WAY if (private / name).exists()]:
            raise ShipmillError(f"git has a merge, rebase, or pick under way there ({under_way[0]})")
        diff = ("diff", "--name-only", "-z", "--no-renames", "--no-ext-diff")
        found = self._git.run_bytes(*diff, "HEAD") + self._git.run_bytes(*diff, "--cached", "HEAD")
        names = sorted({os.fsdecode(name) for name in found.split(b"\0") if name})
        for name in names:
            path = self.root / name
            above = [self.root / parent for parent in Path(name).parents if parent != Path()]
            if _folder(path) or any(os.path.lexists(p) and not _folder(p) for p in above):
                raise ShipmillError(f"{name} is a submodule, or a folder and a file are in each other's place")
        return names

    def _save(self, names: Sequence[str], folder: Path) -> None:
        """Write the copy, and check it against the checkout; it changes nothing outside the folder"""
        head = self._git.run("rev-parse", "HEAD^{tree}").strip()
        staged = self._git.run("write-tree").strip()  # git refuses an unmerged index
        index = self.root / self._git.run("rev-parse", "--git-path", "index").strip()
        with tempfile.TemporaryDirectory() as scratch:
            shutil.copyfile(index, Path(scratch) / "index")
            self._beside(scratch).run("add", "-u", "--", ":/")
            files = self._beside(scratch).run("write-tree").strip()
        for name in names:
            source, copy = self.root / name, folder / "files" / name
            if os.path.lexists(source):
                copy.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(source, copy, follow_symlinks=False)
        if files != head:
            self._patch(head, files, folder / "changes.patch")
        if staged not in (head, files):
            self._patch(head, staged, folder / "staged.patch")
        for name in names:
            if _content(self.root / name) != _content(folder / "files" / name):
                raise ShipmillError(f"{name} changed while it was copied")

    def _patch(self, head: str, tree: str, path: Path) -> None:
        """head to tree as a patch at path, which applied to head gives tree again"""
        form = ("--binary", "--full-index", "--no-renames", "--no-ext-diff", "--no-textconv")
        path.write_bytes(self._git.run_bytes("diff-tree", "-r", "-p", *form, head, tree))
        with tempfile.TemporaryDirectory() as scratch:
            git = self._beside(scratch)
            git.run("read-tree", head)
            git.run("apply", "--cached", "--whitespace=nowarn", "-", stdin=path.read_bytes())
            if git.run("write-tree").strip() != tree:
                raise ShipmillError(f"{path.name} doesn't give the changes back")

    def _beside(self, scratch: str) -> Git:
        """git on the checkout with an index of its own, so the checkout's stays as it is"""
        git = Git(self.root)
        git.env = {"GIT_INDEX_FILE": str(Path(scratch) / "index")}
        return git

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


def _folder(path: Path) -> bool:
    return path.is_dir() and not path.is_symlink()


def _content(path: Path) -> bytes | None:
    """A file's bytes, a symlink's target, None for no file"""
    if path.is_symlink():
        return os.fsencode(path.readlink())
    return path.read_bytes() if path.exists() else None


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
    without its target, and rmtree never follows one; a folder holding a .git at any depth, a
    session's worktree, stays with all it holds for the prune (D-127), and so do the folders
    above it (#3836). An entry that can't be read or removed fails the tick with its path,
    recorded as any failed tick is (S-048-9)"""
    folder = root / "tmp"
    if folder.is_symlink() or not folder.is_dir():
        return
    repositories = _repositories(folder)
    if folder not in repositories:
        _empty(folder, repositories, {above for kept in repositories for above in kept.parents})


def _repositories(folder: Path) -> set[Path]:
    """Each folder from this one down that holds a .git, a file, a folder, or a link, not looking inside one.
    One that can't be read may hold one, so it is refused before anything is removed"""

    def unread(exc: OSError) -> None:
        raise ShipmillError(
            f"{exc.filename} can't be read before a headless launch ({exc}); no session starts",
            f"remove {exc.filename} by hand, or make it readable",
        ) from exc

    found = set()
    for at, folders, files in os.walk(folder, onerror=unread):  # it follows no symlink
        if ".git" in folders or ".git" in files:
            found.add(Path(at))
            folders.clear()
    return found


def _empty(folder: Path, kept: set[Path], above: set[Path]) -> None:
    """Remove what folder holds, but for the kept folders and those above one"""
    for entry in folder.iterdir():
        if entry in kept:
            continue
        if entry in above:
            _empty(entry, kept, above)
            continue
        try:
            if entry.is_symlink() or not entry.is_dir():
                entry.unlink()
            else:
                shutil.rmtree(entry)
        except OSError as exc:
            raise ShipmillError(
                f"{entry} can't be removed before a headless launch ({exc}); no session starts",
                f"remove {entry} by hand, or make it writable",
            ) from exc
