"""A repository's worktrees and which of them provably landed (specs 002 and 116). Each gets one
verdict, REMOVABLE or KEPT, a KEPT one with the first check it failed, in the spec's order. A REMOVABLE
one whose pull request merged or closed unmerged, though not every commit is proven landed, loses its
directory and keeps its branch (D-127). What git, GitHub and Claude Code say comes in by the protocols
here and in `domain.gate.host`; judging changes nothing"""

import datetime as dt
import enum
import re
import uuid
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from shipmill.domain.errors import ShipmillError

FLOOR = dt.timedelta(hours=24)  # a younger worktree may belong to a session that hasn't committed yet
SESSION_TREES = Path(".claude") / "worktrees"  # spec 116: under the gate's checkout, each session's worktree
SESSION_TREE = "gate-"  # a session's worktree's name, before its session id
# github-pr-triage's local branches for pull request #N, which have no upstream (#1207); at
# most 9 digits, as GitHub refuses the whole read for a number GraphQL's Int can't hold
_N = "[1-9][0-9]{0,8}"
# since #2875 a branch carries the first 8 characters of its session's id, `land-<N>-<session8>`,
# so no two sessions fetch into one; the old names still read, for worktrees left before it
NUMBERED = re.compile(rf"review-(?P<review>{_N})(?:-.+)?|push-(?P<push>{_N})|land-(?P<land>{_N})(?:-[0-9a-f]{{8}})?")
type PatchIds = tuple[frozenset[str], frozenset[str]]
"""Commits' patch ids: exact, and without CHANGELOG.md"""
NO_IDS: PatchIds = (frozenset(), frozenset())


# -- a session's worktree ---------------------------------------------------------------------


def session_tree(root: Path, session: str) -> Path:
    """Spec 116 (S-116-10): the worktree a session started above max_sessions 1 runs in,
    `<gate checkout>/.claude/worktrees/gate-<session id>`"""
    return root.absolute() / SESSION_TREES / f"{SESSION_TREE}{uuid.UUID(session)}"


def tree_session(path: Path) -> str | None:
    """The session id a worktree's path names as session_tree places it,
    `<checkout>/.claude/worktrees/gate-<session id>`; None for any other path"""
    if path.parent.name != SESSION_TREES.name or path.parent.parent.name != SESSION_TREES.parent.name:
        return None
    named = path.name.removeprefix(SESSION_TREE)
    if named == path.name:
        return None
    try:
        session = str(uuid.UUID(named))
    except ValueError:
        return None
    return session if session == named else None


# -- what is judged ---------------------------------------------------------------------------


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
class PlacedTree:
    """A worktree and where it stands: its path with symlinks followed, whether its directory is
    there, and its creation, None for one git keeps no record for, as the main checkout"""

    tree: Worktree
    place: Path
    there: bool
    created: dt.datetime | None


@dataclass(frozen=True, slots=True)
class LiveSession:
    """A Claude Code session `claude agents --json` lists"""

    name: str
    cwd: Path


@dataclass(frozen=True, slots=True)
class OpenPull:
    """An open pull request and its head branch's name"""

    number: int
    head: str


@dataclass(frozen=True, slots=True)
class EndedPull:
    """A merged pull request and every commit known to have been its head: its head when
    merged, its commits, and each force-push's commit before and after. One closed unmerged
    (merged False, #2062) has no heads and no commits: it proves nothing landed"""

    number: int
    head: str  # the head branch's name
    heads: frozenset[str]  # full commit SHAs
    base: str  # the branch it merged into: only a merge into the default branch landed
    commits: frozenset[str] = frozenset()  # its commits' full SHAs, the last ones read, a subset of heads
    merged: bool = True  # False for one closed without merging


class Verdict(enum.StrEnum):
    REMOVABLE = "REMOVABLE"
    KEPT = "KEPT"
    REMOVED = "REMOVED"  # a REMOVABLE worktree --prune removed, with its branch
    WOULD_REMOVE = "WOULD_REMOVE"  # a REMOVABLE worktree --prune --dry-run would remove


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


