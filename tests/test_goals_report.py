"""Spec 112: `shipmill goals report` and `shipmill product plans` run the wheel's scripts"""

import subprocess
import sys
from pathlib import Path

import pytest

from shipmill.bundle import skills_dir
from shipmill.cli import _INTAKE_STATE, _RETRO, _parser, _report_read, main
from shipmill.errors import ReleaseError

REPORT = '{"goals": []}\n{"goal": "G-1"}\n'


class Runner:
    """The script's run: records each command and the folder it ran in, answers code"""

    def __init__(self, code: int = 0, out: str = REPORT, err: str = "") -> None:
        self.code, self.out, self.err = code, out, err
        self.runs: list[tuple[list[str], Path | None]] = []

    def __call__(self, cmd: list[str], cwd: Path | None) -> subprocess.CompletedProcess[str]:
        self.runs.append((cmd, cwd))
        return subprocess.CompletedProcess(cmd, self.code, self.out, self.err)


def _read(argv: list[str], runner: Runner) -> int:
    return _report_read(_parser().parse_args(argv), lambda checkout, repo: runner)


def test_s112_22_goals_report_runs_retro_gather_with_the_checkout_default(capsys: pytest.CaptureFixture[str]) -> None:
    runner = Runner(err="a note\n")
    assert _read(["goals", "report", "acme/widget"], runner) == 0
    [(cmd, cwd)] = runner.runs
    module = [sys.executable, "-P", "-m", "shipmill.scripts.retro"]  # the package's, with the read token's env
    assert cmd == [*module, "gather", "acme/widget", "--goals", "--checkout", ".", "--json"]
    assert list(_RETRO) == module
    assert cwd == Path(".")
    out = capsys.readouterr()
    assert out.out == REPORT  # unchanged
    assert out.err == "a note\n"  # the script's stderr passes through


def test_s112_22_goals_report_passes_checkout_and_each_bot(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    runner = Runner(code=1, out="")
    argv = ["goals", "report", "acme/widget", "--checkout", str(tmp_path), "--bot", "a[bot]", "--bot", "b[bot]"]
    assert _read(argv, runner) == 1
    [(cmd, _)] = runner.runs
    assert cmd[len(_RETRO) :] == [
        "gather",
        "acme/widget",
        "--goals",
        "--checkout",
        str(tmp_path),
        "--json",
        "--bot",
        "a[bot]",
        "--bot",
        "b[bot]",
    ]
    assert capsys.readouterr().out == ""


def test_s112_23_product_plans_runs_intake_state_in_the_checkout(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    runner = Runner(code=1)
    assert _read(["product", "plans", "acme/widget", "--checkout", str(tmp_path)], runner) == 1
    [(cmd, cwd)] = runner.runs
    script = str(skills_dir().joinpath(*_INTAKE_STATE))
    assert cmd == [sys.executable, script, "acme/widget", "--plans", "--goals", "--json"]
    assert cwd == tmp_path
    assert capsys.readouterr().out == REPORT


def test_s112_23_product_plans_passes_bot_login_and_wip(capsys: pytest.CaptureFixture[str]) -> None:
    runner = Runner(code=2, out="", err="intake_state.py: error\n")
    assert _read(["product", "plans", "acme/widget", "--bot-login", "app[bot]", "--wip", "3"], runner) == 2
    [(cmd, cwd)] = runner.runs
    assert cmd[2:] == ["acme/widget", "--plans", "--goals", "--json", "--bot-login", "app[bot]", "--wip", "3"]
    assert cwd == Path(".")
    assert capsys.readouterr().err == "intake_state.py: error\n"


def test_s112_22_main_runs_goals_report_through_the_state_runner(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    seen: list[list[str]] = []

    def state(cmd: list[str]) -> subprocess.CompletedProcess[str]:
        seen.append(cmd)
        return subprocess.CompletedProcess(cmd, 1, REPORT, "")

    # a checkout with no config: the repo's own would read as its App (spec 112)
    assert main(["goals", "report", "acme/widget", "--checkout", str(tmp_path)], state=state) == 1
    assert seen[0][len(_RETRO) : len(_RETRO) + 2] == ["gather", "acme/widget"]
    assert capsys.readouterr().out == REPORT


def test_the_scripts_ship_in_the_wheel_skills() -> None:
    assert skills_dir().joinpath("github-ship-watch", "scripts", "retro.py").is_file()
    assert skills_dir().joinpath(*_INTAKE_STATE).is_file()


@pytest.mark.parametrize("slug", ["widget", "acme/widget/extra", "acme/", "/widget", "acme/.."])
@pytest.mark.parametrize("command", [["goals", "report"], ["product", "plans"]])
def test_a_malformed_repo_exits_before_any_run(command: list[str], slug: str) -> None:
    runner = Runner()
    with pytest.raises(ReleaseError, match="owner/name"):
        _read([*command, slug], runner)
    assert runner.runs == []


@pytest.mark.parametrize("command", [["goals", "report"], ["product", "plans"]])
def test_a_checkout_that_is_no_folder_exits_before_any_run(tmp_path: Path, command: list[str]) -> None:
    runner = Runner()
    with pytest.raises(ReleaseError, match="is not a folder"):
        _read([*command, "acme/widget", "--checkout", str(tmp_path / "missing")], runner)
    assert runner.runs == []


def test_product_plans_leaves_the_other_product_commands() -> None:
    assert _parser().parse_args(["product", "check"]).product == "check"
