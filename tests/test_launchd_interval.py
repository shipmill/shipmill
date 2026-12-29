"""#2571: `shipmill launchd --interval N` writes the job's StartInterval as N minutes, and
`--check-every`, its old name, stays an accepted alias of the same option; the fix lines name
`--interval`"""

from pathlib import Path

import pytest

from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.launchd_job import OLD_TOOL
from shipmill.store.launchd_jobs import cli_fix

from .connecting import printed_job
from .moved_commands import help_of

REPO = "romamo/treaty"


def start_interval(tmp_path: Path, argv: list[str]) -> object:
    return printed_job(tmp_path, REPO, *argv)["StartInterval"]


@pytest.mark.parametrize("flag", ["--interval", "--check-every"])
def test_both_names_write_the_same_start_interval(tmp_path: Path, flag: str) -> None:
    assert start_interval(tmp_path / "set", [flag, "7"]) == 420
    assert start_interval(tmp_path / "default", []) == 300  # the default stays 5 minutes


@pytest.mark.parametrize("flag", ["--interval", "--check-every"])
@pytest.mark.parametrize("minutes", ["0", "1441", "-1"])
def test_both_names_refuse_the_same_out_of_range_values(tmp_path: Path, flag: str, minutes: str) -> None:
    with pytest.raises(ShipmillError, match="--interval must be 1..1440 minutes"):
        start_interval(tmp_path, [flag, minutes])


def test_help_names_interval_and_its_alias() -> None:
    shown = help_of("launchd")
    assert "[--interval INTERVAL]" in shown and "--check-every" not in shown.split(" options:")[0]
    assert "--check-every is the same option" in shown


def test_the_fix_line_names_interval(tmp_path: Path) -> None:
    args = ["/u/bin/uvx", "--from", OLD_TOOL, "shipmill", "--repo", "/g", "gate", REPO, "--every", "30"]
    job: dict[str, object] = {"ProgramArguments": args, "WorkingDirectory": "/g", "StartInterval": 600}
    fix = cli_fix(job, REPO)
    assert fix.endswith(f"launchd {REPO} --interval 10") and "--check-every" not in fix
