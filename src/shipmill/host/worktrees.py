"""Git and Claude Code on a repository's worktrees: `domain.gate.worktrees`' and `domain.gate.host`'s
protocols over git, `claude agents --json` and Claude Code's session files, and the worktrees a session
left unpushed (S-157-4).

Reading changes nothing but the fetched `origin/<default>` and the objects of a merged pull request's
`refs/pull/<N>/head`, fetched without a ref (#1207)"""

import datetime as dt
import json
import subprocess
import uuid
from collections.abc import Callable, Collection, Mapping, Sequence
from pathlib import Path
from typing import Any

from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.gate_records import Unpushed
from shipmill.domain.gate.worktrees import (
    NO_IDS,
    SESSION_TREES,
    EndedPull,
    LiveSession,
    ParentSession,
    PatchIds,
    PlacedTree,
    Worktree,
    tree_session,
)
from shipmill.host.git import REMOTE, Git
from shipmill.host.session_tree import GitSessionTree

WINDOW = 500  # non-merge commits of origin/<default> searched for a patch id, as `script landed`'s --depth
EXCLUDE = "CHANGELOG.md"  # its conflicts are often resolved by hand, so a second patch id leaves it out
LOOSE = ("--", ":(top)", f":(top,exclude){EXCLUDE}")  # from the top, as --repo may name a subdirectory
DIFF = ("--no-color", "--no-ext-diff")
HEADS = "refs/heads/"
AGENT_TREE = "agent-"  # Claude Code's isolated subagent worktree's name, before the agent's id


# -- git worktree list ------------------------------------------------------------------------


def listed(git: Git) -> list[Worktree]:
    """Every worktree of git's repository, the main checkout first"""
    return parse_worktrees(git.run("worktree", "list", "--porcelain", "-z"))


def parse_worktrees(text: str) -> list[Worktree]:
    """`git worktree list --porcelain -z`: attributes end in NUL, and an empty one ends a record"""
    records: list[list[str]] = [[]]
    for attr in text.split("\0"):
        if attr:
            records[-1].append(attr)
        elif records[-1]:
            records.append([])
    found = [_worktree(r) for r in records if r]
    if not found:
        raise ShipmillError("git worktree list printed no worktree")
    return found


def _worktree(attrs: Sequence[str]) -> Worktree:
    first, *rest = attrs
    key, _, path = first.partition(" ")
    if key != "worktree" or not path:
        raise ShipmillError(f"git worktree list printed {first!r} where a record starts with `worktree <path>`")
    head: str | None = None
    branch: str | None = None
    bare = detached = prunable = False
    locked: str | None = None
    for attr in rest:
        key, _, value = attr.partition(" ")
        if key == "HEAD":
            head = value
        elif key == "branch" and value.startswith(HEADS):
            branch = value[len(HEADS) :]
        elif key == "detached":
            detached = True
        elif key == "bare":
            bare = True
        elif key == "locked":
            locked = value
        elif key == "prunable":
            prunable = True
        else:
            raise ShipmillError(f"git worktree list printed {attr!r} for {path}, which shipmill doesn't know")
    if [branch is not None, detached, bare].count(True) != 1 or (head is None) != bare:
        raise ShipmillError(f"git worktree list printed {list(attrs)!r}: not one of bare, detached, or on a branch")
    return Worktree(Path(path), head, branch, bare, locked, prunable)


def created_times(git: Git) -> dict[Path, dt.datetime]:
    """Each linked worktree's creation, by its resolved path: the modification time of the
    commondir file git writes once into <git-common-dir>/worktrees/<id>/"""
    common = Path(git.run("rev-parse", "--path-format=absolute", "--git-common-dir").strip())
    admin = common / "worktrees"
    found: dict[Path, dt.datetime] = {}
    if not admin.is_dir():
        return found
    for entry in sorted(admin.iterdir()):
        gitdir, commondir = entry / "gitdir", entry / "commondir"
        if not gitdir.is_file() or not commondir.is_file():
            continue
        dotgit = Path(gitdir.read_text(encoding="utf-8").strip())
        where = (dotgit if dotgit.is_absolute() else entry / dotgit).resolve().parent
        found[where] = dt.datetime.fromtimestamp(commondir.stat().st_mtime, dt.UTC)
    return found


