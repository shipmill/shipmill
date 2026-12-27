"""A gate tick reads .github/shipmill.toml once, at the landing branch it has current, and the
scripts its walk runs read that copy (--config) instead of reading the config again (#2502)"""

import datetime as dt
import subprocess
import sys
from pathlib import Path
from types import ModuleType

import pytest

from shipmill.autonomy import Hold
from shipmill.commands.gate import CONFIG_COPY, Prechecker
from shipmill.commands.state_intake import Intake
from shipmill.domain.gate.gate_records import Action
from shipmill.domain.gate.watch_row import WatchRow as Finding
from shipmill.host.git import state_dir
from shipmill.reconcile.state_read import StateRead, watch_words

from . import watch_out
from .intake_out import intake_with
from .moved_commands import refused_by
from .test_gate import ISSUES, FakeClaude, cfg, host
from .test_gate_catch_up import GATE, REPO, Repo, no_prune
from .test_gate_catch_up import repo as repo  # the fixture, used by the tests below
from .test_gate_fetch_once import CONFIG, Counting, first
from .test_goal_report_sweep import WATCH_STATE
from .test_goal_report_sweep import ws as ws  # the fixture, used by the tests below
from .test_product_kinds import direction
from .tick_cases import gate

pytestmark = pytest.mark.usefixtures("tmp_checkout")  # the command reads its checkout's settings (#3489)

NOW = dt.datetime(2026, 12, 9, 10, 0, tzinfo=dt.UTC)
TEXT = '[agents]\nprompt = "/t"\nretry_hours = 5\n'


def test_2502_a_walk_tick_reads_the_config_once_and_hands_that_read_to_watch_state(repo: Repo) -> None:
    forge = first(repo)
    (repo.pusher / ".github").mkdir()
    forge.head = repo.commit(repo.pusher, CONFIG, TEXT)
    repo.git(repo.pusher).run("push", "-q", "origin", "main")
    reads: list[StateRead] = []

    def findings(read: StateRead) -> list[Finding]:
        reads.append(read)
        return [ISSUES]

    git = Counting(repo.root / GATE)
    decision, _, _, _ = gate(
        git,
        REPO,
        lambda: cfg(),
        FakeClaude(),
        findings,
        NOW + dt.timedelta(minutes=20),
        Hold,
        no_prune,
        refresh_checkout=True,
        login=host,
        started=lambda pid: None,
        catch_up=lambda: True,
        precheck=Prechecker(forge, lambda: (), lambda: "main"),
    )
    assert decision.action is Action.LAUNCH
    assert git.config_reads() == 1 and git.count("fetch") == 1
    (read,) = reads
    assert read.config == state_dir(git).absolute() / CONFIG_COPY
    assert read.config.read_text(encoding="utf-8") == TEXT
    cmd = watch_words(REPO, git.root, read, tier=6)
    assert cmd[cmd.index("--config") + 1] == str(read.config)


def test_2502_a_dry_run_walk_writes_no_config_copy(repo: Repo) -> None:
    """`shipmill gate --dry-run --walk` writes nothing (docs/gate-walk.md): its walk reads the
    checkout's config, as before #2502, though the pre-check found the head current"""
    (repo.pusher / ".github").mkdir()
    repo.commit(repo.pusher, CONFIG, TEXT)
    repo.git(repo.pusher).run("push", "-q", "origin", "main")
    forge = first(repo)
    reads: list[StateRead] = []

    def findings(read: StateRead) -> list[Finding]:
        reads.append(read)
        return [ISSUES]

    git = Counting(repo.root / GATE)
    gate(
        git,
        REPO,
        lambda: cfg(),
        FakeClaude(),
        findings,
        NOW + dt.timedelta(minutes=20),
        Hold,
        no_prune,
        dry_run=True,
        walk_now=True,
        login=host,
        started=lambda pid: None,
        catch_up=lambda: True,
        precheck=Prechecker(forge, lambda: (), lambda: "main"),
    )
    (read,) = reads
    assert read.fetched == "main" and read.config is None
    assert not (state_dir(git) / CONFIG_COPY).exists()


def test_2502_the_config_copy_stays_out_of_the_flags_a_session_reads_by_hand() -> None:
    read = StateRead(bot_login="b[bot]", fetched="main", config=Path("/state/config.toml"))
    assert watch_words(REPO, Path("w"), read, tier=6)[-4:] == ["--fetched", "main", "--config", "/state/config.toml"]
    assert "--config" not in read.flags()
    assert "--config" not in watch_words(REPO, Path("w"), StateRead(fetched="main"), tier=6)