# -- what judging reads -----------------------------------------------------------------------


class OpenSessions(Protocol):
    """Claude Code's sessions on this machine"""

    def live(self) -> Sequence[LiveSession]:
        """Every active one, interactive and background"""
        ...


class TreePulls(Protocol):
    """The repo's pull requests, as judging its worktrees reads them"""

    def open(self) -> Sequence[OpenPull]:
        """The open ones, by number"""
        ...

    def ended(self, branches: Sequence[str], numbers: Sequence[int]) -> Sequence[EndedPull]:
        """The merged ones whose head branch is one of branches or whose number is one of numbers,
        with their head history, and beside them those closed unmerged (#2062), by number; one
        request for all of them, none for neither. A number with no pull request, or an open one,
        finds nothing"""
        ...


class TreeReads(Protocol):
    """What git says of a repository's worktrees. `landing` is asked first: the reads of commits
    compare with origin's copy of the branch it fetched"""

    def landing(self) -> str:
        """The branch releases land on (#694), origin's copy of it fetched"""
        ...

    def placed(self) -> Sequence[PlacedTree]:
        """Every worktree in git's order, the main checkout first"""
        ...

    def current(self) -> Path:
        """The checkout asked, symlinks followed"""
        ...

    def follow(self, path: Path) -> Path:
        """A path with symlinks followed"""
        ...

    def upstreams(self) -> Mapping[str, str]:
        """Each local branch's upstream branch name on origin, for the branches that have one"""
        ...

    def changed(self, place: Path) -> bool:
        """Whether the worktree there has an uncommitted change, untracked files included"""
        ...

    def on_landing(self, branch: str) -> bool:
        """Whether the landing branch holds the local branch's tip"""
        ...

    def ahead(self, branch: str, *, merges: bool = False, but: Sequence[str] = ()) -> Sequence[str]:
        """The branch's commits the landing branch doesn't hold, nor any of but, newest first;
        merge commits too with merges"""
        ...

    def patch_id(self, commit: str, *, loose: bool) -> str | None:
        """The commit's patch id, loose without CHANGELOG.md; None for an empty patch, or a git that
        can't hash one with its whitespace kept (#1213)"""
        ...

    def whole_patch_id(self, branch: str, *, loose: bool) -> str | None:
        """The same, of the branch's whole diff since it left the landing branch"""
        ...

    def window(self) -> PatchIds:
        """The patch ids of the landing branch's newest commits"""
        ...

    def pull_ids(self, pull: EndedPull) -> PatchIds:
        """The patch ids of a merged pull request's own commits (#1207), none for those it can't fetch"""
        ...


# -- the rule ---------------------------------------------------------------------------------


def pull_number(branch: str) -> int | None:
    """The pull request a local branch named `review-<N>`, `review-<N>-<suffix>`, `push-<N>`,
    `land-<N>`, or `land-<N>-<session8>` is for; None for any other name"""
    found = NUMBERED.fullmatch(branch)
    if found is None:
        return None
    return int(next(n for n in found.groups() if n is not None))


def shipmill_worktree(path: Path, others: Iterable[Path]) -> bool:
    """<W>/.claude/worktrees/<name> or <W>/tmp/wt-<name>, for W another worktree of the repository"""
    roots = set(others)
    parent = path.parent
    if parent.name == "worktrees" and parent.parent.name == ".claude" and parent.parent.parent in roots:
        return True
    named = path.name.startswith("wt-") and len(path.name) > len("wt-")
    return named and parent.name == "tmp" and parent.parent in roots


