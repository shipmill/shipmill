"""Spec 103, amended by spec 138: `shipmill gate --every` is accepted and read by nothing;
`shipmill launchd` writes no `--every` into a job, accepts and ignores its own, and
`--interval` (`--check-every`) sets the job's StartInterval, how often the pre-check runs, 1 to
1440; `cli_fix` writes a job again without `--every`, keeping its StartInterval"""

import plistlib
from pathlib import Path

import pytest

from shipmill.cli import _parser
from shipmill.errors import ReleaseError
from shipmill.gate import Every
from shipmill.launchd import OLD_TOOL, build, cli_fix, label, read_job

from .test_launchd import nothing, tools

REPO = "romamo/treaty"


def job(tmp_path: Path, check: int = 5) -> dict[str, object]:
    path = tools(tmp_path / "bin", "claude", "uvx", "gh", "git")
    made = build(REPO, tmp_path / "gate", OLD_TOOL, [], tmp_path, str(path), nothing, check_minutes=check)
    found: dict[str, object] = plistlib.loads(made.document)
    return found


@pytest.mark.parametrize("minutes", ["4", "1441", "0", "-5", "x"])
def test_s103_9_gate_every_refuses_a_value_outside_5_to_1440(minutes: str) -> None:
    with pytest.raises(SystemExit):
        _parser().parse_args(["gate", REPO, "--every", minutes])


def test_s138_15_gate_every_is_accepted_within_5_to_1440_and_has_no_default() -> None:
    assert _parser().parse_args(["gate", REPO]).every is None
    for minutes in (5, 15, 1440):
        assert _parser().parse_args(["gate", REPO, "--every", str(minutes)]).every == Every(minutes)


@pytest.mark.parametrize("check", [0, 1441, -5])
def test_s138_15_launchd_refuses_an_interval_outside_1_to_1440(tmp_path: Path, check: int) -> None:
    with pytest.raises(ReleaseError, match="--interval must be 1..1440"):
        job(tmp_path, check)


@pytest.mark.parametrize("check", [1, 16, 1440])
def test_s138_15_launchd_takes_an_interval_from_1_to_1440(tmp_path: Path, check: int) -> None:
    assert job(tmp_path, check)["StartInterval"] == check * 60


@pytest.mark.parametrize("flag", ["--interval", "--check-every"])
def test_s138_15_launchd_writes_no_every_and_accepts_and_ignores_its_own(tmp_path: Path, flag: str) -> None:
    parsed = _parser().parse_args(["launchd", REPO, "--every", "30", flag, "2"])
    assert (parsed.every, parsed.interval) == (30, 2)  # accepted
    found = job(tmp_path, parsed.interval)
    args = found["ProgramArguments"]
    assert isinstance(args, list) and "--every" not in args
    assert found["StartInterval"] == 120
    assert _parser().parse_args(args[args.index("--repo") :]).command == "gate"


def test_s138_15_with_neither_flag_the_job_runs_every_5_minutes(tmp_path: Path) -> None:
    parsed = _parser().parse_args(["launchd", REPO])
    found = job(tmp_path, parsed.interval)
    args = found["ProgramArguments"]
    assert isinstance(args, list) and "--every" not in args
    assert found["StartInterval"] == 300


def written(home: Path, document: dict[str, object]) -> dict[str, object] | None:
    plist = home / "Library" / "LaunchAgents" / f"{label(REPO)}.plist"
    plist.parent.mkdir(parents=True, exist_ok=True)
    plist.write_bytes(plistlib.dumps(document))
    return read_job(REPO, home)


def test_s138_15_cli_fix_writes_a_job_again_with_its_interval(tmp_path: Path) -> None:
    found = written(tmp_path, job(tmp_path, 10))
    assert cli_fix(found, REPO) == f"uvx shipmill@latest --repo {tmp_path / 'gate'} launchd {REPO} --interval 10"
    defaults = written(tmp_path, job(tmp_path / "defaults"))
    assert cli_fix(defaults, REPO) == f"uvx shipmill@latest --repo {tmp_path / 'defaults' / 'gate'} launchd {REPO}"


@pytest.mark.parametrize(
    ("every", "interval", "flags"),
    [
        (["--every", "30"], 600, " --interval 10"),  # written by spec 103's launchd
        (["--every", "15"], 300, ""),
        ([], 900, " --interval 15"),  # written before spec 103
        ([], 300, ""),
    ],
)
def test_s138_15_cli_fix_writes_a_job_again_without_every_keeping_its_start_interval(
    tmp_path: Path, every: list[str], interval: int, flags: str
) -> None:
    gate = tmp_path / "gate"
    args = ["/u/bin/uvx", "--from", OLD_TOOL, "shipmill", "--repo", str(gate), "gate", REPO, "--refresh", *every]
    found = written(
        tmp_path,
        {"Label": label(REPO), "ProgramArguments": args, "WorkingDirectory": str(gate), "StartInterval": interval},
    )
    assert cli_fix(found, REPO) == f"uvx shipmill@latest --repo {gate} launchd {REPO}{flags}"


def test_s138_15_a_job_written_before_spec_138_still_runs_its_gate(tmp_path: Path) -> None:
    """An existing job's gate arguments carry --every; the gate parses them as before"""
    gate = tmp_path / "gate"
    args = ["--repo", str(gate), "gate", REPO, "--refresh", "--every", "15"]
    parsed = _parser().parse_args(args)
    assert parsed.command == "gate" and parsed.every == Every(15)
