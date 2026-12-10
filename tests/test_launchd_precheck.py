"""Spec 103: `shipmill gate --every` spaces the change checks; `shipmill launchd --every` passes
it to the job's gate and `--check-every` sets the job's StartInterval, how often the pre-check
runs; `cli_fix` keeps both when it writes a job again, and writes an older job at 5 minutes
with its interval as --every (amended in #2482)"""

import plistlib
from pathlib import Path

import pytest

from shipmill.cli import _parser
from shipmill.errors import ReleaseError
from shipmill.gate import Every
from shipmill.launchd import DEFAULT_TOOL, OLD_TOOL, build, cli_fix, gate_cli, label, read_job
from shipmill.version import Version

from .test_launchd import nothing, tools

REPO = "romamo/treaty"


def job(tmp_path: Path, every: int = 15, check: int = 5) -> dict[str, object]:
    path = tools(tmp_path / "bin", "claude", "uvx", "gh", "git")
    made = build(REPO, tmp_path / "gate", every, OLD_TOOL, [], tmp_path, str(path), nothing, check_minutes=check)
    found: dict[str, object] = plistlib.loads(made.document)
    return found


@pytest.mark.parametrize("minutes", ["4", "1441", "0", "-5", "x"])
def test_s103_9_gate_every_refuses_a_value_outside_5_to_1440(minutes: str) -> None:
    with pytest.raises(SystemExit):
        _parser().parse_args(["gate", REPO, "--every", minutes])


def test_s103_9_gate_every_takes_5_to_1440_and_defaults_to_15() -> None:
    assert _parser().parse_args(["gate", REPO]).every == Every(15)
    for minutes in (5, 1440):
        assert _parser().parse_args(["gate", REPO, "--every", str(minutes)]).every == Every(minutes)


@pytest.mark.parametrize(("every", "check"), [(4, 1), (1441, 5), (15, 0), (15, 16)])
def test_s103_9_launchd_refuses_every_outside_5_to_1440_and_check_every_outside_1_to_every(
    tmp_path: Path, every: int, check: int
) -> None:
    with pytest.raises(ReleaseError, match="--every|--check-every"):
        job(tmp_path, every, check)


def test_s103_9_the_job_runs_every_check_every_and_passes_every_to_the_gate(tmp_path: Path) -> None:
    found = job(tmp_path, 30, 2)
    args = found["ProgramArguments"]
    assert isinstance(args, list)
    assert found["StartInterval"] == 120 and args[args.index("--every") + 1] == "30"
    parsed = _parser().parse_args(args[args.index("--repo") :])
    assert parsed.command == "gate" and parsed.every == Every(30)


def test_s103_9_with_neither_flag_the_job_runs_every_5_minutes_with_every_15(tmp_path: Path) -> None:
    parsed = _parser().parse_args(["launchd", REPO])
    found = job(tmp_path, parsed.every, parsed.check_every)
    args = found["ProgramArguments"]
    assert isinstance(args, list)
    assert found["StartInterval"] == 300 and args[args.index("--every") + 1] == "15"


def written(home: Path, document: dict[str, object]) -> dict[str, object] | None:
    plist = home / "Library" / "LaunchAgents" / f"{label(REPO)}.plist"
    plist.parent.mkdir(parents=True, exist_ok=True)
    plist.write_bytes(plistlib.dumps(document))
    return read_job(REPO, home)


def test_s103_10_cli_fix_writes_a_job_again_with_its_every_and_check_every(tmp_path: Path) -> None:
    found = written(tmp_path, job(tmp_path, 30, 10))
    assert cli_fix(found, REPO) == (
        f"uvx shipmill@latest --repo {tmp_path / 'gate'} launchd {REPO} --every 30 --check-every 10"
    )
    defaults = written(tmp_path, job(tmp_path / "defaults"))
    assert cli_fix(defaults, REPO) == f"uvx shipmill@latest --repo {tmp_path / 'defaults' / 'gate'} launchd {REPO}"


def old_job(tmp_path: Path, interval: int, tool: str = OLD_TOOL) -> dict[str, object] | None:
    """A job written before spec 103: no --every in its gate's arguments"""
    gate = tmp_path / "gate"
    args = ["/u/bin/uvx", "--from", tool, "shipmill", "--repo", str(gate), "gate", REPO, "--refresh"]
    return written(
        tmp_path,
        {"Label": label(REPO), "ProgramArguments": args, "WorkingDirectory": str(gate), "StartInterval": interval},
    )


@pytest.mark.parametrize("tool", [OLD_TOOL, DEFAULT_TOOL])
@pytest.mark.parametrize(("interval", "flags"), [(900, ""), (1800, " --every 30")])
def test_s103_10_a_job_with_no_every_is_written_again_at_5_minutes_its_interval_as_every(
    tmp_path: Path, interval: int, flags: str, tool: str
) -> None:
    """Amended in #2482: the 5-minute --check-every default, and its old interval as --every, so
    its change check runs no more often than its gate ran; on shipmill@latest too, not kicked"""
    found = old_job(tmp_path, interval, tool)
    assert cli_fix(found, REPO) == f"uvx shipmill@latest --repo {tmp_path / 'gate'} launchd {REPO}{flags}"


def test_s103_34_a_job_written_before_spec_103_is_owed_its_rewrite_though_its_cli_is_current(tmp_path: Path) -> None:
    latest = Version.parse("1.0.0")
    for interval in (900, 1800):
        cli = gate_cli(latest, old_job(tmp_path / str(interval), interval, DEFAULT_TOOL), REPO)
        assert cli.owes(latest) and cli.slow == interval // 60
        assert cli.line(latest) == (
            f"the gate's launchd job predates spec 103 and runs every {interval // 60} minutes;"
            f" write it again to run the pre-check every 5: {cli.fix}"
        )
        assert cli.fix.startswith("uvx shipmill@latest --repo ")
    fast = gate_cli(latest, old_job(tmp_path / "fast", 300, DEFAULT_TOOL), REPO)  # already every 5
    assert not fast.owes(latest) and fast.slow is None
    current = gate_cli(latest, written(tmp_path / "new", job(tmp_path / "new", 30, 10)), REPO)
    assert current.slow is None  # it passes --every: written since spec 103
