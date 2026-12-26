"""A gate tick fetches origin's default branch at most once, and not at all when the pre-check
saw its head unmoved (#2502, D-158). Each tick runs from the detached linked gate checkout of
test_gate_catch_up, against a real bare origin, with a git that counts its own commands and a
fake forge whose head read answers origin's real head"""

import datetime as dt
import subprocess
from collections.abc import Callable, Mapping
from pathlib import Path
from types import ModuleType

import pytest

from shipmill.autonomy import Hold
from shipmill.commands.gate import Prechecker
from shipmill.domain.gate.gate_records import Action, CatchUp, How
from shipmill.host.gate_checkout import GitCheckout
from shipmill.host.git import Git
from shipmill.host.landing_config import head_config
from shipmill.host.session_sandbox import trusted_sandbox
from shipmill.ops.checkout import catch_up as fast_forward
from shipmill.reconcile.state_read import StateRead, watch_words

from .old_tick import Decision
from .test_gate import ISSUES, FakeClaude, cfg, host, on_hold
from .test_gate_catch_up import GATE, REPO, Repo, no_prune
from .test_gate_catch_up import repo as repo  # the fixture, used by the tests below
from .test_gate_precheck import Forge
from .test_ship_watch import ws as ws  # the fixture, used by the tests below
from .tick_cases import gate

NOW = dt.datetime(2026, 12, 9, 10, 0, tzinfo=dt.UTC)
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


def origin_head(r: Repo) -> str:
    return r.git(r.pusher).run("ls-remote", "origin", "refs/heads/main").split()[0]


def tick(
    r: Repo,
    forge: Forge | None,
    now: dt.datetime,
    hold: Callable[[], Hold] = on_hold,
    refresh: bool = False,
) -> tuple[Decision, Counting]:
    git = Counting(r.root / GATE)
    pre = None if forge is None else Prechecker(forge, lambda: (), lambda: "main")
    decision, _, _, _ = gate(
        git,
        REPO,
        lambda: cfg(),
        FakeClaude(),
        lambda _: [ISSUES],
        now,
        hold,
        no_prune,
        refresh_checkout=refresh,
        login=host,
        started=lambda pid: None,
        catch_up=lambda: True,
        precheck=pre,
    )
    return decision, git


def first(r: Repo) -> Forge:
    """The first tick: no precheck.json, so every read moves and the catch-up fetches"""
    forge = Forge(head=origin_head(r), release=None)
    decision, git = tick(r, forge, NOW)
    assert decision.action is Action.HELD and git.count("fetch") == 1
    return forge


def test_2502_a_quiet_tick_whose_head_did_not_move_runs_no_fetch(repo: Repo) -> None:
    forge = first(repo)
    decision, git = tick(repo, forge, NOW + dt.timedelta(minutes=5))
    assert decision.action is Action.HELD and decision.walk is not None and decision.walk.precheck is not None
    assert decision.walk.precheck.moved == ()
    assert git.count("fetch") == 0
    assert git.count("ls-remote") <= 1
    assert decision.catch_up == CatchUp("main", 0)


def test_2502_a_tick_whose_head_moved_fetches_once_reads_the_config_once_and_catches_up(repo: Repo) -> None:
    forge = first(repo)
    repo.git().run("switch", "-q", "-c", "feat/x")  # main checked out nowhere: the ref moves alone
    forge.head = repo.advance(2)
    decision, git = tick(repo, forge, NOW + dt.timedelta(minutes=5))
    assert git.count("fetch") == 1 and git.config_reads() == 1 and git.count("ls-remote") == 1
    assert decision.catch_up == CatchUp("main", 2, How.FETCH)
    assert repo.main() == forge.head and repo.head() == "feat/x"


def test_2502_a_clean_checkout_on_main_fast_forwards_from_the_fetched_ref(repo: Repo) -> None:
    forge = first(repo)
    forge.head = repo.advance(1)
    decision, git = tick(repo, forge, NOW + dt.timedelta(minutes=5))
    assert git.count("fetch") == 1 and decision.catch_up == CatchUp("main", 1, How.PULL)
    assert repo.git().sha() == forge.head and repo.git().run("status", "--porcelain") == ""


def test_2502_a_release_that_moved_fetches_the_tags_though_the_head_did_not(repo: Repo) -> None:
    forge = first(repo)
    forge.release = "v1.0.0"
    _, git = tick(repo, forge, NOW + dt.timedelta(minutes=5))
    assert git.count("fetch") == 1


def test_2502_a_failed_head_read_fetches_as_before(repo: Repo) -> None:
    forge = first(repo)
    forge.failing = {"/git/ref/heads/"}
    _, git = tick(repo, forge, NOW + dt.timedelta(minutes=5))
    assert git.count("fetch") == 1


def test_2502_with_no_pre_check_the_catch_up_fetches_as_before(repo: Repo) -> None:
    first(repo)
    head = repo.advance(1)
    decision, git = tick(repo, None, NOW + dt.timedelta(minutes=5))
    assert git.count("fetch") == 1 and decision.catch_up == CatchUp("main", 1, How.PULL) and repo.main() == head


def test_2502_a_refreshed_walk_shares_its_fetch_with_the_catch_up(repo: Repo) -> None:
    forge = first(repo)
    forge.head = repo.advance(1)
    decision, git = tick(repo, forge, NOW + dt.timedelta(minutes=20), hold=Hold, refresh=True)
    assert decision.action is Action.LAUNCH
    assert git.count("fetch") == 1 and git.count("ls-remote") == 1 and git.config_reads() == 1
    assert decision.catch_up == CatchUp("main", 1, How.PULL)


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
