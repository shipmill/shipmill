"""A gate tick fetches origin's default branch at most once, and not at all when the pre-check
saw its head unmoved (#2502, D-158). Each tick runs from the detached linked gate checkout of
test_gate_catch_up, against a real bare origin, with a git that counts its own commands and a
fake forge whose head read answers origin's real head"""

import subprocess
from collections.abc import Mapping
from pathlib import Path
from types import ModuleType

import pytest

from shipmill.domain.gate.gate_records import CatchUp
from shipmill.host.gate_checkout import GitCheckout
from shipmill.host.git import Git
from shipmill.host.landing_config import head_config
from shipmill.host.session_sandbox import trusted_sandbox
from shipmill.ops.checkout import catch_up as fast_forward
from shipmill.reconcile.state_read import StateRead, watch_words

from .test_gate_catch_up import GATE, REPO, Repo
from .test_gate_catch_up import repo as repo  # the fixture, used by the tests below
from .test_ship_watch import ws as ws  # the fixture, used by the tests below

CONFIG = ".github/shipmill.toml"


class Counting(Git):
    """A git that logs every command it runs, as its argument list"""

    def __init__(self, root: Path) -> None:
        super().__init__(root, "t", "t@example.com")
        self.ran: list[tuple[str, ...]] = []

    def _proc(
        self, args: tuple[str, ...], stdin: bytes | None = None, extra: Mapping[str, str] | None = None
    ) -> subprocess.CompletedProcess[bytes]:
        self.ran.append(args)
        return super()._proc(args, stdin, extra)

    def count(self, command: str) -> int:
        return sum(1 for args in self.ran if args[0] == command)

    def config_reads(self) -> int:
        return sum(1 for args in self.ran if args[0] == "show" and args[-1].endswith(f":{CONFIG}"))


def test_2502_the_sweeps_git_reads_run_one_ls_remote_and_one_fetch(repo: Repo) -> None:
    (repo.root / ".github").mkdir()
    repo.commit(repo.root, CONFIG, '[agents]\nprompt = "/t"\n')
    repo.git().run("push", "-q", "origin", "main")
    git = Counting(repo.root / GATE)
    assert git.landing_branch() == "main"
    assert head_config(git)["agents"] == {"prompt": "/t"}
    trusted_sandbox(git)
    assert fast_forward(GitCheckout(git), dry_run=False) == CatchUp("main", 0)
    assert (git.count("ls-remote"), git.count("fetch"), git.config_reads()) == (1, 1, 1)


def test_2502_the_walk_passes_the_branch_it_fetched_and_no_snapshot_flag_names_it() -> None:
    read = StateRead(bot_login="b[bot]", fetched="main")
    assert watch_words(REPO, Path("w"), read, tier=6)[-2:] == ["--fetched", "main"]
    assert "--fetched" not in read.flags()
    assert "--fetched" not in watch_words(REPO, Path("w"), StateRead(), tier=6)


def test_2502_watch_state_fetches_no_branch_the_gate_fetched(ws: ModuleType, tmp_path: Path) -> None:
    """--fetched names the branch the tick has current: no fetch, even with no origin to reach;
    any other branch is fetched, and fails here"""
    work = tmp_path / "work"
    subprocess.run(["git", "init", "-q", str(work)], check=True)
    ws.fetch_landing(work, "main", "main")
    with pytest.raises(ws.Refused):
        ws.fetch_landing(work, "release/v1", "main")
    args = ws.arguments().parse_args([REPO, "--tier", "6", "--fetched", "main"])
    assert args.fetched == "main" and ws.arguments().parse_args([REPO]).fetched is None
