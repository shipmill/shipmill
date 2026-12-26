"""A repository with a worktree of each kind `shipmill worktrees` tells apart (S-173-5), the same commits
each time it is built: every date, name and age is given. It runs git alone and imports no shipmill, so
the last release's wheel and this tree judge one scene"""

import datetime as dt
import os
import subprocess
from dataclasses import dataclass
from pathlib import Path

NOW = dt.datetime(2026, 12, 1, 12, 0, tzinfo=dt.UTC)
OLD = 72  # hours: past the 24 a worktree is kept
CHANGELOG = "# Changelog\n\n## [Unreleased]\n\n### Added\n\n"
ENV = {
    "GIT_AUTHOR_NAME": "t",
    "GIT_AUTHOR_EMAIL": "t@example.com",
    "GIT_AUTHOR_DATE": "2026-11-01T00:00:00Z",
    "GIT_COMMITTER_NAME": "t",
    "GIT_COMMITTER_EMAIL": "t@example.com",
    "GIT_COMMITTER_DATE": "2026-11-01T00:00:00Z",
    "GIT_CONFIG_GLOBAL": os.devnull,
    "GIT_CONFIG_NOSYSTEM": "1",
}


@dataclass(frozen=True)
class Ended:
    """A pull request merged, or closed unmerged"""

    number: int
    head: str
    heads: frozenset[str] = frozenset()
    commits: frozenset[str] = frozenset()
    base: str = "main"
    merged: bool = True


@dataclass(frozen=True)
class Scene:
    root: Path  # the main checkout
    opened: tuple[tuple[int, str], ...]  # the open pull requests: number and head branch
    ended: tuple[Ended, ...]
    live: tuple[tuple[str, Path], ...]  # the live sessions: name and folder


def git(where: Path, *args: str) -> str:
    done = subprocess.run(
        ["git", *args],
        cwd=where,
        check=True,
        capture_output=True,
        text=True,
        encoding="utf-8",
        env={**os.environ, **ENV},
    )
    return done.stdout


def commit(where: Path, files: dict[str, str], message: str) -> str:
    for name, text in files.items():
        (where / name).write_text(text, encoding="utf-8")
    git(where, "add", "--", *files)
    git(where, "commit", "-q", "-m", message)
    return git(where, "rev-parse", "HEAD").strip()


def add(root: Path, rel: str, *flags: str, hours: float = OLD, base: str = "origin/main") -> Path:
    """`git worktree add` at rel, created hours before NOW"""
    path = root / rel
    git(root, "worktree", "add", "-q", *flags, str(path), base)
    admin = Path(git(path, "rev-parse", "--path-format=absolute", "--git-dir").strip())
    when = (NOW - dt.timedelta(hours=hours)).timestamp()
    os.utime(admin / "commondir", (when, when))
    return path


def pull(base: Path, number: int, files: dict[str, str]) -> str:
    """Pull request number's one commit, on origin alone, as the checkout never fetched it"""
    clone = base / f"pull-{number}"
    git(base, "clone", "-q", str(base / "origin.git"), str(clone))
    sha = commit(clone, files, f"Pull {number}")
    git(clone, "push", "-q", "origin", f"HEAD:refs/pull/{number}/head")
    return sha


