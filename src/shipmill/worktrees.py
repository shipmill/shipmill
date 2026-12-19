"""Which worktrees of a repository provably landed, and why the others stay (spec S-002).

Each worktree gets one verdict, REMOVABLE or KEPT; a KEPT one carries the first check it
failed, in the spec's order. Judging reads git, `claude agents --json`, one `gh pr list`, and
one GraphQL read of the merged and closed unmerged pull requests from the worktrees' branches
and the numbers in their names, and changes nothing but the fetched `origin/<default>`, where
default is the config's `branch`, else origin/HEAD (#694), and the objects of a merged pull
request's `refs/pull/<N>/head`, fetched without a ref (#1207). Pruning removes the REMOVABLE
ones of that same judgement, each with the local branch it held, and nothing else; a
REMOVABLE one whose pull request merged or closed unmerged though not every commit is proven
landed loses its directory and keeps its branch (#1926, #2062, D-127).

Spec 157 (S-157-4): `unpushed` reads the worktrees a session created between its launch and its
end whose branch holds commits not on origin, for the gate's record of a session the usage limit
ended; it reads git alone and changes nothing.
"""

import dataclasses
import datetime as dt
import enum
import json
import os
import re
import subprocess
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

from shipmill.errors import ReleaseError
from shipmill.github import GitHub, MergedPull, PullRequest
from shipmill.gitrepo import REMOTE, Git

FLOOR = dt.timedelta(hours=24)  # a younger worktree may belong to a session that hasn't committed yet
WINDOW = 500  # non-merge commits of origin/<default> searched for a patch id, as landed.py's --depth
EXCLUDE = "CHANGELOG.md"  # its conflicts are often resolved by hand, so a second patch id leaves it out
LOOSE = ("--", ":(top)", f":(top,exclude){EXCLUDE}")  # from the top, as --repo may name a subdirectory
DIFF = ("--no-color", "--no-ext-diff")
HEADS = "refs/heads/"
# github-pr-triage's local branches for pull request #N, which have no upstream (#1207); at
# most 9 digits, as GitHub refuses the whole read for a number GraphQL's Int can't hold
_N = "[1-9][0-9]{0,8}"
# since #2875 a branch carries the first 8 characters of its session's id, `land-<N>-<session8>`,
# so no two sessions fetch into one; the old names still read, for worktrees left before it
NUMBERED = re.compile(rf"review-(?P<review>{_N})(?:-.+)?|push-(?P<push>{_N})|land-(?P<land>{_N})(?:-[0-9a-f]{{8}})?")
PatchIds = tuple[frozenset[str], frozenset[str]]  # exact, and without CHANGELOG.md
NO_IDS: PatchIds = (frozenset(), frozenset())


def pull_number(branch: str) -> int | None:
    """The pull request a local branch named `review-<N>`, `review-<N>-<suffix>`, `push-<N>`,
    `land-<N>`, or `land-<N>-<session8>` is for; None for any other name"""
    found = NUMBERED.fullmatch(branch)
    if found is None:
        return None
    return int(next(n for n in found.groups() if n is not None))


class Verdict(enum.StrEnum):
    REMOVABLE = "REMOVABLE"
    KEPT = "KEPT"
    REMOVED = "REMOVED"  # a REMOVABLE worktree --prune removed, with its branch
    WOULD_REMOVE = "WOULD_REMOVE"  # a REMOVABLE worktree --prune --dry-run would remove


@dataclass(frozen=True, slots=True)
class Worktree:
    """One record of `git worktree list --porcelain -z`"""

    path: Path
    head: str | None  # None for a bare repository
    branch: str | None  # without refs/heads/; None when detached or bare
    bare: bool = False
    locked: str | None = None  # git's lock reason, "" when it gave none; None when not locked
    prunable: bool = False


@dataclass(frozen=True, slots=True)
class LiveSession:
    """A Claude Code session `claude agents --json` lists"""

    name: str
    cwd: Path


