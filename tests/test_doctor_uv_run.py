"""#2346: doctor warns when the repo's test command runs a program a headless gate session's
`uv run` won't start (D-82), so test_proof.py's call is refused there; the warning names the
[hooks] uv_run line to add. Only with [agents] in headless mode (D-9)"""

from pathlib import Path

import pytest

from shipmill.commands._doctor import ci_rows
from shipmill.commands._doctor.row import Row

from .conftest import POLICY, Repo
from .doctoring import doctor, main
from .test_delivery_hooks import DELIVERY

HEADLESS = '\n[agents]\nprompt = "/t"\nmode = "headless"\n'
INTERACTIVE = '\n[agents]\nprompt = "/t"\n'


def ci(run: str, event: str = "pull_request") -> str:
    return (
        f"on: {event}\njobs:\n  test:\n    runs-on: ubuntu-latest\n    steps:\n"
        f"      - uses: actions/checkout@v4\n      - run: {run}\n"
    )


def configure(repo: Repo, config: str, run: str, event: str = "pull_request") -> None:
    repo.write(".github/workflows/ci.yml", ci(run, event))
    repo.write(repo.policy_file, config)


def warnings(repo: Repo, home: Path) -> list[Row]:
    """The hooks block's WARN rows about the test command"""
    found = doctor(repo.root, repo.github, home=home)
    return [c for c in found if c.name == "hooks" and c.status == "WARN" and "test_proof.py" in c.detail]


def test_a_node_test_runner_without_hooks_warns_naming_the_line_to_add(repo: Repo, tmp_path: Path) -> None:
    configure(repo, POLICY + HEADLESS, "node --test")
    (row,) = warnings(repo, tmp_path)
    assert "`node --test` (ci.yml job test)" in row.detail
    assert 'uv_run = ["node"]' in row.detail
    assert "[hooks]" in row.detail and ".github/shipmill.toml" in row.detail


def test_a_package_script_names_the_package_manager_it_runs_through(repo: Repo, tmp_path: Path) -> None:
    configure(repo, POLICY + HEADLESS, "npm test")
    repo.write("package.json", '{"scripts": {"test": "jest --ci"}}')
    (row,) = warnings(repo, tmp_path)
    assert "`npm test`" in row.detail
    assert 'uv_run = ["npm"]' in row.detail


def test_the_line_keeps_the_programs_already_listed(repo: Repo, tmp_path: Path) -> None:
    configure(repo, POLICY + HEADLESS + '\n[hooks]\nuv_run = ["deno"]\n', "node --test")
    (row,) = warnings(repo, tmp_path)
    assert 'uv_run = ["deno", "node"]' in row.detail


@pytest.mark.parametrize(
    "run",
    [
        "uv run pytest -q -n auto",  # shipmill's own CI
        "uv run --no-project python -m pytest",
        "pytest -q",
        "uvx --with pytest-xdist pytest",
    ],
)
def test_a_program_the_hook_starts_gets_no_warning(repo: Repo, tmp_path: Path, run: str) -> None:
    configure(repo, POLICY + HEADLESS, run)
    assert warnings(repo, tmp_path) == []


def test_a_program_hooks_uv_run_lists_gets_no_warning(repo: Repo, tmp_path: Path) -> None:
    configure(repo, POLICY + HEADLESS + '\n[hooks]\nuv_run = ["node"]\n', "node --test")
    assert warnings(repo, tmp_path) == []


def test_a_package_script_running_node_test_names_the_package_manager(repo: Repo, tmp_path: Path) -> None:
    configure(repo, POLICY + HEADLESS, "npm test")
    repo.write("package.json", '{"scripts": {"test": "node --test"}}')
    (row,) = warnings(repo, tmp_path)
    assert 'uv_run = ["npm"]' in row.detail


def test_a_command_that_runs_no_tests_is_not_read(repo: Repo, tmp_path: Path) -> None:
    configure(repo, POLICY + HEADLESS, "node build.js")
    assert warnings(repo, tmp_path) == []


@pytest.mark.parametrize("config", [POLICY, POLICY + INTERACTIVE])
def test_no_warning_where_no_headless_gate_session_runs(repo: Repo, tmp_path: Path, config: str) -> None:
    # D-9: the hook refuses only in a headless gate session
    configure(repo, config, "node --test")
    assert warnings(repo, tmp_path) == []


def test_a_workflow_that_doesnt_run_on_pull_requests_is_not_read(repo: Repo, tmp_path: Path) -> None:
    configure(repo, POLICY + HEADLESS, "node --test", event="schedule")
    assert warnings(repo, tmp_path) == []


def test_the_warning_leaves_the_exit_code(repo: Repo, capsys: pytest.CaptureFixture[str]) -> None:
    configure(repo, POLICY + HEADLESS, "node --test")
    without = main(["--repo", str(repo.root), "doctor"], github=repo.github, environ={"PATH": ""})
    capsys.readouterr()
    configure(repo, POLICY + HEADLESS + '\n[hooks]\nuv_run = ["node"]\n', "node --test")
    with_hooks = main(["--repo", str(repo.root), "doctor"], github=repo.github, environ={"PATH": ""})
    out = capsys.readouterr().out
    assert "test_proof.py" not in out
    assert without == with_hooks


def test_doctors_copy_of_the_hooks_programs_matches_the_hook() -> None:
    """The package can't import the hook, so this keeps the two lists equal"""
    assert ci_rows.UV_RUN_PROGRAMS == DELIVERY.UV_RUN_PROGRAMS