def build(base: Path) -> Scene:
    """The scene in the empty folder base"""
    base = base.resolve()
    root = base / "work"
    git(base, "init", "-q", "--bare", "-b", "main", str(base / "origin.git"))
    git(base, "clone", "-q", str(base / "origin.git"), str(root))
    git(root, "checkout", "-q", "-B", "main")
    commit(root, {"CHANGELOG.md": CHANGELOG, "app.py": "VALUE = 1\n"}, "Start")
    git(root, "push", "-q", "origin", "main")

    # kept by where or how it stands
    add(root, "tmp/shipmill-gate", "--detach")
    add(root, "tmp/wt-detached", "--detach")
    add(root, "tmp/wt-default", "--force", base="main")
    add(root, "tmp/wt-young", "-b", "feat/young", hours=5)
    add(root, "tmp/wt-day-old", "-b", "feat/day-old", hours=23.9)
    live = add(root, ".claude/worktrees/live", "-b", "feat/live")
    holder = add(root, ".claude/worktrees/holder", "-b", "feat/holder")
    add(holder, ".claude/worktrees/held", "-b", "feat/held")
    git(root, "worktree", "lock", str(add(root, "tmp/wt-locked", "-b", "feat/locked")))
    git(root, "worktree", "lock", "--reason", "in use", str(add(root, "tmp/wt-reason", "-b", "feat/reason")))
    gone = add(root, "tmp/wt-gone", "-b", "feat/gone")
    # kept by what it holds
    (add(root, "tmp/wt-untracked", "-b", "feat/untracked") / "notes.txt").write_text("unsaved\n", encoding="utf-8")
    (add(root, "tmp/wt-edited", "-b", "feat/edited") / "app.py").write_text("VALUE = 9\n", encoding="utf-8")
    add(root, "tmp/wt-open", "-b", "feat/open")
    upstream = add(root, "tmp/wt-upstream", "-b", "local-name")
    git(upstream, "push", "-q", "-u", "origin", "local-name:feat/remote-name")
    ahead = add(root, "tmp/wt-ahead", "-b", "feat/ahead")
    commit(ahead, {"ahead.py": "A = 1\n"}, "Ahead")
    commit(ahead, {"ahead.py": "A = 2\n"}, "Ahead again")
    stacked = commit(add(root, "tmp/wt-stacked", "-b", "feat/stacked"), {"stacked.py": "S = 1\n"}, "Stacked")
    # landed
    add(root, ".claude/worktrees/empty", "-b", "feat/empty")
    ancestor = add(root, "tmp/wt-ancestor", "-b", "feat/ancestor", hours=OLD * 10)
    commit(ancestor, {"ancestor.py": "A = 1\n"}, "Ancestor")
    picked = commit(add(root, "tmp/wt-picked", "-b", "feat/picked"), {"picked.py": "P = 1\n"}, "Picked")
    squashed = add(root, "tmp/wt-squashed", "-b", "feat/squashed")
    commit(squashed, {"one.py": "ONE = 1\n"}, "One")
    commit(squashed, {"two.py": "TWO = 2\n", "CHANGELOG.md": CHANGELOG + "- Two\n"}, "Two")
    headed = commit(add(root, "tmp/wt-headed", "-b", "feat/headed"), {"headed.py": "H = 1\n"}, "Headed")
    review = commit(add(root, ".claude/worktrees/r21", "-b", "review-21"), {"reviewed.py": "R = 1\n"}, "Reviewed")
    copied = add(root, ".claude/worktrees/r22", "-b", "land-22-0a1b2c3d")
    commit(copied, {"copied.py": "C = 1\n"}, "Pull 22, rebased")
    # landed or closed, its own commits not proven: the branch stays
    commit(add(root, "tmp/wt-rewritten", "-b", "feat/rewritten"), {"rewritten.py": "X = 1\n"}, "Before")
    more = add(root, "tmp/wt-more", "-b", "feat/more")
    merged = commit(more, {"more.py": "M = 1\n"}, "Merged")
    commit(more, {"late.py": "L = 1\n"}, "After the merge")
    commit(add(root, ".claude/worktrees/closed", "-b", "feat/closed"), {"closed.py": "C = 1\n"}, "Abandoned")
    commit(add(root, ".claude/worktrees/r25", "-b", "review-25"), {"r25.py": "R = 1\n"}, "Review of a closed one")

    copy, other = pull(base, 22, {"copied.py": "C = 1\n"}), pull(base, 23, {"rewritten.py": "X = 2\n"})
    commit(root, {"other.py": "O = 1\n"}, "Someone else's")
    git(root, "merge", "-q", "--no-ff", "-m", "Merge ancestor", "feat/ancestor")
    git(root, "cherry-pick", picked)
    commit(
        root, {"one.py": "ONE = 1\n", "two.py": "TWO = 2\n", "CHANGELOG.md": CHANGELOG + "- Else\n- Two\n"}, "Squash"
    )
    for name in ("headed", "reviewed", "copied", "rewritten", "more"):  # each with a change of its review
        commit(root, {f"{name}.py": f"REVIEWED = {name!r}\n"}, f"Land {name}")
    git(root, "push", "-q", "origin", "main")
    for path in sorted(gone.iterdir()):
        path.unlink()
    gone.rmdir()

    def ended(number: int, head: str, *shas: str) -> Ended:
        return Ended(number, head, frozenset(shas), frozenset(shas))

    return Scene(
        root,
        ((11, "feat/open"), (12, "feat/remote-name"), (13, "someone-elses")),
        (
            Ended(20, "feat/stacked", frozenset({stacked}), frozenset({stacked}), base="feat/parent"),
            ended(21, "feat/21", review),
            ended(22, "feat/22", copy),
            ended(23, "feat/rewritten", other),
            ended(24, "feat/more", merged),
            Ended(25, "feat/25", merged=False),
            Ended(26, "feat/closed", merged=False),
            ended(27, "feat/headed", headed),
        ),
        (("a session", live / "src"),),
    )
