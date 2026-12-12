"""#2571: `shipmill launchd --interval N` writes the job's StartInterval as N minutes, and
`--check-every`, its old name, stays an accepted alias of the same option; the fix lines name
`--interval`"""

import plistlib
from pathlib import Path

import pytest

from shipmill.cli import _parser
from shipmill.errors import ReleaseError
from shipmill.launchd import OLD_TOOL, build, cli_fix

from .test_launchd import nothing, tools

REPO = "romamo/treaty"


def start_interval(tmp_path: Path, argv: list[str]) -> object:
    parsed = _parser().parse_args(["launchd", REPO, *argv])
    path = tools(tmp_path / "bin", "claude", "uvx", "gh", "git")
    made = build(
        REPO, tmp_path / "gate", parsed.every, OLD_TOOL, [], tmp_path, str(path), nothing, check_minutes=parsed.interval
    )
    return plistlib.loads(made.document)["StartInterval"]


@pytest.mark.parametrize("flag", ["--interval", "--check-every"])
def test_both_names_write_the_same_start_interval(tmp_path: Path, flag: str) -> None:
    assert start_interval(tmp_path / "set", [flag, "7"]) == 420
    assert start_interval(tmp_path / "default", []) == 300  # the default stays 5 minutes


@pytest.mark.parametrize("flag", ["--interval", "--check-every"])
@pytest.mark.parametrize("minutes", ["0", "16", "-1"])
def test_both_names_refuse_the_same_out_of_range_values(tmp_path: Path, flag: str, minutes: str) -> None:
    with pytest.raises(ReleaseError, match="--interval must be 1..15 minutes"):
        start_interval(tmp_path, [flag, minutes])


def test_help_names_interval_and_its_alias(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit):
        _parser().parse_args(["launchd", "--help"])
    shown = " ".join(capsys.readouterr().out.split())
    assert "[--interval INTERVAL]" in shown and "--check-every" not in shown.split(" options:")[0]
    assert "--check-every is the same option" in shown


def test_the_fix_line_names_interval(tmp_path: Path) -> None:
    args = ["/u/bin/uvx", "--from", OLD_TOOL, "shipmill", "--repo", "/g", "gate", REPO, "--every", "30"]
    job: dict[str, object] = {"ProgramArguments": args, "WorkingDirectory": "/g", "StartInterval": 600}
    fix = cli_fix(job, REPO)
    assert fix.endswith(f"launchd {REPO} --every 30 --interval 10") and "--check-every" not in fix