@dataclass(frozen=True, slots=True)
class Judged:
    """A worktree and its verdict; reason is None for a REMOVABLE one, except one whose branch
    the prune keeps (keeps_branch), whose reason names that branch and its commits not proven
    landed"""

    worktree: Worktree
    path: str  # relative to the main checkout
    created: dt.datetime | None  # None for the main checkout, which git keeps no creation record for
    age_hours: int | None
    verdict: Verdict
    reason: str | None
    keeps_branch: bool = False  # its pull request merged or closed, but not every commit is proven landed (#1926)

    @property
    def age(self) -> str:
        if self.age_hours is None:
            return "-"
        return f"{self.age_hours}h" if self.age_hours < 48 else f"{self.age_hours // 24}d"

    def record(self) -> dict[str, object]:
        return {
            "path": self.path,
            "branch": self.worktree.branch,
            "head": self.worktree.head,
            "verdict": self.verdict.value,
            "reason": self.reason,
            "created": None if self.created is None else self.created.isoformat(timespec="seconds"),
            "age_hours": self.age_hours,
        }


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
        raise ReleaseError("git worktree list printed no worktree")
    return found


def _worktree(attrs: Sequence[str]) -> Worktree:
    first, *rest = attrs
    key, _, path = first.partition(" ")
    if key != "worktree" or not path:
        raise ReleaseError(f"git worktree list printed {first!r} where a record starts with `worktree <path>`")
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
            raise ReleaseError(f"git worktree list printed {attr!r} for {path}, which shipmill doesn't know")
    if [branch is not None, detached, bare].count(True) != 1 or (head is None) != bare:
        raise ReleaseError(f"git worktree list printed {list(attrs)!r}: not one of bare, detached, or on a branch")
    return Worktree(Path(path), head, branch, bare, locked, prunable)


def parse_live_sessions(text: str) -> list[LiveSession]:
    """Every session's cwd from `claude agents --json`; anything but an array of rows with a
    string cwd is refused, since a session missed could lose its work"""
    try:
        rows = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ReleaseError(f"claude agents --json printed no JSON: {exc}") from None
    if not isinstance(rows, list):
        raise ReleaseError(f"claude agents --json printed a {type(rows).__name__}, not a JSON array")
    sessions = []
    for row in rows:
        if not isinstance(row, dict) or not isinstance(row.get("cwd"), str) or not row["cwd"]:
            raise ReleaseError(f"claude agents --json printed a row without a string cwd: {str(row)[:200]}")
        sessions.append(LiveSession(_session_name(row), Path(row["cwd"])))
    return sessions


def _session_name(row: dict[str, Any]) -> str:
    for key in ("name", "id", "sessionId", "pid"):
        value = row.get(key)
        if isinstance(value, (str, int)) and not isinstance(value, bool) and str(value):
            return str(value)
    return "(unnamed)"


class Sessions(Protocol):
    def live(self) -> list[LiveSession]:
        """Every active Claude Code session on this machine, interactive and background"""
        ...


class ClaudeSessions:
    """`claude agents --json`, without --cwd, which would list background sessions only"""

    def __init__(self, root: Path, claude: str = "claude") -> None:
        self.root = root
        self.claude = claude

    def live(self) -> list[LiveSession]:
        cmd = [self.claude, "agents", "--json"]
        try:
            proc = subprocess.run(cmd, cwd=self.root, capture_output=True, text=True, check=False)
        except FileNotFoundError:
            raise ReleaseError(
                f"{self.claude} is not on PATH: shipmill worktrees needs `claude agents --json` to see live sessions"
            ) from None
        if proc.returncode != 0:
            err = (proc.stderr or proc.stdout).strip()[:500]
            raise ReleaseError(f"claude agents --json failed with exit {proc.returncode}: {err}")
        return parse_live_sessions(proc.stdout)


