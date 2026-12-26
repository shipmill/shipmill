"""Writes `recorded.json`: what shipmill 0.415.1, the release before `worktrees` moved to `commands/`,
says of each worktree of `scene.py`'s repository, and what its prune removes (S-173-5). Made with

    uv run --no-project --with shipmill==0.415.1 python tests/fixtures/worktrees/write.py

It runs on that release's wheel alone, never on this checkout. Every value is made up: it reads no
GitHub, no Claude Code and no clock"""

import json
import tempfile
from collections.abc import Sequence
from importlib import import_module
from pathlib import Path
from typing import Any

from scene import NOW, Scene, build, git  # type: ignore[import-not-found]  # beside this file, on a script's path

# the release's own modules, which this tree no longer has
github, gitrepo, worktrees = (import_module(f"shipmill.{name}") for name in ("github", "gitrepo", "worktrees"))


class Pulls:
    def __init__(self, scene: Scene) -> None:
        self.scene = scene

    def open_pull_requests(self) -> list[Any]:
        return [github.PullRequest(number, head) for number, head in self.scene.opened]

    def merged_pull_requests(self, branches: Sequence[str], numbers: Sequence[int] = ()) -> list[Any]:
        return [
            github.MergedPull(p.number, p.head, p.heads, p.base, p.commits, p.merged)
            for p in self.scene.ended
            if p.head in branches or p.number in numbers
        ]


class Sessions:
    def __init__(self, scene: Scene) -> None:
        self.scene = scene

    def live(self) -> list[Any]:
        return [worktrees.LiveSession(name, cwd) for name, cwd in self.scene.live]


def rows(judged: Sequence[Any]) -> list[dict[str, object]]:
    return sorted((one.record() for one in judged), key=lambda row: str(row["path"]))


def main() -> None:
    with tempfile.TemporaryDirectory() as folder:
        scene = build(Path(folder))

        def judged(where: Path) -> list[Any]:
            found: list[Any] = worktrees.judge(gitrepo.Git(where), Pulls(scene), Sessions(scene), NOW)
            return found

        main_git = gitrepo.Git(scene.root)
        recorded = {
            "listed": rows(judged(scene.root)),
            "listed_from_wt_ahead": rows(judged(scene.root / "tmp" / "wt-ahead")),
            "dry_run": rows(worktrees.prune(main_git, judged(scene.root), True)),
            "pruned": rows(worktrees.prune(main_git, judged(scene.root), False)),
            "branches_left": git(scene.root, "for-each-ref", "--format=%(refname:short)", "refs/heads").split(),
            "listed_after": rows(judged(scene.root)),
        }
    out = Path(__file__).with_name("recorded.json")
    out.write_text(json.dumps(recorded, indent=1) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