def checkout(tmp_path: Path) -> Path:
    """A checkout with no config of its own in its working tree"""
    work = tmp_path / "work"
    work.mkdir()
    return work


def given(tmp_path: Path, text: str) -> Path:
    path = tmp_path / "state" / "config.toml"
    path.parent.mkdir(exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def test_2502_watch_state_reads_the_given_config_not_the_checkouts(ws: ModuleType, tmp_path: Path) -> None:
    work = checkout(tmp_path)
    path = given(tmp_path, ws.whole(TEXT))
    assert ws.watch(work).config is None
    read = ws.watch(work, config=path)
    assert read.config.path == path.absolute() and read.settings.agents.retry_hours == 5
    released = given(tmp_path, ws.whole('mode = "release"\n'))  # releases on, and no workflow calls a bot
    assert ws.bot_workflow(work) is None
    with pytest.raises(ws.Refused):
        ws.bot_workflow(work, released)


def test_2502_watch_state_hands_its_config_to_intake(ws: ModuleType, tmp_path: Path) -> None:
    path = given(tmp_path, ws.whole(TEXT))
    work = checkout(tmp_path)
    (work / "docs").mkdir()
    (work / "docs" / "product.md").write_text("# Product\n", encoding="utf-8")
    w = ws.watch(work, config=path, trusted_only=True, bot_login="b[bot]")
    asked: list[object] = []

    def read(given: object, root: Path, now: object, settings: object) -> Intake:
        asked.append(settings)
        return watch_out.intake_result("")

    ws.plan_trust(w, read)
    assert asked == [w.settings] and w.settings.agents.retry_hours == 5


def watch(tmp_path: Path, config: Path) -> subprocess.CompletedProcess[str]:
    cmd = [sys.executable, str(WATCH_STATE), "o/r", "--repo-dir", str(checkout(tmp_path)), "--tier", "1"]
    return watch_out.watched(
        subprocess.run([*cmd, "--config", str(config)], capture_output=True, text=True, check=False)
    )


@pytest.mark.parametrize(
    ("text", "said"),
    [(None, "no such file"), ("[agents\n", "--config"), (b"\xff\xfe", "--config")],
)
def test_2502_a_missing_or_malformed_config_exits_2_and_reads_nothing_else(
    tmp_path: Path, text: str | bytes | None, said: str
) -> None:
    path = tmp_path / "config.toml"
    if isinstance(text, str):
        path.write_text(text, encoding="utf-8")
    elif isinstance(text, bytes):
        path.write_bytes(text)
    proc = watch(tmp_path, path)
    assert proc.returncode == 2 and proc.stdout == ""
    assert said in proc.stderr and str(path) in proc.stderr


def component(tmp_path: Path) -> Path:
    """A checkout whose origin/HEAD has a direction and a config"""
    root = tmp_path / "component"
    (root / "docs").mkdir(parents=True)
    (root / ".github").mkdir()
    (root / "docs" / "product.md").write_text(direction("- G-1: Ship\n"), encoding="utf-8")
    (root / ".github" / "shipmill.toml").write_text('[product]\nhome = "acme/old"\n', encoding="utf-8")
    for args in (
        ("init", "-q"),
        ("add", "."),
        ("-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-q", "-m", "a component"),
        ("update-ref", "refs/remotes/origin/main", "HEAD"),
        ("symbolic-ref", "refs/remotes/origin/HEAD", "refs/remotes/origin/main"),
    ):
        subprocess.run(["git", "-C", str(root), *args], capture_output=True, check=True)
    return root


def test_2502_intake_with_config_reads_that_config_and_never_the_checkouts(tmp_path: Path) -> None:
    """The checkout's own config, here one the strict read refuses, is never read: the home whose
    limit the run asks for is the given config's"""
    root = component(tmp_path)
    path = given(tmp_path, 'name = "api"\nmode = "off"\n[product]\nhome = "acme/product"\n')
    asked: list[list[str]] = []

    def execute(cmd: list[str]) -> subprocess.CompletedProcess[str]:
        asked.append(cmd)
        return subprocess.CompletedProcess(cmd, 1, "", "no such read")

    words = ("o/r", "--plans", "--no-goal-triggers")
    assert refused_by(intake_with(root, execute, *words, "--config", str(path))) == "no such read"
    [home] = [cmd[cmd.index("--product") + 1] for cmd in asked if "--product" in cmd]
    assert home == "acme/product"
    asked.clear()
    assert "mode is required" in refused_by(intake_with(root, execute, *words))
    assert asked == []