def verbatim_patch_ids(git: Git) -> bool:
    """Whether this git hashes a patch with its whitespace kept: `git patch-id --verbatim`, git
    2.40 or later, run on an empty patch. An older git refuses the option, and then no commit
    is matched by patch id at all (#1213)"""
    return git.ok("patch-id", "--verbatim", stdin=b"")


class Landing:
    """Did a branch land on origin/<default>? landed.py's rules (ancestry, patch id, patch id
    without CHANGELOG.md) per commit, then the whole branch diff as one squashed commit. A patch
    id keeps whitespace (`--verbatim`), as a re-indented line can change what the code means;
    without verbatim (a git older than 2.40) no patch id is computed, so only ancestry and the
    merged heads can prove a commit landed (#1213)"""

    def __init__(self, git: Git, onto: str, verbatim: bool) -> None:
        self.git = git
        self.onto = onto
        self.verbatim = verbatim
        self._window: PatchIds | None = None
        self._pulls: dict[int, PatchIds] = {}

    def _ids(self, patch: bytes) -> list[str]:
        if not self.verbatim:
            return []
        out = self.git.run("patch-id", "--verbatim", stdin=patch)
        return [line.split()[0] for line in out.splitlines() if line.strip()]

    def _one(self, patch: bytes) -> str | None:
        ids = self._ids(patch)
        return ids[0] if ids else None

    def window(self) -> PatchIds:
        """The patch ids of the newest WINDOW non-merge commits of onto: exact, and without CHANGELOG.md"""
        if self._window is None and not self.verbatim:
            self._window = NO_IDS
        if self._window is None:
            log = ("log", "-p", *DIFF, "--no-merges", f"-n{WINDOW}", self.onto)
            exact = frozenset(self._ids(self.git.run_bytes(*log)))
            loose = frozenset(self._ids(self.git.run_bytes(*log, *LOOSE)))
            self._window = (exact, loose)
        return self._window

    def pull_ids(self, pulls: Iterable[MergedPull]) -> PatchIds:
        """The patch ids of the merged pull requests' own non-merge commits, exact and without
        CHANGELOG.md (#1207). Each pull request's `refs/pull/<N>/head` is fetched once, for its
        objects only: no ref and no FETCH_HEAD is written. A fetch that fails, or a commit it
        didn't bring, gives no id, so the worktree's commits it would have matched stay unlanded"""
        exact: set[str] = set()
        loose: set[str] = set()
        for pull in pulls:
            if pull.number not in self._pulls:
                self._pulls[pull.number] = self._read_pull(pull)
            exact |= self._pulls[pull.number][0]
            loose |= self._pulls[pull.number][1]
        return frozenset(exact), frozenset(loose)

    def _read_pull(self, pull: MergedPull) -> PatchIds:
        if not pull.commits or not self.verbatim:
            return NO_IDS
        ref = f"refs/pull/{pull.number}/head"
        if not self.git.ok("fetch", "-q", "--no-write-fetch-head", "--no-tags", REMOTE, ref):
            return NO_IDS
        present = [c for c in sorted(pull.commits) if self.git.ok("cat-file", "-e", f"{c}^{{commit}}")]
        if not present:
            return NO_IDS
        own = self.git.run("rev-list", "--no-walk", "--no-merges", *present).split()
        if not own:
            return NO_IDS
        # one git show of all of them: patch-id reads each commit's patch on its own
        exact = frozenset(self._ids(self.git.run_bytes("show", *DIFF, *own)))
        loose = frozenset(self._ids(self.git.run_bytes("show", *DIFF, *own, *LOOSE)))
        return exact, loose

    def _matches(self, exact_patch: bytes, loose_patch: bytes, pulls: PatchIds = NO_IDS) -> bool:
        """A commit without its CHANGELOG.md changes has no loose id when it changes only CHANGELOG.md"""
        exact, loose = self.window()
        pid = self._one(exact_patch)
        if pid is not None and (pid in exact or pid in pulls[0]):
            return True
        loose_id = self._one(loose_patch)
        return loose_id is not None and (loose_id in loose or loose_id in pulls[1])

    def unlanded(self, branch: str, merged_heads: frozenset[str] = frozenset(), pulls: PatchIds = NO_IDS) -> list[str]:
        """The branch's commits not on onto, newest first; none when its whole diff landed as one
        commit. merged_heads are the commits that were, at some point, the head of a merged pull
        request from this branch: a commit of the branch that is one of them landed with it, and so
        did every commit before it, so only the commits after the newest such one can count. pulls
        are the patch ids of those pull requests' commits: a commit whose patch id is one of them,
        each commit compared on its own, landed with them (#1207)"""
        tip = f"{HEADS}{branch}"
        commits = self.git.run("rev-list", "--no-merges", f"{self.onto}..{tip}").split()
        # rev-list leaves out every commit onto holds, so ancestry needs no check of its own
        missing = [
            c
            for c in commits
            if not self._matches(
                self.git.run_bytes("show", *DIFF, c), self.git.run_bytes("show", *DIFF, c, *LOOSE), pulls
            )
        ]
        if not missing or self._squashed(tip):
            return []
        if merged_heads:
            held = [c for c in self.git.run("rev-list", f"{self.onto}..{tip}").split() if c in merged_heads]
            if held:
                after = set(self.git.run("rev-list", "--no-merges", tip, "--not", self.onto, *held).split())
                missing = [c for c in missing if c in after]
        return missing

    def _squashed(self, tip: str) -> bool:
        if not self.git.ok("merge-base", self.onto, tip):
            return False
        base = self.git.run("merge-base", self.onto, tip).strip()
        return self._matches(
            self.git.run_bytes("diff", *DIFF, base, tip), self.git.run_bytes("diff", *DIFF, base, tip, *LOOSE)
        )