# -- claude agents --json ----------------------------------------------------------------------


def parse_live_sessions(text: str) -> list[LiveSession]:
    """Every session's cwd from `claude agents --json`; anything but an array of rows with a
    string cwd is refused, since a session missed could lose its work"""
    try:
        rows = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ShipmillError(f"claude agents --json printed no JSON: {exc}") from None
    if not isinstance(rows, list):
        raise ShipmillError(f"claude agents --json printed a {type(rows).__name__}, not a JSON array")
    sessions = []
    for row in rows:
        if not isinstance(row, dict) or not isinstance(row.get("cwd"), str) or not row["cwd"]:
            raise ShipmillError(f"claude agents --json printed a row without a string cwd: {str(row)[:200]}")
        sessions.append(LiveSession(_session_name(row), Path(row["cwd"])))
    return sessions


def _session_id(text: str) -> bool:
    """Whether text is a session id as Claude Code writes one, a UUID in its canonical form"""
    try:
        return str(uuid.UUID(text)) == text
    except ValueError:
        return False


def _running(folder: Path) -> frozenset[str] | None:
    """The `sessionId` of each `<pid>.json` in Claude Code's sessions folder; None when the folder is
    missing or any file in it isn't an object with a string `sessionId`, since the one unread could be
    the parent"""
    if not folder.is_dir():
        return None
    found = set()
    for path in folder.glob("*.json"):
        try:
            row = json.loads(path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            continue  # its session ended while the folder was read
        except ValueError:  # undecodable text, broken JSON, or an integer past Python's digit limit
            return None
        if not isinstance(row, dict) or not isinstance(row.get("sessionId"), str):
            return None
        found.add(row["sessionId"])
    return frozenset(found)


def _session_name(row: dict[str, Any]) -> str:
    for key in ("name", "id", "sessionId", "pid"):
        value = row.get(key)
        if isinstance(value, (str, int)) and not isinstance(value, bool) and str(value):
            return str(value)
    return "(unnamed)"


class ClaudeSessions:
    """`claude agents --json`, without --cwd, which would list background sessions only; and the
    session that started a subagent, from Claude Code's files under home (#3768), the real home
    when None"""

    def __init__(self, root: Path, claude: str = "claude", home: Path | None = None) -> None:
        self.root = root
        self.claude = claude
        self.home = home

    def parent(self, tree: Path) -> ParentSession:
        """A subagent's worktree is `.claude/worktrees/agent-<id>`; Claude Code keeps its transcript
        as `~/.claude/projects/<folder>/<parent session id>/subagents/agent-<id>.jsonl`, and a running
        session as `~/.claude/sessions/<pid>.json` with its `sessionId`. That layout is no public
        contract, so anything else (no such transcript, two parents, a file shipmill can't read) is
        UNKNOWN, never an error"""
        agent = tree.name.removeprefix(AGENT_TREE)
        if agent == tree.name or not (agent.isascii() and agent.isalnum()):  # no glob character reaches glob
            return ParentSession.UNKNOWN
        if Path(tree.parent.parent.name, tree.parent.name) != SESSION_TREES:
            return ParentSession.UNKNOWN
        try:
            claude = (self.home if self.home is not None else Path.home()) / ".claude"
            transcripts = (claude / "projects").glob(f"*/*/subagents/{AGENT_TREE}{agent}.jsonl")
            parents = {path.parent.parent.name for path in transcripts}
            running = _running(claude / "sessions")
        except OSError, RuntimeError:
            return ParentSession.UNKNOWN
        if len(parents) != 1 or running is None:
            return ParentSession.UNKNOWN
        (session,) = parents
        if not _session_id(session):
            return ParentSession.UNKNOWN
        return ParentSession.RUNNING if session in running else ParentSession.EXITED

    def live(self) -> list[LiveSession]:
        cmd = [self.claude, "agents", "--json"]
        try:
            proc = subprocess.run(cmd, cwd=self.root, capture_output=True, text=True, check=False)
        except FileNotFoundError:
            raise ShipmillError(
                f"{self.claude} is not on PATH: shipmill worktrees needs `claude agents --json` to see live sessions"
            ) from None
        if proc.returncode != 0:
            err = (proc.stderr or proc.stdout).strip()[:500]
            raise ShipmillError(f"claude agents --json failed with exit {proc.returncode}: {err}")
        return parse_live_sessions(proc.stdout)


# -- what judging reads -----------------------------------------------------------------------


def verbatim_patch_ids(git: Git) -> bool:
    """Whether this git hashes a patch with its whitespace kept: `git patch-id --verbatim`, git
    2.40 or later, run on an empty patch. An older git refuses the option, and then no commit
    is matched by patch id at all (#1213)"""
    return git.ok("patch-id", "--verbatim", stdin=b"")


class GitTreeReads:
    """`domain.gate.worktrees.TreeReads` over git. verbatim says whether git can hash a patch with
    its whitespace kept; None asks this git"""

    def __init__(self, git: Git, *, verbatim: bool | None = None) -> None:
        self._git = git
        self._verbatim = verbatim
        self._onto = ""
        self._window: PatchIds | None = None
        self._pulls: dict[int, PatchIds] = {}

    def landing(self) -> str:
        branch = self._git.landing_branch()
        self._onto = f"refs/remotes/{REMOTE}/{branch}"
        self._git.run("fetch", "-q", REMOTE, f"+{HEADS}{branch}:{self._onto}")
        return branch

    def placed(self) -> list[PlacedTree]:
        trees = listed(self._git)
        created = created_times(self._git)
        places = [tree.path.resolve() for tree in trees]
        return [
            PlacedTree(tree, place, place.is_dir(), created.get(place))
            for tree, place in zip(trees, places, strict=True)
        ]

    def current(self) -> Path:
        return Path(self._git.run("rev-parse", "--show-toplevel").strip()).resolve()

    def follow(self, path: Path) -> Path:
        return path.resolve()

    def upstreams(self) -> dict[str, str]:
        fields = "--format=%(refname:short)%00%(upstream:remotename)%00%(upstream:remoteref)"
        found = {}
        for line in self._git.run("for-each-ref", fields, HEADS).splitlines():
            name, remote, ref = line.split("\0")
            if remote == REMOTE and ref.startswith(HEADS):
                found[name] = ref[len(HEADS) :]
        return found

    def changed(self, place: Path) -> bool:
        return bool(Git(place).run("status", "--porcelain", "--untracked-files=all").strip())

    def on_landing(self, branch: str) -> bool:
        return self._git.ok("merge-base", "--is-ancestor", f"{HEADS}{branch}", self._onto)

    def holds(self, commit: str) -> bool:
        return self._git.ok("merge-base", "--is-ancestor", commit, self._onto)

    def ahead(self, branch: str, *, merges: bool = False, but: Sequence[str] = ()) -> list[str]:
        # rev-list leaves out every commit onto holds, so ancestry needs no check of its own
        kinds = () if merges else ("--no-merges",)
        return self._git.run("rev-list", *kinds, f"{HEADS}{branch}", "--not", self._onto, *but).split()

    def patch_id(self, commit: str, *, loose: bool) -> str | None:
        return self._one("show", *DIFF, commit, *(LOOSE if loose else ()))

    def whole_patch_id(self, branch: str, *, loose: bool) -> str | None:
        tip = f"{HEADS}{branch}"
        if not self._git.ok("merge-base", self._onto, tip):
            return None
        base = self._git.run("merge-base", self._onto, tip).strip()
        return self._one("diff", *DIFF, base, tip, *(LOOSE if loose else ()))

    def window(self) -> PatchIds:
        """Of the newest WINDOW non-merge commits"""
        if self._window is None:
            self._window = self._both("log", "-p", *DIFF, "--no-merges", f"-n{WINDOW}", self._onto)
        return self._window

    def pull_ids(self, pull: EndedPull) -> PatchIds:
        """The pull request's `refs/pull/<N>/head` is fetched once, for its objects only: no ref and
        no FETCH_HEAD is written. A fetch that fails, or a commit it didn't bring, gives no id, so
        the worktree's commits it would have matched stay unlanded"""
        if pull.number not in self._pulls:
            self._pulls[pull.number] = self._read_pull(pull)
        return self._pulls[pull.number]

    def _read_pull(self, pull: EndedPull) -> PatchIds:
        if not pull.commits or not self._keeps_whitespace():
            return NO_IDS
        ref = f"refs/pull/{pull.number}/head"
        if not self._git.ok("fetch", "-q", "--no-write-fetch-head", "--no-tags", REMOTE, ref):
            return NO_IDS
        present = [c for c in sorted(pull.commits) if self._git.ok("cat-file", "-e", f"{c}^{{commit}}")]
        if not present:
            return NO_IDS
        own = self._git.run("rev-list", "--no-walk", "--no-merges", *present).split()
        # one git show of all of them: patch-id reads each commit's patch on its own
        return self._both("show", *DIFF, *own) if own else NO_IDS

    def _keeps_whitespace(self) -> bool:
        if self._verbatim is None:
            self._verbatim = verbatim_patch_ids(self._git)
        return self._verbatim

    def _ids(self, *shown: str) -> list[str]:
        """The patch ids of what a git command prints"""
        if not self._keeps_whitespace():
            return []
        out = self._git.run("patch-id", "--verbatim", stdin=self._git.run_bytes(*shown))
        return [line.split()[0] for line in out.splitlines() if line.strip()]

    def _one(self, *shown: str) -> str | None:
        return next(iter(self._ids(*shown)), None)

    def _both(self, *shown: str) -> PatchIds:
        return frozenset(self._ids(*shown)), frozenset(self._ids(*shown, *LOOSE))


# -- adding and removing ----------------------------------------------------------------------


class GitWorktrees:
    """`domain.gate.host.Worktrees` over git, from the checkout git is in"""

    def __init__(self, git: Git) -> None:
        self._git = git

    @property
    def root(self) -> Path:
        return self._git.root

    @property
    def _folder(self) -> Path:
        return self.root.absolute() / SESSION_TREES

    def landing_branch(self) -> str:
        return self._git.landing_branch()

    def any_session(self) -> bool:
        return self._folder.is_dir() and any(tree_session(path) is not None for path in self._folder.iterdir())

    def present(self) -> list[Path]:
        return [tree.path for tree in listed(self._git) if not tree.prunable and tree.path.is_dir()]

    def own(self, path: Path) -> bool:
        return path.parent.resolve() == self._folder.resolve()

    def session(self, path: Path, others: Collection[Path]) -> GitSessionTree:
        return GitSessionTree(self._git, path, others)

    def add(self, path: Path) -> None:
        self._git.run("worktree", "add", "--detach", str(path), self._git.sha())

    def remove(self, path: Path) -> None:
        self._git.run("worktree", "remove", str(path))

    def drop_branch(self, branch: str) -> None:
        self._git.run("branch", "-D", branch)


# -- what a session left ----------------------------------------------------------------------

type CreatedTimes = Callable[[Git], Mapping[Path, dt.datetime]]
"""Each linked worktree's creation, by its resolved path"""


def unpushed(
    git: Git, launched: dt.datetime, ended: dt.datetime, created: CreatedTimes = created_times
) -> list[Unpushed]:
    """S-157-4: each linked worktree of git's repository created between launched and ended, both
    included, whose branch holds commits no origin branch holds (no upstream, or ahead of it), in
    git's order. The main checkout, a detached or bare one, one git keeps no creation record for,
    one created outside the window, and one whose every commit is on origin are left out. It reads
    git alone, fetches nothing, and changes nothing"""
    trees = listed(git)
    made = created(git)
    main = trees[0].path.resolve()
    found = []
    for tree in trees[1:]:
        path = tree.path.resolve()
        when = made.get(path)
        if tree.branch is None or tree.head is None or when is None or not launched <= when <= ended:
            continue
        tip = f"{HEADS}{tree.branch}"
        ahead = int(git.run("rev-list", "--count", tip, "--not", f"--remotes={REMOTE}").strip())
        if ahead:
            found.append(Unpushed(str(path.relative_to(main, walk_up=True)), tree.branch, tree.head, ahead))
    return found
