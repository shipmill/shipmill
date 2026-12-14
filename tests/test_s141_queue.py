"""Spec 141, section 2 (#2851): `shipmill queue` is an alias of `gate owner/name --dry-run
--walk`, run in this host's gate checkout of the repo or else in the --repo checkout; it writes
nothing, and `--fleet` is removed"""

import json
import plistlib
import subprocess
from pathlib import Path

import pytest

from shipmill.cli import main
from shipmill.errors import ReleaseError
from shipmill.gate import WatchState, state_dir
from shipmill.gitrepo import Git
from shipmill.launchd import label
from shipmill.snapshot import SNAPSHOT
from shipmill.walk import KNOWN

from .test_gate import NOW
from .test_gate import checkout as checkout
from .test_gate_switch import OTHER, Execed, Host, execute

REPO = "romamo/demo"
SRC = Path(__file__).resolve().parents[1] / "src" / "shipmill"


class NoGitHub:
    """A gh that fails any read: queue reaches GitHub only through the gate's listing"""

    def __getattr__(self, name: str) -> object:
        raise AssertionError(f"queue read GitHub ({name}) outside the gate's dry run")


def gate_job(home: Path, repo: str, checkout: Path) -> None:
    """A gate job's plist as shipmill launchd writes it"""
    agents = home / "Library" / "LaunchAgents"
    agents.mkdir(parents=True, exist_ok=True)
    args = ["/u/bin/uvx", "--from", "shipmill@latest", "shipmill", "--repo", str(checkout), "gate", repo]
    job = {"Label": label(repo), "ProgramArguments": args, "WorkingDirectory": str(checkout), "StartInterval": 1800}
    (agents / f"{label(repo)}.plist").write_bytes(plistlib.dumps(job))


def ran_as(argv: list[str], home: Path) -> list[str]:
    """The argv queue ran: the gate it became re-executes as the plugin's version, so the fake
    exec catches the exact gate command, before it reads GitHub"""
    with pytest.raises(Execed) as done:
        main(
            argv,
            github=NoGitHub(),  # type: ignore[arg-type]
            environ={"PATH": "/bin"},
            claude=Host(said=f"shipmill {OTHER}\n"),
            execute=execute,
            home=home,
        )
    assert done.value.argv[:2] == ["uvx", f"shipmill=={OTHER}"]
    return done.value.argv[2:]


# -- S-141-7


@pytest.mark.parametrize(
    ("flags", "passed"),
    [((), ()), (("--json",), ("--json",)), (("--view", "tier"), ("--view", "tier")), (("--full",), ())],
)
def test_s141_7_queue_runs_the_gate_dry_run_walk_in_the_gate_jobs_checkout(
    checkout: Git, tmp_path: Path, flags: tuple[str, ...], passed: tuple[str, ...]
) -> None:
    home = tmp_path / "home"
    gate_job(home, REPO, checkout.root)
    elsewhere = tmp_path / "mine"
    subprocess.run(["git", "clone", "-q", str(checkout.root), str(elsewhere)], check=True)
    argv = ran_as(["--repo", str(elsewhere), "queue", REPO, *flags], home)
    assert argv == ["--repo", str(checkout.root), "gate", REPO, "--dry-run", "--walk", *passed]


def test_s141_7_queue_keeps_no_reading_of_its_own() -> None:
    assert not (SRC / "queue.py").exists()  # no holder rule, record builder, grouping, or form
    cli = (SRC / "cli.py").read_text(encoding="utf-8")
    assert "_queue_command" not in cli and "_queue_fleet" not in cli


# -- S-141-8


def test_s141_8_a_dry_runs_tier_reads_write_nothing_in_the_state_directory(checkout: Git) -> None:
    state = state_dir(checkout)
    state.mkdir(parents=True)
    kept = json.dumps({"flags": [], "triage": {}})
    (state / SNAPSHOT).write_text(kept, encoding="utf-8")
    seen: list[list[str]] = []

    def run(cmd: list[str]) -> subprocess.CompletedProcess[str]:
        seen.append(cmd)
        patched = Path(cmd[cmd.index("--patch") + 1])
        patched.write_text(json.dumps({"flags": [], "triage": {"7": {"number": 7}}}), encoding="utf-8")
        return subprocess.CompletedProcess(cmd, 0, "", "")

    from shipmill.gate import StateRead
    from shipmill.walk import Changes

    read = WatchState(REPO, checkout.root, StateRead(), state, NOW, run=run, dry_run=True)
    read.tier(6, Changes("sig", ()))
    assert sorted(p.name for p in state.iterdir()) == [SNAPSHOT]  # no known.json
    assert (state / SNAPSHOT).read_text(encoding="utf-8") == kept  # its snapshot untouched
    patched = read.snapshot_at() / SNAPSHOT
    assert str(patched) == seen[0][seen[0].index("--patch") + 1] and not patched.is_relative_to(state)
    assert json.loads(patched.read_text(encoding="utf-8"))["triage"] == {"7": {"number": 7}}  # what the listing reads
    assert (read.snapshot_at() / KNOWN).is_file()
    real = WatchState(REPO, checkout.root, StateRead(), state, NOW, run=run)
    real.tier(6, Changes("sig", ()))
    assert real.snapshot_at() == state and (state / KNOWN).is_file()  # a real tick's, as before


# -- S-141-9


def test_s141_9_with_no_gate_job_queue_runs_in_the_repo_checkout(checkout: Git, tmp_path: Path) -> None:
    argv = ran_as(["--repo", str(checkout.root), "queue", "--json"], tmp_path / "home")
    assert argv == ["--repo", str(checkout.root), "gate", REPO, "--dry-run", "--walk", "--json"]  # origin's repo


def test_s141_9_a_checkout_without_agents_exits_2_with_the_gates_message(checkout: Git, tmp_path: Path) -> None:
    config = checkout.root / ".github" / "shipmill.toml"
    config.parent.mkdir()
    config.write_text("[release]\n", encoding="utf-8")
    with pytest.raises(ReleaseError, match=r"has no \[agents\] section; add one with a prompt to use the gate"):
        main(["--repo", str(checkout.root), "queue", REPO], environ={"PATH": "/bin"}, claude=Host(plugin=None),
             home=tmp_path / "home")  # fmt: skip


# -- S-141-10


@pytest.mark.parametrize("flags", [(), ("--json",)])
def test_s141_10_fleet_exits_2_before_any_read(tmp_path: Path, flags: tuple[str, ...]) -> None:
    gone = tmp_path / "no-such-checkout"  # nothing is read: not even the checkout
    with pytest.raises(ReleaseError, match=r"removed by spec 141.*`shipmill queue owner/name` for each repo"):
        main(["--repo", str(gone), "queue", "--fleet", *flags], github=NoGitHub(), home=tmp_path)  # type: ignore[arg-type]