def created_times(common: Path) -> dict[Path, dt.datetime]:
    """Each linked worktree's creation, by its resolved path: the modification time of the
    commondir file git writes once into <git-common-dir>/worktrees/<id>/"""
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


def upstreams(git: Git) -> dict[str, str]:
    """Each local branch's upstream branch name on origin, for the branches that have one"""
    out = git.run("for-each-ref", "--format=%(refname:short)%00%(upstream:remotename)%00%(upstream:remoteref)", HEADS)
    found = {}
    for line in out.splitlines():
        name, remote, ref = line.split("\0")
        if remote == REMOTE and ref.startswith(HEADS):
            found[name] = ref[len(HEADS) :]
    return found


UNPUSHED_KEYS = ("path", "branch", "head", "ahead")


@dataclass(frozen=True, slots=True)
class Unpushed:
    """S-157-4: a worktree whose branch holds commits not on origin, as sessions.jsonl's unpushed
    keeps it: its path relative to the main checkout, its branch, its head (the full SHA), and
    ahead, how many of its commits no origin branch holds"""

    path: str
    branch: str
    head: str
    ahead: int

    def __post_init__(self) -> None:
        if not all(isinstance(v, str) and v for v in (self.path, self.branch, self.head)):
            raise ValueError("an unpushed worktree's path, branch, and head must be non-empty strings")
        if re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}", self.head) is None:
            raise ValueError(f"an unpushed worktree's head must be a full commit SHA, got {self.head!r}")
        if isinstance(self.ahead, bool) or not isinstance(self.ahead, int) or self.ahead < 1:
            raise ValueError(f"an unpushed worktree's ahead must be a whole number, 1 or more, got {self.ahead!r}")

    def record(self) -> dict[str, object]:
        return {"path": self.path, "branch": self.branch, "head": self.head, "ahead": self.ahead}

    @classmethod
    def of(cls, data: object) -> Unpushed:
        if not isinstance(data, dict) or set(data) != set(UNPUSHED_KEYS):
            raise ValueError(f"an unpushed worktree has exactly {', '.join(UNPUSHED_KEYS)}")
        return cls(data["path"], data["branch"], data["head"], data["ahead"])

    def line(self) -> str:
        """S-157-5: `<branch> @ <sha7> (<n> commits)`"""
        return f"{self.branch} @ {self.head[:7]} ({self.ahead} commits)"

    def names(self, number: int) -> bool:
        """S-157-6: whether the branch names item number as a whole number, `#<n>` or `<n>` between
        the branch's separators (`-`, `/`, `_`, `.`) or its ends: `feat/2882-x` names 2882, never 28"""
        return re.search(rf"(?:^|[#/_.\-]){number}(?:$|[/_.\-])", self.branch) is not None


