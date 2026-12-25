"""`shipmill script landed`: did these commits land on a ref? A commit on the ref itself did; so did
one with a copy there, rebased or cherry-picked, found by its patch id, or by the patch id without
CHANGELOG.md, whose conflicts are often resolved by hand. A patch id keeps whitespace (`git patch-id
--verbatim`, D-92), as a re-indented line can change what code means; a git without it (older than
2.40) matches no copy. Run it before deleting a worktree or branch: it exits 1 when a commit didn't
land, and 2 when git fails"""

from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

from shipmill import ops
from shipmill.commands import arguments
from shipmill.host.git import Git
from shipmill.host.repo_checkout import top_of

NAME = "script landed"
HELP = "whether each commit is on a ref, itself or as a rebased copy; exit 1 when one isn't"
EXCLUDE = "CHANGELOG.md"
LOOSE = ("--", ".", f":!{EXCLUDE}")
PATCH = ("--no-color", "--no-ext-diff")
DEPTH = 500
OLD_GIT = "git has no `patch-id --verbatim` (older than 2.40); matching by ancestry only"


class Fate(StrEnum):
    """What became of a commit; the last two didn't land, as far as a patch id can say"""

    ON_REF = "on the ref"
    COPIED = "copied"
    COPIED_BUT_CHANGELOG = "copied, its changelog apart"
    CHANGELOG_ALONE = "changes the changelog alone"
    NOT_LANDED = "not landed"


UNLANDED = frozenset({Fate.CHANGELOG_ALONE, Fate.NOT_LANDED})


@dataclass(frozen=True, slots=True)
class Looked:
    """A commit looked for, and its copy on the ref when it has one"""

    commit: str
    subject: str
    fate: Fate
    copy: str | None = None


@dataclass(frozen=True, slots=True)
class Landed(ops.Result):
    """Each commit's fate on the ref, and whether every one landed"""

    onto: str
    landed: bool
    commits: tuple[Looked, ...]
    notes: tuple[str, ...]


def patch_ids(git: Git, *asked: str) -> dict[str, str]:
    """Each patch id of what a git command prints, with the first commit it is of"""
    found: dict[str, str] = {}
    for line in git.run("patch-id", "--verbatim", stdin=git.run_bytes(*asked)).splitlines():
        patch, commit = line.split()
        found.setdefault(patch, commit)
    return found


def fate(git: Git, commit: str, exact: dict[str, str], loose: dict[str, str]) -> tuple[Fate, str | None]:
    """The fate of a commit that is not on the ref, by the patch ids of the ref's own"""
    for copies, how, paths in ((exact, Fate.COPIED, ()), (loose, Fate.COPIED_BUT_CHANGELOG, LOOSE)):
        for own in patch_ids(git, "show", *PATCH, commit, *paths) if copies else ():  # none on an old git
            if own in copies:
                return how, copies[own]
    beside = git.run_bytes("show", *PATCH, "--format=", commit, *LOOSE).strip()
    return (Fate.NOT_LANDED if beside else Fate.CHANGELOG_ALONE), None


def read(root: Path, commits: Sequence[str], onto: str, depth: int = DEPTH, verbatim: bool | None = None) -> Landed:
    """The fate of each commit on onto, in the checkout at root, against its newest depth non-merge
    commits. verbatim says whether git keeps a patch's whitespace; None asks it"""
    _, git = top_of(root, {}, f"shipmill {NAME}")
    git.sha(onto)  # a ref git doesn't have is refused, never read as one nothing landed on
    shas = [git.sha(commit) for commit in commits]
    if verbatim is None:
        verbatim = git.ok("patch-id", "--verbatim", stdin=b"")
    window = ("log", "-p", *PATCH, "--no-merges", f"-n{depth}", onto)
    exact, loose = (patch_ids(git, *window), patch_ids(git, *window, *LOOSE)) if verbatim else ({}, {})
    found = []
    for sha in shas:
        how, copy = (Fate.ON_REF, None) if git.is_ancestor(sha, onto) else fate(git, sha, exact, loose)
        found.append(Looked(sha, git.run("log", "-1", "--format=%s", sha).strip(), how, copy))
    landed = not any(looked.fate in UNLANDED for looked in found)
    return Landed(NAME, onto, landed, tuple(found), () if verbatim else (OLD_GIT,))


def run(argv: Sequence[str]) -> Landed:
    parser = arguments(NAME, f"Print {HELP}.")
    parser.add_argument("commits", nargs="+", help="commits to look for")
    parser.add_argument("--onto", required=True, help="ref they should be on, e.g. origin/main")
    parser.add_argument(
        "--depth", type=int, default=DEPTH, help=f"non-merge commits of --onto to search (default {DEPTH})"
    )
    args = parser.parse_args(argv)
    if args.depth < 1:
        parser.error("--depth must be positive")
    return read(args.repo, args.commits, args.onto, args.depth)