def unlanded(
    reads: TreeReads, branch: str, merged_heads: frozenset[str] = frozenset(), pulls: PatchIds = NO_IDS
) -> list[str]:
    """The branch's commits not on the landing branch, newest first; none when its whole diff landed
    as one commit. A commit landed when the landing branch holds it, or a commit with its patch id,
    exact or without CHANGELOG.md; a patch id keeps whitespace, as a re-indented line can change what
    code means (#1213). merged_heads are the commits that were, at some point, the head of a merged
    pull request from this branch: a commit of the branch that is one of them landed with it, and so
    did every commit before it, so only the commits after the newest such one can count. pulls are the
    patch ids of those pull requests' commits: a commit whose patch id is one of them, each commit
    compared on its own, landed with them (#1207)"""

    def lands(exact: str | None, loose: str | None, others: PatchIds) -> bool:
        # a commit that changes only CHANGELOG.md has no loose id, and one is no match
        return any(
            found is not None and (found in on or found in own)
            for found, on, own in zip((exact, loose), reads.window(), others, strict=True)
        )

    def landed(commit: str) -> bool:
        return lands(reads.patch_id(commit, loose=False), None, pulls) or lands(
            None, reads.patch_id(commit, loose=True), pulls
        )

    missing = [commit for commit in reads.ahead(branch) if not landed(commit)]
    if not missing:
        return []
    if lands(reads.whole_patch_id(branch, loose=False), reads.whole_patch_id(branch, loose=True), NO_IDS):
        return []
    if merged_heads:
        held = [commit for commit in reads.ahead(branch, merges=True) if commit in merged_heads]
        if held:
            after = set(reads.ahead(branch, but=held))
            missing = [commit for commit in missing if commit in after]
    return missing


@dataclass(frozen=True, slots=True)
class _Context:
    default: str
    main: Path
    current: Path
    roots: tuple[Path, ...]
    live: tuple[LiveSession, ...]
    pulls: tuple[OpenPull, ...]
    upstream: Mapping[str, str]


def _relative(path: Path, main: Path) -> str:
    return str(path.relative_to(main, walk_up=True))


def _local_reason(ctx: _Context, reads: TreeReads, placed: PlacedTree, age: dt.timedelta | None) -> str | None:
    """The first check the worktree fails that git and the live sessions answer, in the spec's
    order; None when it passes them all, and only then is GitHub asked whether it landed"""
    tree, path = placed.tree, placed.place
    if path == ctx.main:
        return "main checkout"
    if path == ctx.current:
        return "current checkout"
    if not shipmill_worktree(path, (r for r in ctx.roots if r != path)):
        return "not a shipmill worktree"
    if tree.prunable or not placed.there:
        return "directory missing"
    if tree.locked is not None:
        return f"locked: {tree.locked}" if tree.locked else "locked"
    if tree.branch is None:
        return "detached HEAD"
    if tree.branch == ctx.default:
        return "holds the default branch"
    if age is None:
        raise ShipmillError(f"git keeps no creation record for {path} under its common dir")
    if age < FLOOR:
        return f"created {_hours(age)}h ago"
    for session in ctx.live:
        if session.cwd == path or path in session.cwd.parents:
            return f"live session {session.name}"
    for other in ctx.roots:
        if path in other.parents:  # git status here can't see it, and git worktree remove deletes it
            return f"holds worktree {_relative(other, ctx.main)}"
    return "uncommitted changes" if reads.changed(path) else None


@dataclass(frozen=True, slots=True)
class _Landed:
    """The spec's last checks' answer: KEPT with its reason, or REMOVABLE, with a note when
    the prune keeps its branch"""

    reason: str | None
    removable: bool
    keeps_branch: bool = False


