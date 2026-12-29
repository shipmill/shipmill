"""`shipmill gate` catches the local default branch up to origin's by fast-forward only, where
that can't lose work (#886, D-66). Each test runs the gate from a detached linked gate
checkout, as tmp/shipmill-gate is in shipmill-setup, against a real bare origin that a
second clone pushes to"""

from dataclasses import dataclass
from pathlib import Path

import pytest

from shipmill.domain.errors import ShipmillError
from shipmill.host.git import Git
from shipmill.policy.agents import AgentsConfig, read_agents
from shipmill.policy.table import Table

from .test_worktrees import run

REPO = "romamo/demo"
GATE = "tmp/shipmill-gate"


@dataclass
class Repo:
    """A main checkout on main with the gate's detached worktree under it, and a pusher that
    moves origin's main on"""

    root: Path
    pusher: Path
    pushed: int = 0  # the commits advance made, each writing its own count

    def git(self, where: Path | None = None) -> Git:
        return Git(where or self.root, "t", "t@example.com")

    def commit(self, where: Path, name: str, text: str) -> str:
        (where / name).write_text(text, encoding="utf-8")
        git = self.git(where)
        git.env |= dict.fromkeys(("GIT_AUTHOR_DATE", "GIT_COMMITTER_DATE"), "2026-10-01T00:00:00Z")  # the same commit
        git.run("add", "--", name)
        git.run("commit", "-q", "-m", f"Write {name}")
        return git.sha()

    def advance(self, n: int) -> str:
        """n commits on origin's main, pushed from the other clone"""
        for _ in range(n):
            self.pushed += 1
            self.commit(self.pusher, "remote.txt", f"{self.pushed}\n")
        self.git(self.pusher).run("push", "-q", "origin", "main")
        return self.git(self.pusher).sha()

    def main(self) -> str:
        return self.git().sha("refs/heads/main")

    def head(self) -> str:
        return self.git().run("rev-parse", "--abbrev-ref", "HEAD").strip()


@pytest.fixture
def repo(tmp_path: Path) -> Repo:
    origin = tmp_path / "romamo" / "demo.git"  # its path ends in romamo/demo.git: the gate's origin check
    run("git", "init", "-q", "--bare", "-b", "main", str(origin))
    root, pusher = tmp_path / "work", tmp_path / "pusher"
    run("git", "clone", "-q", str(origin), str(root))
    r = Repo(root, pusher)
    r.git().run("checkout", "-q", "-b", "main")
    r.commit(root, ".gitignore", "tmp/\n")  # the gate's worktree lives under tmp/, ignored as in shipmill-setup
    r.git().run("push", "-q", "-u", "origin", "main")
    run("git", "clone", "-q", str(origin), str(pusher))
    r.git().run("worktree", "add", "-q", "--detach", str(root / GATE), "origin/main")
    return r


def agents(**keys: object) -> AgentsConfig:
    return read_agents(Table({"agents": {"prompt": "/t", **keys}}, "x").table("agents"))


def test_886_catch_up_defaults_to_true() -> None:
    assert agents().catch_up is True
    assert (agents(catch_up=False).catch_up, agents(catch_up=True).catch_up) == (False, True)


@pytest.mark.parametrize("value", ["false", 0, 1, "no"])
def test_886_the_config_refuses_a_catch_up_that_is_not_a_boolean(value: object) -> None:
    with pytest.raises(ShipmillError, match="catch_up"):
        agents(catch_up=value)
