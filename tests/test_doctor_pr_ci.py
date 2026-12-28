"""#2269, Q-3: doctor FAILs a repo with [agents] whose workflows run nothing on a pull request,
since its agents' merges are refused PENDING (no checks); a repo without [agents] gets no row
(D-9). The fix asks for a self-hosted runner in a private repo"""

from pathlib import Path

import pytest

from shipmill.commands._doctor.ci_rows import pr_ci_row

from .conftest import POLICY, Repo
from .doctoring import doctor

AGENTS = '\n[agents]\nprompt = "/t"\n'


def ci_rows(repo: Repo, home: Path) -> list[tuple[str, str]]:
    found = doctor(repo.root, repo.github, home=home)
    return [(c.status, c.detail) for c in found if c.name == "ci" and "pull" in c.detail]


def workflow(on: str) -> str:
    return f"{on}\njobs:\n  test:\n    runs-on: ubuntu-latest\n    steps:\n      - run: uv run pytest\n"


def test_a_gated_repo_without_pull_request_ci_fails_naming_the_fix(repo: Repo, tmp_path: Path) -> None:
    repo.write(repo.policy_file, POLICY + AGENTS)
    repo.write(".github/workflows/nightly.yml", workflow("on:\n  schedule:\n    - cron: '0 3 * * *'"))
    ((status, detail),) = ci_rows(repo, tmp_path)
    assert status == "FAIL"
    assert "no workflow under .github/workflows/ runs on pull_request" in detail
    assert "add a workflow that runs the repo's tests" in detail
    assert "on a self-hosted runner (runs-on: [self-hosted, ...]) if the repo is private" in detail


@pytest.mark.parametrize(
    "on",
    [
        "on: pull_request",
        "on: [push, pull_request]",
        "on:\n  - push\n  - pull_request_target",
        "on:\n  push:\n    branches: [main]\n  merge_group:",
        "'on':\n  pull_request:\n    branches: [main]",
        '"on": pull_request',
    ],
)
def test_a_gated_repo_with_pull_request_ci_passes(repo: Repo, tmp_path: Path, on: str) -> None:
    repo.write(repo.policy_file, POLICY + AGENTS)
    repo.write(".github/workflows/ci.yml", workflow(on))
    ((status, detail),) = ci_rows(repo, tmp_path)
    assert status == "PASS"
    assert "pull-request CI: ci.yml (" in detail


def test_a_reusable_only_workflow_doesnt_count(repo: Repo, tmp_path: Path) -> None:
    repo.write(repo.policy_file, POLICY + AGENTS)
    repo.write(
        ".github/workflows/tests.yml", workflow("on:\n  workflow_call:\n    inputs:\n      ref:\n        type: string")
    )
    ((status, _),) = ci_rows(repo, tmp_path)
    assert status == "FAIL"


def test_a_repo_without_agents_gets_no_row(repo: Repo, tmp_path: Path) -> None:
    repo.write(repo.policy_file, POLICY)
    assert ci_rows(repo, tmp_path) == []


def test_shipmills_own_checkout_passes() -> None:
    check = pr_ci_row(Path(__file__).resolve().parents[1])
    assert check.status == "PASS"
    assert "ci.yml (" in check.detail