def _landed_reason(ctx: _Context, reads: TreeReads, tree: Worktree, finished: Sequence[EndedPull]) -> _Landed:
    """The spec's last checks, for a worktree that passed the local ones: its commits landed,
    by git or by a merged pull request, and no open pull request has its branch. A worktree
    whose pull request merged or closed unmerged (found as D-91 finds it) is REMOVABLE even
    when some commits aren't proven landed, its branch then kept and its note naming them
    (#1926, #2062, D-127); a closed one proves no commit landed"""
    if tree.branch is None:
        raise ShipmillError(f"{tree.path} passed the local checks without a branch")
    names = {tree.branch, ctx.upstream.get(tree.branch, tree.branch)}
    number = pull_number(tree.branch)
    found = [pr for pr in finished if (pr.head in names or pr.number == number) and pr.base == ctx.default]
    landed = [pr for pr in found if pr.merged]
    merged_heads = frozenset[str]().union(*(pr.heads for pr in landed))
    left = unlanded(reads, tree.branch, merged_heads)
    if left and landed:  # only then are the pull requests' commits fetched and compared
        ids = [reads.pull_ids(pr) for pr in landed]
        own = (frozenset[str]().union(*(i[0] for i in ids)), frozenset[str]().union(*(i[1] for i in ids)))
        left = unlanded(reads, tree.branch, merged_heads, own)
    if left and not found:
        return _Landed(f"{len(left)} commit(s) not landed", removable=False)
    for pr in ctx.pulls:
        if pr.head in names:
            return _Landed(f"open PR #{pr.number}", removable=False)
    if left:
        named = ", ".join(c[:12] for c in left)
        note = f"branch {tree.branch} kept: {len(left)} commit(s) not proven landed ({named})"
        return _Landed(note, removable=True, keeps_branch=True)
    return _Landed(None, removable=True)


def _asked(reads: TreeReads, trees: Iterable[Worktree], ctx: _Context) -> tuple[list[str], list[int]]:
    """The branch names, local and upstream, of the worktrees whose branch holds a commit the
    landing branch doesn't, and the pull request numbers their names carry (pull_number): the only
    ones a merged pull request can prove landed. The default branch is never one, though a branch
    made from origin/<default> tracks it"""
    names = set()
    numbers = set()
    for tree in trees:
        if tree.branch is None or tree.branch == ctx.default:
            continue
        if not reads.on_landing(tree.branch):
            names.update({tree.branch, ctx.upstream.get(tree.branch, tree.branch)})
            number = pull_number(tree.branch)
            if number is not None:
                numbers.add(number)
    return sorted(names - {ctx.default}), sorted(numbers)


def _hours(age: dt.timedelta) -> int:
    return max(0, int(age.total_seconds() // 3600))


def judge(reads: TreeReads, pulls: TreePulls, sessions: OpenSessions, now: dt.datetime) -> list[Judged]:
    """Every worktree of the repository with its verdict, in git's order (the main checkout first).
    The live sessions, the open pull requests, and the merged ones from the branches of the
    worktrees the local checks leave undecided are read before any verdict, so a failure of any
    judges nothing"""
    default = reads.landing()
    live = sessions.live()
    opened = tuple(pulls.open())
    placed = reads.placed()
    upstream = reads.upstreams()
    main = placed[0].place
    ctx = _Context(
        default=default,
        main=main,
        current=reads.current(),
        roots=tuple(p.place for p in placed),
        live=tuple(LiveSession(s.name, reads.follow(s.cwd)) for s in live),
        pulls=opened,
        upstream=upstream,
    )
    local = []
    for one in placed:
        when = None if one.place == main else one.created
        age = None if when is None else now - when
        local.append((one, when, age, _local_reason(ctx, reads, one, age)))
    undecided = [one.tree for one, _, _, reason in local if reason is None]
    finished = pulls.ended(*_asked(reads, undecided, ctx))
    judged = []
    for one, when, age, found in local:
        last = _Landed(found, removable=False) if found is not None else _landed_reason(ctx, reads, one.tree, finished)
        judged.append(
            Judged(
                worktree=one.tree,
                path=_relative(one.place, main),
                created=when,
                age_hours=None if age is None else _hours(age),
                verdict=Verdict.REMOVABLE if last.removable else Verdict.KEPT,
                reason=last.reason,
                keeps_branch=last.keeps_branch,
            )
        )
    return judged