CreatedTimes = Callable[[Path], Mapping[Path, dt.datetime]]  # the git common dir -> each linked worktree's creation


def unpushed(
    git: Git, launched: dt.datetime, ended: dt.datetime, created: CreatedTimes = created_times
) -> list[Unpushed]:
    """S-157-4: each linked worktree of git's repository created between launched and ended, both
    included, whose branch holds commits no origin branch holds (no upstream, or ahead of it), in
    git's order. The main checkout, a detached or bare one, one git keeps no creation record for,
    one created outside the window, and one whose every commit is on origin are left out. It reads
    git alone, fetches nothing, and changes nothing"""
    trees = parse_worktrees(git.run("worktree", "list", "--porcelain", "-z"))
    common = Path(git.run("rev-parse", "--path-format=absolute", "--git-common-dir").strip())
    made = created(common)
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
            found.append(Unpushed(os.path.relpath(path, main), tree.branch, tree.head, ahead))
    return found


def shipmill_worktree(path: Path, others: Iterable[Path]) -> bool:
    """<W>/.claude/worktrees/<name> or <W>/tmp/wt-<name>, for W another worktree of the repository"""
    roots = set(others)
    parent = path.parent
    if parent.name == "worktrees" and parent.parent.name == ".claude" and parent.parent.parent in roots:
        return True
    named = path.name.startswith("wt-") and len(path.name) > len("wt-")
    return named and parent.name == "tmp" and parent.parent in roots


def _inside(cwd: Path, path: Path) -> bool:
    return cwd == path or path in cwd.parents


@dataclass(frozen=True, slots=True)
class _Context:
    default: str
    main: Path
    current: Path
    roots: tuple[Path, ...]
    live: tuple[LiveSession, ...]
    pulls: tuple[PullRequest, ...]
    upstream: dict[str, str]
    landing: Landing


def _local_reason(ctx: _Context, tree: Worktree, path: Path, age: dt.timedelta | None) -> str | None:
    """The first check the worktree fails that git and the live sessions answer, in the spec's
    order; None when it passes them all, and only then is GitHub asked whether it landed"""
    if path == ctx.main:
        return "main checkout"
    if path == ctx.current:
        return "current checkout"
    if not shipmill_worktree(path, (r for r in ctx.roots if r != path)):
        return "not a shipmill worktree"
    if tree.prunable or not path.is_dir():
        return "directory missing"
    if tree.locked is not None:
        return f"locked: {tree.locked}" if tree.locked else "locked"
    if tree.branch is None:
        return "detached HEAD"
    if tree.branch == ctx.default:
        return "holds the default branch"
    if age is None:
        raise ReleaseError(f"git keeps no creation record for {path} under its common dir")
    if age < FLOOR:
        return f"created {_hours(age)}h ago"
    for session in ctx.live:
        if _inside(session.cwd, path):
            return f"live session {session.name}"
    for other in ctx.roots:
        if path in other.parents:  # git status here can't see it, and git worktree remove deletes it
            return f"holds worktree {os.path.relpath(other, ctx.main)}"
    if Git(path).run("status", "--porcelain", "--untracked-files=all").strip():
        return "uncommitted changes"
    return None


@dataclass(frozen=True, slots=True)
class _Landed:
    """The spec's last checks' answer: KEPT with its reason, or REMOVABLE, with a note when
    the prune keeps its branch"""

    reason: str | None
    removable: bool
    keeps_branch: bool = False


def _landed_reason(ctx: _Context, tree: Worktree, finished: Sequence[MergedPull]) -> _Landed:
    """The spec's last checks, for a worktree that passed the local ones: its commits landed,
    by git or by a merged pull request, and no open pull request has its branch. A worktree
    whose pull request merged or closed unmerged (found as D-91 finds it) is REMOVABLE even
    when some commits aren't proven landed, its branch then kept and its note naming them
    (#1926, #2062, D-127); a closed one proves no commit landed"""
    if tree.branch is None:
        raise ReleaseError(f"{tree.path} passed the local checks without a branch")
    names = {tree.branch, ctx.upstream.get(tree.branch, tree.branch)}
    number = pull_number(tree.branch)
    found = [pr for pr in finished if (pr.head in names or pr.number == number) and pr.base == ctx.default]
    landed = [pr for pr in found if pr.merged]
    merged_heads = frozenset[str]().union(*(pr.heads for pr in landed))
    unlanded = ctx.landing.unlanded(tree.branch, merged_heads)
    if unlanded and landed:  # only then are the pull requests' commits fetched and compared
        unlanded = ctx.landing.unlanded(tree.branch, merged_heads, ctx.landing.pull_ids(landed))
    if unlanded and not found:
        return _Landed(f"{len(unlanded)} commit(s) not landed", removable=False)
    for pr in ctx.pulls:
        if pr.head in names:
            return _Landed(f"open PR #{pr.number}", removable=False)
    if unlanded:
        named = ", ".join(c[:12] for c in unlanded)
        note = f"branch {tree.branch} kept: {len(unlanded)} commit(s) not proven landed ({named})"
        return _Landed(note, removable=True, keeps_branch=True)
    return _Landed(None, removable=True)


def _ahead(
    git: Git, trees: Iterable[Worktree], default: str, onto: str, upstream: dict[str, str]
) -> tuple[list[str], list[int]]:
    """The branch names, local and upstream, of the worktrees whose branch holds a commit onto
    doesn't, and the pull request numbers their names carry (pull_number): the only ones a
    merged pull request can prove landed. The default branch is never one, though a branch made
    from origin/<default> tracks it"""
    names = set()
    numbers = set()
    for tree in trees:
        if tree.branch is None or tree.branch == default:
            continue
        if not git.ok("merge-base", "--is-ancestor", f"{HEADS}{tree.branch}", onto):
            names.update({tree.branch, upstream.get(tree.branch, tree.branch)})
            number = pull_number(tree.branch)
            if number is not None:
                numbers.add(number)
    return sorted(names - {default}), sorted(numbers)


def _hours(age: dt.timedelta) -> int:
    return max(0, int(age.total_seconds() // 3600))


def judge(
    git: Git, github: GitHub, sessions: Sessions, now: dt.datetime, *, verbatim: bool | None = None
) -> list[Judged]:
    """Every worktree of the repository whose checkout git names, with its verdict, in git's
    order (the main checkout first). Reads the live sessions, the open pull requests, and the merged ones from
    the branches of the worktrees the local checks leave undecided before returning any
    verdict, so a failure of any judges nothing. Landing is measured against the branch
    releases land on: the config's `branch`, else origin/HEAD (#694). verbatim says whether
    git can hash a patch with its whitespace kept; None asks this git (verbatim_patch_ids)"""
    default = git.landing_branch()
    onto = f"refs/remotes/{REMOTE}/{default}"
    git.run("fetch", "-q", REMOTE, f"+{HEADS}{default}:{onto}")
    live = tuple(sessions.live())
    pulls = tuple(github.open_pull_requests())
    trees = parse_worktrees(git.run("worktree", "list", "--porcelain", "-z"))
    upstream = upstreams(git)
    resolved = [t.path.resolve() for t in trees]
    common = Path(git.run("rev-parse", "--path-format=absolute", "--git-common-dir").strip())
    created = created_times(common)
    main = resolved[0]
    ctx = _Context(
        default=default,
        main=main,
        current=Path(git.run("rev-parse", "--show-toplevel").strip()).resolve(),
        roots=tuple(resolved),
        live=tuple(LiveSession(s.name, s.cwd.resolve()) for s in live),
        pulls=pulls,
        upstream=upstream,
        landing=Landing(git, onto, verbatim_patch_ids(git) if verbatim is None else verbatim),
    )
    local = []
    for tree, path in zip(trees, resolved, strict=True):
        when = None if path == main else created.get(path)
        age = None if when is None else now - when
        local.append((tree, path, when, age, _local_reason(ctx, tree, path, age)))
    undecided = [tree for tree, _, _, _, reason in local if reason is None]
    finished = tuple(github.merged_pull_requests(*_ahead(git, undecided, default, onto, upstream)))
    judged = []
    for tree, path, when, age, found in local:
        last = _Landed(found, removable=False) if found is not None else _landed_reason(ctx, tree, finished)
        judged.append(
            Judged(
                worktree=tree,
                path=os.path.relpath(path, main),
                created=when,
                age_hours=None if age is None else _hours(age),
                verdict=Verdict.REMOVABLE if last.removable else Verdict.KEPT,
                reason=last.reason,
                keeps_branch=last.keeps_branch,
            )
        )
    return judged


COLUMNS = ("verdict", "path", "branch", "age", "reason")


def table(judged: Sequence[Judged], label: Callable[[Judged], str] = lambda j: j.verdict.value) -> str:
    """One row per worktree under a header; label names a row's verdict, so a prune can print REMOVED"""
    rows = [COLUMNS] + [(label(j), j.path, j.worktree.branch or "-", j.age, j.reason or "") for j in judged]
    widths = [max(len(r[i]) for r in rows) for i in range(len(COLUMNS) - 1)]
    lines = ["  ".join([*(c.ljust(w) for c, w in zip(r, widths, strict=False)), r[-1]]).rstrip() for r in rows]
    return "\n".join(lines) + "\n"


def report(judged: Sequence[Judged]) -> dict[str, list[dict[str, object]]]:
    return {"worktrees": [j.record() for j in judged]}


def prune(git: Git, judged: Sequence[Judged], dry_run: bool) -> list[Judged]:
    """Remove each REMOVABLE worktree of judged with `git worktree remove` (never --force, so
    git refuses one that changed since it was judged), then delete the local branch it held,
    unless the row keeps its branch (#1926), whose branch is never deleted;
    those rows come back REMOVED, or WOULD_REMOVE under dry_run, which touches nothing. Every
    other row comes back unchanged. The first failure stops the prune: what it removed before
    stays removed, and no worktree after it is touched"""
    acted = Verdict.WOULD_REMOVE if dry_run else Verdict.REMOVED
    done: list[str] = []
    out = []
    for j in judged:
        if j.verdict is not Verdict.REMOVABLE:
            out.append(j)
            continue
        branch = j.worktree.branch
        if branch is None:
            raise ReleaseError(f"{j.path} was judged REMOVABLE without a branch")
        if not dry_run:
            steps = [("worktree", "remove", str(j.worktree.path))]
            if not j.keeps_branch:
                steps.append(("branch", "-D", branch))
            for step in steps:
                try:
                    git.run(*step)
                except ReleaseError as exc:
                    before = f"; removed before it: {', '.join(done)}" if done else ""
                    raise ReleaseError(f"prune stopped at {j.path} ({branch}): {exc}{before}") from None
            done.append(j.path)
        out.append(dataclasses.replace(j, verdict=acted))
    return out
